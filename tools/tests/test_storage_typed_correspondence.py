# SPDX-License-Identifier: Apache-2.0
"""Compare bounded typed C updater bytes with the executable Gallina index.

A frozen finite dictionary embeds complete lexicographic keys into ordered
natural ranks and complete extent bytes into distinct natural identities.
The comparison covers only the keys and extents in that dictionary.
"""

import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from tests.harness import Case, ensure
from tests.test_storage_tree_update import _nat_list, _pair_list
from tests.test_storage_typed_tree import (
    MAXIMUM,
    ROOT,
    Key,
    Tree,
    _accepted_update,
    _block,
    _build,
    _compact,
    _delete,
    _extent,
    _insert,
    _insert_batch,
    _read,
    _update_refusal,
)
from vos import env, proof_staging, toolenv

FAN = 2
CAPACITY = 64
DEPTH = 8
# Distinguish every field, including the full unsigned range and adjacent keys.
KEYS: tuple[Key, ...] = (
    (0, MAXIMUM, MAXIMUM, MAXIMUM, MAXIMUM, MAXIMUM),
    (1, 0, MAXIMUM, MAXIMUM, MAXIMUM, MAXIMUM),
    (1, 1, 0, MAXIMUM, MAXIMUM, MAXIMUM),
    (1, 1, 1, 0, MAXIMUM, MAXIMUM),
    (1, 1, 1, 1, 0, MAXIMUM),
    (1, 1, 1, 1, 1, 1 << 63),
    (1, 1, 1, 1, 1, (1 << 63) + 1),
    (MAXIMUM, MAXIMUM, MAXIMUM, MAXIMUM, MAXIMUM, MAXIMUM),
)
KEY_RANK = {key: rank for rank, key in enumerate(sorted(KEYS))}
EXTENT_ID = {_extent(index): index for index in range(1, 9)}


def _arena(tree: Tree) -> str:
    """Decode each C-emitted block, including the retained prefix."""
    blocks, generations, _, _ = tree
    ensure(len(blocks) == len(generations), "typed arena prefix/generation mismatch")
    ensure(len(blocks) <= CAPACITY, "typed arena exceeds comparison geometry")
    rendered: list[str] = []
    for identity, (block, generation) in enumerate(zip(blocks, generations, strict=True)):
        ensure(len(block) == 32 + 144 * FAN, "wrong typed block geometry")
        kind, count, node_id, node_generation = struct.unpack_from("<IIQQ", block, 8)
        ensure(node_id == identity and node_generation == generation and count <= FAN,
               "typed node identity, generation or occupancy mismatch")
        if kind == 0:
            keys = [struct.unpack_from(">6Q", block, 32 + 144 * i) for i in range(count)]
            extents = [block[80 + 144 * i:176 + 144 * i] for i in range(count)]
            ensure(block == _block(identity, generation, keys, extents, fan=FAN),
                   "noncanonical typed leaf")
            ensure(all(key in KEY_RANK for key in keys) and all(extent in EXTENT_ID for extent in extents),
                   "typed leaf mentions an unrecognized complete key or extent")
            values = _pair_list([(KEY_RANK[key], EXTENT_ID[extent])
                                 for key, extent in zip(keys, extents, strict=True)])
            rendered.append(f"(leaf_of nat_keys {values})")
        else:
            ensure(kind == 1 and count > 0, "invalid typed branch")
            keys = [struct.unpack_from(">6Q", block, 32 + 48 * i) for i in range(count - 1)]
            children = list(struct.unpack_from(f"<{count}Q", block, 32 + 48 * (count - 1)))
            ensure(block == _block(identity, generation, keys, children, fan=FAN, branch=True),
                   "noncanonical typed branch")
            ensure(all(key in KEY_RANK for key in keys), "typed branch mentions an unrecognized key")
            seps = _nat_list([KEY_RANK[key] for key in keys])
            rendered.append(f"(branch_of nat_keys {seps} {_nat_list(children)})")
    result = "nil"
    for node in reversed(rendered):
        result = f"(cons {node} {result})"
    return result


def _source(steps: list[tuple[Tree, str, list[int | None]]]) -> str:
    """Use the actual native read answers and serialized candidate arenas."""
    lines = [
        "From Stdlib Require Import List.",
        "Require Import JournalIndex ExecutableIndex.",
        f"Definition geom : Geometry := {{| arena_cap := {CAPACITY}; fan := {FAN}; depth := {DEPTH} |}}.",
        "Definition g_init : option (prod (Arena nat_keys) (prod nat nat)) :=",
        "  Some (pair (cons (leaf_of nat_keys nil) nil) (pair 0 0)).",
        "Definition ins_step st k v := match st with",
        "  | Some (pair ar (pair r h)) => insert_gate nat_keys geom ar h None None r k v",
        "  | None => None end.",
        "Definition del_step st k := match st with",
        "  | Some (pair ar (pair r h)) => delete_gate nat_keys geom ar h None None r k",
        "  | None => None end.",
        "Definition batch_step st entries := match st with",
        "  | Some (pair ar (pair r h)) => insert_batch_gate nat_keys geom ar h None None r entries",
        "  | None => None end.",
        "Definition compact_step st := match st with",
        "  | Some (pair ar (pair r h)) => compact_gate nat_keys geom ar h None None r",
        "  | None => None end.",
        f"Definition probes : list nat := {_nat_list(list(KEY_RANK.values()))}.",
    ]
    for index, (tree, operation, reads) in enumerate(steps):
        _, _, root, height = tree
        ensure(len(reads) == len(KEY_RANK), "incomplete typed read campaign")
        answers = "nil"
        for value in reversed(reads):
            term = "None" if value is None else f"(Some {value})"
            answers = f"(cons (Some {term}) {answers})"
        lines.extend([
            f"Definition g_st_{index} := {operation}.",
            f"Definition c_ar_{index} : Arena nat_keys := {_arena(tree)}.",
            f"Example c_published_{index} : published nat_keys geom c_ar_{index} {height}"
            f" None None {root} = true := eq_refl.",
            f"Example c_flatten_{index} : option_map (fun p =>"
            " flatten nat_keys (fst p) (snd (snd p)) (fst (snd p)))"
            f" g_st_{index} = Some (flatten nat_keys c_ar_{index} {height} {root}) := eq_refl.",
            f"Example c_reads_{index} :"
            " option_map (fun p => map (read_gate nat_keys geom (fst p) (snd (snd p)) (fst (snd p))) probes)"
            f" g_st_{index} = Some ({answers}) := eq_refl.",
        ])
    last_tree = steps[-1][0]
    for index, (tree, _, _) in enumerate(steps[:-1]):
        _, _, root, height = tree
        ensure(last_tree[0][:len(tree[0])] == tree[0] and last_tree[1][:len(tree[1])] == tree[1],
               "retained typed prefix changed")
        lines.append(
            f"Example c_retained_{index} : flatten nat_keys c_ar_{len(steps) - 1} {height} {root}"
            f" = flatten nat_keys c_ar_{index} {height} {root} := eq_refl.")
    lines.extend([
        f"Example unsorted_batch_refusal : batch_step g_init {_pair_list([(2, 1), (1, 2)])} = None := eq_refl.",
        "Definition tight : Geometry := {| arena_cap := 1; fan := 2; depth := 8 |}.",
        "Example exhausted_refusal : insert_gate nat_keys tight (cons (leaf_of nat_keys nil) nil)"
        " 0 None None 0 1 1 = None := eq_refl.",
    ])
    return "\n".join(lines) + "\n"


def _answers(binary: Path, tree: Tree) -> list[int | None]:
    result: list[int | None] = []
    for key in KEYS:
        read = _read(binary, tree, key, fan=FAN, path=True, depth=DEPTH)
        ensure(read.returncode == 0, f"typed read failed: {read.stderr!r}")
        if read.stdout == b"1\n":
            result.append(None)
        else:
            ensure(read.stdout[:2] == b"2\n" and read.stdout[2:] in EXTENT_ID,
                   "typed read returned an unrecognized extent")
            result.append(EXTENT_ID[read.stdout[2:]])
    return result


def _campaign(binary: Path) -> list[tuple[Tree, str, list[int | None]]]:
    empty: Tree = ([_block(0, 0, [], [], fan=FAN)], [0], 0, 0)
    tree = empty
    steps: list[tuple[Tree, str, list[int | None]]] = []
    for gen, (rank, value) in enumerate(((4, 1), (1, 2), (5, 3), (4, 4)), 1):
        previous = "g_init" if not steps else f"g_st_{len(steps) - 1}"
        tree = _accepted_update(_insert(binary, tree, KEYS[rank], _extent(value), fan=FAN,
                                        generation=gen, free=CAPACITY - len(tree[0]), depth=DEPTH),
                                tree, fan=FAN, generation=gen)
        steps.append((tree, f"ins_step {previous} {rank} {value}", _answers(binary, tree)))
    batch = [(0, 5), (2, 6), (6, 7)]
    tree = _accepted_update(_insert_batch(binary, tree, [(KEYS[k], _extent(v)) for k, v in batch],
                                          fan=FAN, generation=5, free=CAPACITY - len(tree[0]), depth=DEPTH),
                            tree, fan=FAN, generation=5)
    steps.append((tree, f"batch_step g_st_3 {_pair_list(batch)}", _answers(binary, tree)))
    tree = _accepted_update(_delete(binary, tree, KEYS[4], fan=FAN, generation=6,
                                     free=CAPACITY - len(tree[0]), depth=DEPTH),
                            tree, fan=FAN, generation=6)
    steps.append((tree, "del_step g_st_4 4", _answers(binary, tree)))
    tree = _accepted_update(_compact(binary, tree, fan=FAN, generation=7,
                                      free=CAPACITY - len(tree[0]), depth=DEPTH),
                            tree, fan=FAN, generation=7)
    steps.append((tree, "compact_step g_st_5", _answers(binary, tree)))
    _update_refusal(_insert_batch(binary, empty, [(KEYS[2], _extent(1)), (KEYS[1], _extent(2))],
                                  fan=FAN, generation=1), staged=False)
    _update_refusal(_insert(binary, empty, KEYS[1], _extent(1), fan=FAN, generation=1, free=0))
    return steps


def _translation_unit() -> None:
    ensure(len(KEY_RANK) == len(KEYS) and len(EXTENT_ID) == 8,
           "complete tuple and extent dictionary is not injective")
    tree: Tree = ([
        _block(0, 1, [KEYS[1]], [_extent(3)], fan=FAN),
        _block(1, 2, [KEYS[6]], [_extent(4)], fan=FAN),
        _block(2, 2, [KEYS[6]], [0, 1], fan=FAN, branch=True),
    ], [1, 2, 2], 2, 1)
    rendered = _arena(tree)
    ensure("leaf_of nat_keys (cons (1, 3) nil)" in rendered
           and "branch_of nat_keys (cons 6 nil) (cons 0 (cons 1 nil))" in rendered,
           "typed rank projection lost key/extent or branch structure")
    source = _source([(tree, "g_init", [None] * len(KEYS))])
    ensure("read_gate nat_keys geom" in source and "c_published_0" in source,
           "comparison lost admission or read judgments")
    unknown: Tree = ([_block(0, 1, [KEYS[1]], [_extent(9)], fan=FAN)], [1], 0, 0)
    try:
        _arena(unknown)
    except AssertionError:
        pass
    else:
        raise AssertionError("unknown complete extent passed typed projection")


def _comparison() -> None:
    work = toolenv.environment(ROOT, sys.platform).parent / "typed-index-correspondence"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="comparison-", dir=work) as directory:
        temp = Path(directory)
        steps = _campaign(_build(temp))
        stage = temp / "stage"
        staged = proof_staging.stage(ROOT, stage, ("ExecutableIndex.v",))
        for artifact in staged.sources:
            compiled = subprocess.run([*env.rocq_command(), "-q", "-Q", str(stage), "", str(artifact)],
                                      cwd=stage, capture_output=True, text=True, timeout=180, check=False)
            ensure(compiled.returncode == 0, f"failed to compile staged {artifact.name}: {compiled.stderr}")
        source = _source(steps)
        comparison_dir = temp / "unit"
        comparison_dir.mkdir()
        comparison = comparison_dir / "TypedIndexComparison.v"
        comparison.write_text(source, encoding="utf-8", newline="")
        flags = ["-Q", str(stage), "", "-Q", str(comparison_dir), ""]
        compiled = subprocess.run([*env.rocq_command(), "-q", *flags, str(comparison)], cwd=comparison_dir,
                                  capture_output=True, text=True, timeout=180, check=False)
        ensure(compiled.returncode == 0, f"typed index comparison rejected: {compiled.stderr}")
        checked = subprocess.run([*env.rocqchk_command(), "-silent", *flags, "TypedIndexComparison"], cwd=comparison_dir,
                                 capture_output=True, text=True, timeout=180, check=False)
        ensure(checked.returncode == 0, f"typed index comparison kernel replay rejected: {checked.stderr}")
        # Change a recognized extent identity in the returned bytes, keeping the
        # actual operation and candidate arena unchanged. A successful proof
        # compilation against this altered observation would make the check inert.
        first_tree, first_operation, first_reads = steps[0]
        altered_reads = first_reads.copy()
        ensure(altered_reads[4] == 1, "missing first comparison answer")
        altered_reads[4] = 8
        altered = comparison_dir / "TypedIndexChangedAnswer.v"
        altered.write_text(_source([(first_tree, first_operation, altered_reads), *steps[1:]]),
                           encoding="utf-8", newline="")
        rejected = subprocess.run([*env.rocq_command(), "-q", *flags, str(altered)],
                                  cwd=comparison_dir, capture_output=True, text=True,
                                  timeout=180, check=False)
        ensure(rejected.returncode != 0 and "eq_refl" in rejected.stderr,
               f"changed complete extent answer did not fail comparison: {rejected.stderr}")
        staged.validate(ROOT)


def cases() -> list[Case]:
    return [Case("typed arena rank projection and complete extent identity", _translation_unit),
            Case("native typed updater and locked Gallina comparison", _comparison, lane="toolchain")]

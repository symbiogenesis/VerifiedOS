# SPDX-License-Identifier: Apache-2.0
"""Physical layout inventory for the fully placed boot writer's member regions."""

import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from tests.harness import Case, ensure
from tests.test_composition import IMAGES, _write
from tests.test_composition_build_cli import (
    GRAPH,
    IMAGE,
    PROJECT,
    RECORD,
    _build,
    _check,
    _invoke,
    _products,
)
from vos import composer, image
from vos import composition as c

INDEPENDENT_CASES = True
BASE = 0x80004000
STRIDE = 0x100
GAP = 0x80
HTIF = BASE + 0x1000


@contextmanager
def _placed() -> Generator[tuple[Path, list[image.Section]]]:
    with _products() as root:
        raw = c.load(root)
        sections = []
        for index, name in enumerate(IMAGES):
            member = next(m for m in raw["members"] if m["id"] == name)
            base = BASE + index * STRIDE
            member["placement"] = {"text_base": hex(base), "text_bytes": GAP,
                                   "data_base": hex(base + GAP), "data_bytes": GAP}
            member["entry"] = "_start"
            sections.append(image.Section(f".text.{name}", base,
                                          bytearray([index + 1] * 4), executable=True))
            if index % 2:
                sections.append(image.Section(f".data.{name}", base + GAP,
                                              bytearray([index + 2] * 8), writable=True))
        raw["tohost"] = hex(HTIF)
        sections.append(image.Section(".htif", HTIF, bytearray(8), writable=True))
        sections.append(image.Section(".handler_graph", int(raw["graph_placement"]["base"], 16),
                                      bytearray((root / GRAPH).read_bytes())))
        _write(root, raw)
        c.emit(root, c.EXAMPLE, PROJECT)
        yield root, sections


def _inspect(root: Path) -> tuple[int, str]:
    return _invoke(root, "check-build-record", "--record", RECORD, "--installed-layout")


def _write_image(root: Path, sections: list[image.Section], entry: int = BASE) -> None:
    image.write_elf(root / IMAGE, sections, {}, entry)


def _inventory() -> None:
    with _placed() as (root, sections):
        # Reverse header order to exercise physical rather than declaration order.
        _write_image(root, list(reversed(sections)))
        code, output = _build(root)
        ensure(code == 0, output)
        before = (root / RECORD).read_bytes()
        code, output = _inspect(root)
        ensure(code == 0, output)
        result = json.loads(output)
        ensure(result["kind"] == "installed-layout-observation" and
               result["production_admission"] is False and result["final_target_acceptance"] is False,
               "load observation is neither a producer verdict nor admission")
        ensure(result["image"] == c.reference(root, IMAGE) and result["entry"] == BASE,
               "exact image identity and first member entry")
        ensure(result["build_record_sha256"] == c.digest(composer.canonical_bytes(json.loads(before))),
               "observation binds the canonical saved record")
        ensure([m["member"] for m in result["members"]] == IMAGES, "complete image roster")
        artifacts = json.loads(before)["artifacts"]
        ensure([m["artifact"] for m in result["members"]] == [artifacts[name + "-artifact"] for name in IMAGES],
               "each member retains its independent artifact identity")
        by_base = {region["base"]: region for region in result["reservations"]}
        ensure(len(by_base) == 14, "six text/data reservations and graph/tohost")
        for index, name in enumerate(IMAGES):
            base = BASE + index * STRIDE
            ensure(by_base[base]["name"] == name + " text" and by_base[base]["reserved_bytes"] == GAP,
                   "declaration supplies per-member reservation")
            ensure(by_base[base]["loaded"] == {"bytes": 4, "sha256": c.digest(bytes([index + 1] * 4))},
                   "physical text extent and digest")
            expected_data = {"bytes": 8, "sha256": c.digest(bytes([index + 2] * 8))} if index % 2 else None
            ensure(by_base[base + GAP]["loaded"] == expected_data, "empty data reservations remain visible")
        ensure(by_base[HTIF]["loaded"] == {"bytes": 8, "sha256": c.digest(bytes(8))}, "HTIF load")
        ensure((root / RECORD).read_bytes() == before, "read-only observation preserves the saved record")


def _unplaced() -> None:
    with _products() as root:
        ensure(_build(root)[0] == 0 and _check(root)[0] == 0, "existing partial development record remains supported")
        code, output = _inspect(root)
        ensure(code == 1 and "unresolved mmode-firmware placement or entry" in output, output)


def _incompatible_layout() -> None:
    for kind, phrase in (("missing", "missing required load for kernel text"),
                         ("unreserved", "no reserved load start"),
                         ("permissions", "incompatible load extent or permissions for kernel text"),
                         ("size", "incompatible load extent or permissions for kernel text"),
                         ("htif", "tohost does not cover its doubleword"),
                         ("entry", "ELF entry differs from the first member")):
        with _placed() as (root, sections):
            kernel = next(section for section in sections if section.name == ".text.kernel")
            if kind == "missing":
                sections.remove(kernel)
            elif kind == "unreserved":
                kernel.addr += 4
            elif kind == "permissions":
                kernel.executable = False
            elif kind == "size":
                kernel.data = bytearray(GAP + 4)
                # Keep the image load intervals disjoint so the declaration-bound
                # size check, rather than ELF overlap validation, decides the case.
                sections.remove(next(section for section in sections if section.name == ".data.kernel"))
            elif kind == "htif":
                next(section for section in sections if section.name == ".htif").data = bytearray(4)
            _write_image(root, sections, entry=kernel.addr if kind == "entry" else BASE)
            code, output = _build(root)
            ensure(code == 0, output)
            before = (root / RECORD).read_bytes()
            code, output = _inspect(root)
            ensure(code == 1 and phrase in output, output)
            ensure((root / RECORD).read_bytes() == before, "layout refusal preserves the build record")


def cases() -> list[Case]:
    return [Case("complete-physical-layout-inventory", _inventory),
            Case("unplaced-development-record", _unplaced),
            Case("incompatible-declared-load-layout", _incompatible_layout)]

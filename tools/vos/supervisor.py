# SPDX-License-Identifier: Apache-2.0
"""Bounded supervisor C compared by conversion with SupervisionTree.v.

The native harness computes answers. Those answers become equality examples over
the shipped Gallina definitions, compiled with the locked proof switch. Python
generates inputs and syntax; it does not compute the reference answers. This is
focused differential evidence, not proof-gate or target acceptance.
"""

import itertools
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from vos import composition, env, gallina, proof_staging
from vos.receipts import digest as _digest

DETECTORS: Final = (
    "PoolLow", "PoolExhausted", "OldestWaiterPastBound", "QuarantineBacklogPastBound",
    "ReleaseMissedDeadline", "RestartRatePastBound", "PopulationCeilingReached",
    "CheckpointSpaceUnavailable",
)
ACTIONS: Final = (
    "RefuseTheNewRequest", "ShedOwnerLocalState", "SuspendNamedTenant",
    "CheckpointAndTerminateNamedTenant", "TerminateOwnershipClosedGroup",
    "StepDownPopulationRung", "DisableNonessentialService", "RestartOwningSubtree",
    "FailStopOwningSubsystem", "EscalateToRotReset",
)
SOURCES: Final = ("src/supervisor.c", "src/effects.c",
                  "test/host.c", "test/effects.c")
MANIFESTS: Final = ("manifest.c", "manifest.json")
KERNEL_SOURCES: Final = ("src/context.c",)
KERNEL_HEADERS: Final = ("include/vos_kernel.h", "include/vos_platform.h")
CFLAGS: Final = ("-std=c17", "-O1", "-Wall", "-Wextra",
                 "-Wstrict-prototypes", "-Werror", "-pedantic")
MAX_COMPARISON_NAT: Final = 100
WAITS: Final = ("Finite host C/reference and generated-manifest consumer agreement; "
               "authenticated target handoff, production admission and full-roster "
               "boot/fault observations remain open.")


@dataclass(frozen=True)
class Comparison:
    """One C input and corresponding Gallina expressions with result kinds."""

    inputs: tuple[int, ...]
    expressions: tuple[str, ...]
    kinds: tuple[str, ...]


def nat_list(values: tuple[int, ...]) -> str:
    text = "nil"
    for value in reversed(values):
        text = f"(cons {value} {text})"
    return text


def _order_cases(order: tuple[int, ...], machine: str) -> list[Comparison]:
    count = len(order)
    orders = [order]
    orders.extend((*order[:i], order[i + 1], order[i], *order[i + 2:]) for i in range(count - 1))
    orders += [order[:i] + order[i + 1:] for i in range(count)]
    orders += [order[i:] for i in range(1, count + 1)]
    orders += [(*order[:i], order[0], *order[i:]) for i in range(count + 1)]
    orders += [(*order[:-1], count), (count, *order)]
    return [Comparison((0, len(values), *values),
                       (f"bringup_ok {machine} {nat_list(values)}",), ("bool",))
            for values in orders]


def _decision_case(detector: int, signal: int, attempts: int, interventions: int,
                   dwell: int, boots: int, *, machine: str, respond: str) -> Comparison:
    state = f"(declared_at {attempts} {interventions} {dwell} {boots})"
    name = DETECTORS[detector]
    return Comparison(
        (1, detector, signal, attempts, interventions, dwell, boots),
        (f"spec_detect {machine} (fun _ => {signal}) {name}",
         f"spec_admits {machine} {state}",
         f"spec_limiter {machine} {state} ({respond} {name})",
         f"spec_backoff {machine} {attempts}", f"spec_boot_admit {machine} {state}"),
        ("bool", "bool", "action", "nat", "bool"))


def generated() -> list[Comparison]:
    """Generate the stable cases over the existing Gallina demo."""
    cases = _order_cases(tuple(range(5)), "demo")
    states = [(detector, signal, 0, 0, 2, 0)
              for detector in range(8) for signal in range(6)]
    states += [(index % 8, 3, attempts, interventions, dwell, boots)
               for index, (attempts, interventions, dwell, boots)
               in enumerate(itertools.product(range(7), range(5), range(4), range(4)))]
    cases += [_decision_case(*state, machine="demo", respond="demo_respond") for state in states]
    cases += [Comparison((2, u, v), (f"spec_regrant demo {u} {v}",), ("bool",))
              for u in range(5) for v in range(5)]
    return cases


def _detector_function(values: list[int], names: tuple[str, ...] = ()) -> str:
    arms = [f"| {detector} => {names[value] if names else str(value)}"
            for detector, value in zip(DETECTORS, values, strict=True)]
    return "\n".join(["fun detector => match detector with", *arms, "end"])


def _production_declarations(payload: dict[str, Any]) -> str:
    order = tuple(payload["order"])
    policy = payload["policy"]
    numbers = (*policy["threshold"], *policy["clear_threshold"], *policy["backoff"],
               policy["min_dwell"], policy["max_interventions"], policy["boot_bound"], policy["ceiling"])
    if any(value > MAX_COMPARISON_NAT for value in numbers):
        raise ValueError("generated policy exceeds the bounded Gallina comparison domain")
    edge_arms = []
    for holder, mask in enumerate(payload["edges"]):
        edge = "false"
        for unit in range(len(order)):
            if mask & (1 << unit):
                edge = f"orb (Nat.eqb designated {unit}) ({edge})"
        edge_arms.append(f"  | {holder} => {edge}")
    manifest = "\n".join(edge_arms)
    return f"""
Definition generated_machine (retired_edges : nat -> nat -> bool) : Machine := {{|
  unit_count := {len(order)};
  start_order := {nat_list(order)};
  manifest := fun holder designated => match holder with
{manifest}
  | _ => false
  end;
  retired := retired_edges;
  threshold := {_detector_function(policy["threshold"])};
  clear_threshold := {_detector_function(policy["clear_threshold"])};
  min_dwell := {policy["min_dwell"]};
  max_interventions := {policy["max_interventions"]};
  escalation := {ACTIONS[policy["escalation"]]};
  backoff_schedule := {nat_list(tuple(policy["backoff"]))};
  backoff_ceiling := {policy["ceiling"]};
  boot_bound := {policy["boot_bound"]};
  respond := {_detector_function(policy["respond"], ACTIONS)};
  (* The comparisons do not read the class, ladder or scalar victim. *)
  criticality := fun _ => NonSacrificable;
  ladder := fun _ => nil;
  victim := 0
|}}.
Definition generated_unretired : Machine := generated_machine (fun _ _ => false).
Definition generated_retire (holder designated : nat) : Machine :=
  generated_machine (fun u v => andb (Nat.eqb u holder) (Nat.eqb v designated)).
"""


def _around(value: int) -> range:
    return range(max(0, value - 1), value + 2)


def production_comparison(projection: bytes) -> tuple[list[Comparison], str]:
    """Translate the checked projection into inputs and a finite Gallina machine."""
    payload = json.loads(projection)["payload"]
    declarations = _production_declarations(payload)
    order = tuple(payload["order"])
    policy = payload["policy"]
    machine = "generated_unretired"
    cases = _order_cases(order, machine)
    for detector, threshold in enumerate(policy["threshold"]):
        states = [(threshold, 0, interventions, dwell, boots)
                  for interventions, dwell, boots in itertools.product(
                      _around(policy["max_interventions"]), _around(policy["min_dwell"]),
                      _around(policy["boot_bound"]))]
        states.extend((signal, attempts, 0, 0, 0)
                      for signal, attempts in itertools.product(_around(threshold), range(len(policy["backoff"]) + 2)))
        cases.extend(_decision_case(detector, *state, machine=machine, respond=f"respond {machine}")
                     for state in dict.fromkeys(states))
    for holder, designated in itertools.product(range(len(order)), repeat=2):
        for retired in (0, 1):
            instance = f"(generated_retire {holder} {designated})" if retired else machine
            cases.append(Comparison((2, holder, designated, retired),
                                    (f"spec_regrant {instance} {holder} {designated}",), ("bool",)))
    return cases, declarations


def comparison_source(cases: list[Comparison], output: str, *, declarations: str = "") -> str:
    """Refuse missing/extra/malformed answers; bind each to its Gallina expression."""
    rows = output.splitlines()
    if len(rows) != len(cases) or not cases:
        raise ValueError("C answer count differs from the nonempty generated input set")
    source = ["(* SPDX-License-Identifier: Apache-2.0 *)",
              "Require Import SupervisionTree."]
    if declarations:
        source.append(declarations)
    for i, (case, row) in enumerate(zip(cases, rows, strict=True)):
        fields = row.split()
        if len(fields) != len(case.expressions) or len(case.kinds) != len(case.expressions):
            raise ValueError(f"wrong column count at C answer {i}")
        for j, (field, expression, kind) in enumerate(
                zip(fields, case.expressions, case.kinds, strict=True)):
            if not field.isascii() or not field.isdecimal():
                raise ValueError(f"non-natural C answer {i} column {j}")
            value = int(field)
            if kind == "bool" and value <= 1:
                rendered = "true" if value else "false"
            elif kind == "action" and value < len(ACTIONS):
                rendered = ACTIONS[value]
            elif kind == "nat" and value <= MAX_COMPARISON_NAT:
                # A bounded test domain keeps accidental huge unary terms out.
                rendered = str(value)
            else:
                raise ValueError(f"out-of-domain C answer {i} column {j}")
            source.append(f"Example comparison_{i}_{j} : ({expression}) = {rendered} := eq_refl.")
    return "\n".join(source) + "\n"


def c_compiler() -> str | None:
    return shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")


def checked_manifest(root: Path) -> dict[str, bytes]:
    """Consume the bound production projections, retaining their checked bytes.

    Regeneration checks the declared source and producer identities. Equality of
    both projections checks the actual published C and its JSON binding rather
    than trusting a reported digest or silently rebuilding a stale projection.
    This host boundary supplies no image admission or target qualification.
    """
    expected = composition.projections(root)
    snapshots: dict[str, bytes] = {}
    for name in MANIFESTS:
        path = root / composition.GENERATED / name
        try:
            data = path.read_bytes()
        except OSError as error:
            raise composition.CompositionError(f"unreadable supervisor projection: {name}") from error
        if data != expected[name]:
            raise composition.CompositionError(f"stale supervisor projection: {name}")
        snapshots[name] = data
    return snapshots


def build_host(source: Path, binary: Path, compiler: str) -> subprocess.CompletedProcess[str]:
    binary.parent.mkdir(parents=True, exist_ok=True)
    root = source.parent.parent
    snapshot = checked_manifest(root)
    manifest = binary.parent / f"{binary.name}-manifest.c"
    manifest.write_bytes(snapshot["manifest.c"])
    built = subprocess.run(
        [compiler, *CFLAGS, "-I", str(source / "include"),
         "-I", str(root / "kernel" / "include"),
         str(manifest),
         *(str(source / name) for name in SOURCES),
         *(str(root / "kernel" / name) for name in KERNEL_SOURCES),
         "-o", str(binary)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60, check=False, cwd=binary.parent.resolve())
    if checked_manifest(root) != snapshot or manifest.read_bytes() != snapshot["manifest.c"]:
        raise composition.CompositionError("supervisor manifest changed during compilation")
    return built


def check(root: Path, work: Path, *, generated_manifest: bool = False) -> tuple[int, list[str]]:
    """Run one focused native/reference comparison, retaining artifacts in its lane."""
    work.mkdir(parents=True, exist_ok=True)
    logs = env.log_root() / env.lane_of(root) / work.name
    logs.mkdir(parents=True, exist_ok=True)
    # A failed rerun must not leave yesterday's passing receipt in this slot.
    (work / "report.json").write_text(
        json.dumps({"schema": 1, "comparison": "incomplete", "milestone_acceptance": "open"})
        + "\n", encoding="utf-8", newline="")
    out = ["== executable supervisor host core"]
    compiler = c_compiler()
    found = gallina.prover(env.ROCQ_SWITCH)
    if compiler is None or found is None:
        return 1, [f"FAIL requires native C compiler and locked switch {env.ROCQ_SWITCH}", WAITS]
    try:
        manifest_before = checked_manifest(root)
        cases, declarations = (production_comparison(manifest_before["manifest.json"])
                               if generated_manifest else (generated(), ""))
    except (ValueError, OSError) as error:
        return 1, [f"FAIL supervisor manifest: {error}", WAITS]
    proof_inputs = proof_staging.inputs(root, ("SupervisionTree.v",))
    identities = [*(root / name for name in proof_inputs),
                  *(root / name for name in proof_staging.IMPLEMENTATION_SOURCES),
                  root / "tools" / "vos" / "supervisor.py",
                  *(root / "tools" / "vos" / name for name in
                    ("receipts.py", "proofenv.py", "atomic.py")),
                  root / "components/supervisor" / "include" / "vos_supervisor.h",
                  root / "components/supervisor" / "include" / "vos_supervisor_effects.h",
                  root / composition.EXAMPLE,
                  *(root / composition.GENERATED / name for name in MANIFESTS),
                  *(root / "kernel" / name for name in (*KERNEL_SOURCES, *KERNEL_HEADERS)),
                  *(root / "components/supervisor" / name for name in SOURCES)]
    inputs_before = {path.relative_to(root).as_posix(): _digest(path) for path in identities}
    compiler_before = _digest(Path(compiler))
    prover_before = _digest(Path(found.argv[0]))
    binary = work / "supervisor-host"
    try:
        built = build_host(root / "components/supervisor", binary, compiler)
    except (ValueError, OSError) as error:
        return 1, [f"FAIL supervisor manifest: {error}", WAITS]
    (logs / "compile.log").write_text(built.stdout + built.stderr, encoding="utf-8", newline="")
    if built.returncode:
        return 1, ["FAIL supervisor C compile", built.stderr, WAITS]
    controls = subprocess.run([str(binary), "controls"], capture_output=True,
                              text=True, encoding="utf-8", timeout=60, check=False,
                              cwd=work.resolve())
    (logs / "controls.log").write_text(controls.stdout + controls.stderr,
                                       encoding="utf-8", newline="")
    if controls.returncode:
        return 1, ["FAIL fixed consumer controls", controls.stderr, WAITS]
    out.append(controls.stderr.strip())
    inputs = "\n".join(" ".join(map(str, case.inputs)) for case in cases) + "\n"
    (work / "inputs.txt").write_text(inputs, encoding="utf-8", newline="")
    arguments = [str(binary), "generated"] if generated_manifest else [str(binary)]
    answers = subprocess.run(arguments, input=inputs, capture_output=True,
                             text=True, encoding="utf-8", timeout=60, check=False,
                             cwd=work.resolve())
    (work / "answers.txt").write_text(answers.stdout, encoding="utf-8", newline="")
    if answers.returncode:
        return 1, ["FAIL C input/answer harness", answers.stderr, WAITS]
    try:
        source = comparison_source(cases, answers.stdout, declarations=declarations)
    except ValueError as error:
        return 1, [f"FAIL {error}", WAITS]
    # Fresh temporary child prevents stale .vo reuse without deleting an old run.
    with tempfile.TemporaryDirectory(prefix="comparison-", dir=work) as temporary:
        scratch = Path(temporary)
        (scratch / "proofs").mkdir()
        (scratch / "harness").mkdir()
        staged = proof_staging.stage(root, scratch / "proofs", ("SupervisionTree.v",))
        harness = scratch / "harness" / "SupervisorComparison.v"
        harness.write_text(source, encoding="utf-8", newline="")
        shutil.copyfile(harness, work / harness.name)
        for artifact in (*staged.sources, harness):
            compiled = gallina.compile_one(found, scratch, artifact)
            (logs / f"{artifact.stem}.log").write_text(
                compiled.stdout + compiled.stderr, encoding="utf-8", newline="")
            if compiled.returncode:
                return 1, [f"FAIL locked Gallina comparison at {artifact.name}",
                           compiled.stderr, WAITS]
        try:
            staged.validate(root)
        except (ValueError, OSError) as error:
            return 1, [f"FAIL supervisor proof inputs: {error}", WAITS]
    try:
        manifest_after = checked_manifest(root)
    except (ValueError, OSError) as error:
        return 1, [f"FAIL supervisor manifest: {error}", WAITS]
    if (manifest_before != manifest_after
            or inputs_before != {path.relative_to(root).as_posix(): _digest(path) for path in identities}
            or compiler_before != _digest(Path(compiler))
            or prover_before != _digest(Path(found.argv[0]))):
        return 1, ["FAIL source or tool bytes changed during the comparison", WAITS]
    report = {
        "schema": 1, "comparison": "passed", "milestone_acceptance": "open",
        "comparison_policy": "generated-manifest" if generated_manifest else "demo",
        "cases": len(cases), "equalities": sum(len(case.expressions) for case in cases),
        "prover": gallina.version(found), "prover_sha256": prover_before,
        "compiler": compiler, "compiler_sha256": compiler_before, "cflags": CFLAGS,
        "inputs": inputs_before, "logs": str(logs),
        "production_manifest": {name: composition.digest(data)
                                for name, data in manifest_before.items()},
        "production_admission": False,
        "binary_sha256": _digest(binary), "answers_sha256": _digest(work / "answers.txt"),
        "effect_controls": controls.stderr.strip(),
        "comparison_sha256": _digest(work / "SupervisorComparison.v"),
        "limits": WAITS,
    }
    (work / "report.json").write_text(json.dumps(report, indent=2) + "\n",
                                      encoding="utf-8", newline="")
    out += [f"ok locked Gallina conversion agrees with {len(cases)} generated C answers "
            f"({report['equalities']} equalities)", f"report: {work / 'report.json'}",
            f"logs: {logs}", WAITS]
    return 0, out

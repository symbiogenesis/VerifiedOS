# SPDX-License-Identifier: Apache-2.0
"""Supervisor differential syntax, coverage and native consumer/effect controls."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from tests.harness import TOOLS, Case, ensure
from vos import composition, toolenv
from vos import supervisor as s


def generated_domains_are_nonempty() -> None:
    cases = s.generated()
    families = {case.inputs[0] for case in cases}
    ensure(families == {0, 1, 2}, "a comparison family disappeared")
    order_cases = [case for case in cases if case.inputs[0] == 0]
    ensure(len(order_cases) == 23, "control plus twenty weakenings and two strangers")
    ensure({case.inputs[1] for case in cases if case.inputs[0] == 1} == set(range(8)),
           "a detector is absent")
    ensure(len([case for case in cases if case.inputs[0] == 2]) == 25,
           "manifest/retired edge cross-product is incomplete")


def answer_translation_uses_the_reference() -> None:
    case = s.Comparison((1,), ("spec_detect demo (fun _ => 3) PoolLow",
                               "spec_limiter demo (declared_at 0 3 2 0) RefuseTheNewRequest"),
                        ("bool", "action"))
    text = s.comparison_source([case], "1 9\n")
    ensure("Require Import SupervisionTree." in text, "lost the actual reference")
    ensure("= true := eq_refl." in text and "= EscalateToRotReset := eq_refl." in text,
           "C answers were not bound to exact Gallina equalities")
    changed = s.comparison_source([case], "0 0\n")
    ensure("= false := eq_refl." in changed and "= RefuseTheNewRequest := eq_refl." in changed,
           "answer translation silently corrected an incorrect C answer")


def malformed_answers_are_refused() -> None:
    case = s.Comparison((0,), ("bringup_ok demo nil",), ("bool",))
    for answer in ("", "0\n0\n", "0 1\n", "2\n", "-1\n", "1.0\n", "true\n", "\u0661\n"):
        try:
            s.comparison_source([case], answer)
        except ValueError:
            continue
        raise AssertionError(f"accepted malformed answer {answer!r}")
    try:
        s.comparison_source([], "")
    except ValueError:
        return
    raise AssertionError("an empty comparison passed")


def generated_policy_comparison() -> None:
    projection = (TOOLS.parent / composition.GENERATED / "manifest.json").read_bytes()
    raw = json.loads(projection)
    policy = raw["payload"]["policy"]
    policy["threshold"][1] = 9
    cases, declarations = s.production_comparison(json.dumps(raw).encode())
    decisions = [case for case in cases if case.inputs[:2] == (1, 1)]
    ensure({case.inputs[2] for case in decisions} == {8, 9, 10},
           "generation did not follow the detector's own threshold")
    ensure({case.inputs[3] for case in decisions} == set(range(len(policy["backoff"]) + 2)),
           "backoff cases omit an admitted delay or fallback")
    edge_cases = [case for case in cases if case.inputs[:3] == (2, 1, 0)]
    ensure([case.expressions[0] for case in edge_cases] ==
           ["spec_regrant generated_unretired 1 0", "spec_regrant (generated_retire 1 0) 1 0"],
           "edge and retired edge did not enter different reference machines")
    source = s.comparison_source([edge_cases[0]], "1\n", declarations=declarations)
    ensure("| PoolExhausted => 9" in source and
           "spec_regrant generated_unretired 1 0) = true := eq_refl." in source,
           "generated definition and actual C answer must share the comparison source")
    policy["threshold"][1] = s.MAX_COMPARISON_NAT + 1
    try:
        s.production_comparison(json.dumps(raw).encode())
    except ValueError as error:
        ensure("bounded Gallina comparison domain" in str(error), str(error))
    else:
        raise AssertionError("unbounded Gallina comparison was accepted")


def native_consumer_controls() -> None:
    compiler = s.c_compiler()
    ensure(compiler is not None, "guest native C compiler is missing")
    if compiler is None:
        return
    work = toolenv.environment(TOOLS.parent, sys.platform).parent / "supervisor-tests"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="native-", dir=work) as directory:
        binary = Path(directory) / "host"
        compiled = s.build_host(TOOLS.parent / "components/supervisor", binary, compiler)
        ensure(compiled.returncode == 0, compiled.stderr)
        done = subprocess.run([str(binary), "controls"], capture_output=True,
                              text=True, timeout=60, check=False)
        ensure(done.returncode == 0, done.stderr)
        ensure("fixed consumer controls" in done.stderr, "consumer controls did not report")
        ensure("generated effect executions" in done.stderr, "effect controls did not report")
        for bad in ("9\n", "0 18\n", "1 8 3 0 0 2 0\n", "2 5 0\n", "garbage\n"):
            refused = subprocess.run([str(binary)], input=bad, capture_output=True,
                                     text=True, timeout=60, check=False)
            ensure(refused.returncode != 0, f"malformed C input accepted: {bad!r}")
        generated = subprocess.run(
            [str(binary), "generated"], input="0 3 0 1 2\n1 1 3 0 0 2 0\n2 1 0 0\n2 1 0 1\n2 2 1 0\n",
            capture_output=True, text=True, timeout=60, check=False, cwd=binary.parent)
        ensure(generated.returncode == 0 and generated.stdout.splitlines() ==
               ["1", "1 1 0 1 1", "1", "0", "0"],
               f"generated order, detector, or edge decisions differ: {generated.stdout}{generated.stderr}")
        demo = subprocess.run([str(binary)], input="1 1 3 0 0 2 0\n",
                              capture_output=True, text=True, timeout=60, check=False, cwd=binary.parent)
        ensure(demo.returncode == 0 and demo.stdout.splitlines() == ["1 1 1 1 1"],
               "this control must distinguish the linked production policy from the demo")
        for edge in ("2 1 0\n", "2 1 0 2\n"):
            refused = subprocess.run([str(binary), "generated"], input=edge, capture_output=True,
                                     text=True, timeout=60, check=False, cwd=binary.parent)
            ensure(refused.returncode != 0, f"invalid retirement flag accepted: {edge!r}")


def cases() -> list[Case]:
    return [
        Case("generated comparison domains", generated_domains_are_nonempty),
        Case("answers become exact reference equalities", answer_translation_uses_the_reference),
        Case("malformed answers fail closed", malformed_answers_are_refused),
        Case("generated policy supplies bounded input and reference parameters", generated_policy_comparison),
        Case("native C consumer refusals", native_consumer_controls, lane="guest"),
    ]

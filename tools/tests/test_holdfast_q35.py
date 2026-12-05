# SPDX-License-Identifier: Apache-2.0
"""Offline Q35 receipt joins and controls that recompute the active outer digest."""

import json
import shutil
import tempfile
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

from ci import sail_emitter_qualification as emitter
from tests.harness import Case, ensure
from vos import holdfast_pin, holdfast_q35, receipts
from vos.corpus import find_root

ROOT = find_root()
INDEPENDENT_CASES = True


def _verify(root: Path, pin: dict[str, Any]) -> dict[str, Any]:
    return holdfast_q35.verify_active_q35(
        root, pin, profile_sha256=receipts.digest(root / "model/config/verifiedos.json"),
    )


def retained_q35() -> None:
    result = _verify(ROOT, holdfast_pin.load_pin(ROOT))
    ensure(result["production_qualified"] is False and result["proof_replayed"] is False
           and result["native_tools_replayed"] is False, "receipt cannot establish qualification")
    private = result["historical_private_replay"]
    ensure(private["closed_declaration_count"] == 1079
           and len(private["recursive_kernel_axioms"]) == 31
           and len(private["kernel_targets"]) == 2, "historical closure changed")
    ensure(len(result["producer_contracts"]) == 9, "incorrect producer inventory")
    ensure(sum(result["focused_check_cases"].values()) >= 29, "missing focused checks")
    ensure(result["f480_classification_landed"] is True, "named FP axioms receive their landed classification")
    ensure(result["pending_production_machine_inputs"] == ["Q35p-ii", "Q35b-ii"],
           "production inputs remain pending")


def _copy(root: Path, relative: Path | str) -> None:
    src, dst = ROOT / relative, root / relative
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(src, dst)


def _fixture(root: Path, pin: dict[str, Any]) -> Path:
    evidence = Path(holdfast_pin.EVIDENCE_REL)
    # Copy only the retained evidence and live inputs consulted by the reader.
    for relative in (
        "tools/vos", "tools/sail-tag-outcomes", "tools/sail-source.json",
        "tools/opam/sail.lock", "tools/opam/rocq.lock", "tools/opam/sail-support-qualification.json",
        "model/config/verifiedos.json", "model/model", "model/handwritten_support/riscv_extras.v",
        "docs/requirements-register.md",
        emitter.SCOPED, emitter.BUILD_INPUT, emitter.REPLAY, emitter.FROZEN, emitter.REFRESH,
        *(evidence / name for name in (
            "holdfast-q35-db9179c-20261202", "holdfast-q35-9cdf5ce-20261129",
            "q35p-holdfast-emulator-refresh-20261125", "q35-holdfast-canonical-20261124",
            "q35p-canonical-callers-20261125", "q35p-canonical-tag-effects-20261127",
        )),
    ):
        _copy(root, relative)
    active = evidence / str(pin["replays"]["q35"]["path"])
    previous = next(item for item in pin["historical_replays"]
                    if item["kind"] == "q35" and item["revision"] == pin["previous_revision"])
    for relative in (active.parent, (evidence / previous["path"]).parent):
        if not (root / relative).is_dir():
            _copy(root, relative)
    return root / active


def _report_variant(
    root: Path, pin: dict[str, Any], manifest_path: Path, mutate: Callable[[dict[str, Any]], object],
    diagnostic: str,
) -> None:
    report_path = manifest_path.with_name("report.json")
    original_report = report_path.read_bytes()
    original_manifest = manifest_path.read_bytes()
    report = json.loads(original_report)
    manifest = json.loads(original_manifest)
    mutate(report)
    replacement = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    manifest["files"]["report.json"].update(
        bytes=len(replacement), sha256=receipts.digest_bytes(replacement),
    )
    rewritten = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    variant = deepcopy(pin)
    variant["replays"]["q35"]["sha256"] = receipts.digest_bytes(rewritten)
    try:
        report_path.write_bytes(replacement)
        manifest_path.write_bytes(rewritten)
        _refuses(root, variant, diagnostic)
    finally:
        report_path.write_bytes(original_report)
        manifest_path.write_bytes(original_manifest)


def _refuses(root: Path, pin: dict[str, Any], diagnostic: str) -> None:
    try:
        _verify(root, pin)
    except holdfast_q35.Q35ReceiptError as exc:
        ensure(diagnostic in str(exc), f"incorrect refusal: {exc}")
    else:
        raise AssertionError(f"accepted changed Q35 input: {diagnostic}")


def recomputed_manifest_controls() -> None:
    pin = holdfast_pin.load_pin(ROOT)
    with tempfile.TemporaryDirectory(prefix="vos-holdfast-q35-") as temp:
        root = Path(temp)
        manifest = _fixture(root, pin)
        _verify(root, pin)
        for mutate, message in (
            (lambda report: report["private_replay"].update(closed_declaration_count=1078),
             "private replay inventory"),
            (lambda report: report["private_replay"]["recursive_kernel_axioms"].__setitem__(0, "other.axiom"),
             "private replay inventory"),
            (lambda report: report["retained_caller_replay"].update(historical_recursive_kernel_targets=[]),
             "retained caller identity"),
            (lambda report: report["emitter_preflight"].update(status="qualified"),
             "recorded emitter preflight"),
            (lambda report: report["emulator_pair"]["patched"].update(sail_sha256="0" * 64),
             "historical emulator identities"),
            (lambda report: report["holdfast"]["producer_contracts"].pop("q25am"),
             "producer contract inventory"),
            (lambda report: report["holdfast"]["producer_contracts"]["q25am"].update(producer_clauses_sha256="0" * 64),
             "producer contract identity"),
            (lambda report: report["current_reader_sources_sha256"].clear(),
             "recorded current readers differ"),
            (lambda report: report["focused_tests"]["test_sail_tag_outcomes"].update(cases=99),
             "focused check receipt"),
            (lambda report: report["controls"]["stale_pin"].update(verdict="passed"),
             "substitution/refusal controls"),
            (lambda report: report["q25am_start"].update(status="accepted"),
             "historical prerequisite text differs"),
        ):
            _report_variant(root, pin, manifest, mutate, message)

        # No amount of rehashing the active report can replace the bound checkout bytes.
        register = root / "docs/requirements-register.md"
        text = register.read_text(encoding="utf-8")
        register.write_text(text.replace("`riscv_f32ToBF16`", "`riscv_some_other_axiom`"), encoding="utf-8")
        _refuses(root, pin, "R-06-011 classified canonical FP axiom names")
        register.write_text(text, encoding="utf-8")
        source = root / "tools/opam/rocq.lock"
        source.write_bytes(source.read_bytes() + b"\n")
        _refuses(root, pin, "live caller input differs")


def cases() -> list[Case]:
    return [
        Case("retained native development identities, pending production inputs", retained_q35),
        Case("recomputed manifest and changed source refusal controls", recomputed_manifest_controls),
    ]

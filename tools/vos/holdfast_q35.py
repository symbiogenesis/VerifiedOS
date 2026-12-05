# SPDX-License-Identifier: Apache-2.0
"""Check the retained Q35 development receipt without invoking native tools."""

import gzip
import importlib
import json
import re
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any, Final, cast

from ci import sail_emitter_qualification as emitter
from vos import holdfast_pin, python_dependencies, receipts, register
from vos.jsonutil import unique_object

# The immutable native anchors are also named by the Q35 replay producer.
_CALLER: Final = "holdfast-q35-db9179c-20261202"
_CALLER_SHA: Final = "b21a457291162450c68d167ff49738b271ab6bb3e697d1a72d737a1729eaee21"
_EMULATOR: Final = "holdfast-q35-9cdf5ce-20261129"
_EMULATOR_SHA: Final = "1d22a1a2382f7ee6a0b9e697473ace5eefcd495a496e65d4de02c59baa39c1fa"
_PAIR: Final = "q35p-holdfast-emulator-refresh-20261125"
_PRODUCERS: Final = frozenset((
    "q25am", "q25an", "q25ao", "q25ap", "q25aq", "q25ar", "q25as", "q25at", "q25ba",
))
_READER: Final = "tools/vos/proofaudit.py"
# The historical caller used the default printing mode before the opt-in mode.
_READER_CHANGE: Final = (
    "4e40105a6abeda8b9efcbd680fe98fbbdd66baf9d7ac366e3d5ab480deac1a78",
    "794d2e491edf5e1152540606c8ca8acbbed968804091af0a03d141bba518e15d",
)
_TESTS: Final = {
    "test_sail_emitter_qualification": "emitter-tests.log",
    "test_sail_tag_outcomes": "tag-outcomes-tests.log",
}
_HEX: Final = {40: re.compile(r"[0-9a-f]{40}"), 64: re.compile(r"[0-9a-f]{64}")}


class Q35ReceiptError(ValueError):
    """The retained Q35 receipt or an input it binds is inconsistent."""


def _require(condition: bool, label: str) -> None:
    if not condition:
        raise Q35ReceiptError(label)


def _hex(value: object, width: int) -> bool:
    return isinstance(value, str) and _HEX[width].fullmatch(value) is not None


def _path(root: Path, name: str) -> Path:
    portable = PurePosixPath(name)
    _require(bool(name) and ":" not in name and "\\" not in name
             and not portable.is_absolute() and ".." not in portable.parts,
             f"unsafe Q35 evidence path {name!r}")
    path = (root / name).resolve()
    _require(path.is_relative_to(root.resolve()) and path.is_file(),
             f"missing or escaping Q35 evidence path {name!r}")
    return path


def _json(raw: bytes, label: str) -> dict[str, Any]:
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    _require(isinstance(value, dict), f"{label}: expected JSON object")
    return cast(dict[str, Any], value)


class _Bundle:
    """Read only manifest-bound decoded and stored bytes from a retained bundle."""

    def __init__(self, evidence: Path, relative: str, expected_sha: str) -> None:
        self.path = _path(evidence, relative)
        raw = self.path.read_bytes()
        _require(_hex(expected_sha, 64) and receipts.digest_bytes(raw) == expected_sha,
                 f"Q35 manifest digest mismatch: {relative}")
        self.files = _json(raw, relative)["files"]
        _require(isinstance(self.files, dict) and bool(self.files),
                 f"Q35 manifest files missing: {relative}")

    def member(self, name: str) -> bytes:
        info = self.files[name]
        _require(info["path"] == name, f"Q35 member path differs: {name}")
        raw = _path(self.path.parent, name).read_bytes()
        if info["encoding"] == "gzip":
            _require(len(raw) == info["stored_bytes"]
                     and receipts.digest_bytes(raw) == info["stored_sha256"],
                     f"Q35 stored member identity differs: {name}")
            raw = gzip.decompress(raw)
        else:
            _require(info["encoding"] == "identity", f"Q35 member encoding differs: {name}")
        _require(len(raw) == info["bytes"] and receipts.digest_bytes(raw) == info["sha256"],
                 f"Q35 member identity differs: {name}")
        return raw

    def document(self, name: str) -> dict[str, Any]:
        return _json(self.member(name), name)


def _caller(root: Path, evidence: Path, report: Mapping[str, Any]) -> dict[str, Any]:
    closure = importlib.import_module("sail-tag-outcomes.canonical_closure")
    bundle = _Bundle(evidence, f"{_CALLER}/manifest.json", _CALLER_SHA)
    _require(report["caller_replay_manifest_sha256"] == _CALLER_SHA,
             "Q35 caller manifest is not the retained native anchor")
    native = bundle.document("report.json")
    inputs = bundle.document("inputs.json.gz")
    assumptions = bundle.document("assumptions.json.gz")
    kernel = bundle.document("kernel-check.json")
    installed = bundle.document("installed-comparison.json")
    recipe_rel = "tools/sail-tag-outcomes/candidate.json"
    recipe = _json(_path(root, recipe_rel).read_bytes(), recipe_rel)
    frozen = recipe["frozen_canonical_conservativity_manifest"]
    bound_files = {
        "driver_sha256": "tools/sail-tag-outcomes/canonical_closure.py",
        "candidate_recipe_sha256": recipe_rel,
        "support_recipe_sha256": "tools/opam/sail-support-qualification.json",
        "canonical_diagnostic_manifest_sha256": closure.CANONICAL_DIAGNOSTIC_MANIFEST_REL,
        "canonical_callers_manifest_sha256": closure.CANONICAL_CALLERS_MANIFEST_REL,
        "frozen_canonical_conservativity_manifest_sha256": frozen["path"],
        "tag_interpreter_source_sha256": "tools/sail-tag-outcomes/TagInterpreter.v",
        "tag_conservativity_source_sha256": "tools/sail-tag-outcomes/TagConservativity.v",
        "canonical_bridge_source_sha256": closure.CANONICAL_BRIDGE_REL,
        "canonical_tag_conservativity_source_sha256": "tools/sail-tag-outcomes/CanonicalTagConservativity.v",
    }
    checked = {path: inputs[key] for key, path in bound_files.items()}
    checked.update(native["private_replay"]["verifiedos_producer_lock_sha256"])
    for path, expected in checked.items():
        _require(receipts.digest(_path(root, path)) == expected,
                 f"Q35 live caller input differs: {path}")

    recorded_readers = inputs["reading_sources_sha256"]
    readers = {name: receipts.digest(_path(root, name))
               for name in python_dependencies.sources(root, (_READER,))}
    if readers != recorded_readers:
        _require(
            (recorded_readers.get(_READER), readers.get(_READER)) == _READER_CHANGE
            and {k: v for k, v in readers.items() if k != _READER}
            == {k: v for k, v in recorded_readers.items() if k != _READER},
            "Q35 live proof reader closure differs",
        )
    _require(report["current_reader_sources_sha256"] == readers, "Q35 recorded current readers differ")
    closure.verify_frozen_canonical_closure(
        _path(root, frozen["path"]), frozen["sha256"], assumptions, kernel, installed,
    )
    targets = list(closure.KERNEL_CHECK_MODULES)
    axioms = sorted(closure.EXPECTED_CANONICAL_FP_AXIOMS)
    # The register, already an executable input, owns the list and its review act.
    # The historical report predates this disposition; do not copy its stale status.
    register_text = _path(root, register.REGISTER).read_text(encoding="utf-8")
    entries = re.findall(r"^\*\*R-06-011\*\* IS: [^\n]+$", register_text, re.MULTILINE)
    _require(len(entries) == 1 and
             sorted(f"rv64d.{name}" for name in re.findall(r"`(riscv_[A-Za-z0-9_]+)`", entries[0])) == axioms,
             "Q35 R-06-011 classified canonical FP axiom names differ")
    closed = assumptions["total_declarations"]
    _require(kernel["target_modules"] == targets and kernel["expected_axioms"] == axioms,
             "Q35 native kernel target or exact classified FP closure differs")
    inventory = bundle.files["inputs.json.gz"]["sha256"]
    retained = {
        "bound_input_inventory": inventory,
        "checkout_sha256": checked,
        "reader_sources_sha256": recorded_readers,
        "historical_closed_declarations": closed,
        "historical_recursive_kernel_targets": targets,
        "historical_recursive_kernel_axioms": axioms,
    }
    private = {
        "status": "reused",
        "bound_input_inventory": inventory,
        "whole_term_module_count": len(inputs["whole_term_files"]),
        "support_module_count": len(inputs["canonical_support_modules"]),
        "stdpp_file_count": len(inputs["stdpp_sha256"]),
        "reader_source_count": len(readers),
        "closed_declaration_count": closed,
        "kernel_targets": targets,
        "recursive_kernel_axioms": axioms,
    }
    _require(report["retained_caller_replay"] == retained, "Q35 retained caller identity differs")
    _require(report["private_replay"] == private, "Q35 private replay inventory or closure differs")

    # Reuse only audited historical identities; no claim is made about live native .vo files.
    return {"native_report": native, "private": private}


def _emulator(root: Path, evidence: Path, report: Mapping[str, Any], profile_sha256: str) -> dict[str, Any]:
    live = emitter.preflight_checkout(root)
    actual = report["emitter_preflight"]
    _require(isinstance(actual["checkout"], str) and bool(actual["checkout"])
             and {k: v for k, v in actual.items() if k != "checkout"}
             == {k: v for k, v in live.items() if k != "checkout"},
             "Q35 recorded emitter preflight differs from live checkout")
    _require(actual["model_inputs"]["configuration_sha256"] == profile_sha256,
             "Q35 current configuration differs from cross-bundle profile")
    prior = _Bundle(evidence, f"{_EMULATOR}/manifest.json", _EMULATOR_SHA).document("emulator-identity.json")
    pair = _Bundle(evidence, f"{_PAIR}/manifest.json", prior["retained_manifest_sha256"])
    pair_inputs = {current: prior[historical] for current, historical in (
        ("sources_aggregate", "retained_source_aggregate"),
        ("configuration_sha256", "retained_configuration_sha256"),
        ("project_file_sha256", "retained_project_sha256"),
    )}
    _require(report["emulator_pair_model_inputs"] == pair_inputs
             and pair_inputs["configuration_sha256"] == profile_sha256,
             "Q35 historical emulator inputs differ")
    _require(report["emulator_pair"] == prior["populations"]
             and set(prior["populations"]) == {"stock", "patched"},
             "Q35 historical emulator identities differ")
    comparison = pair.document("comparison.json")
    _require(comparison["status"] == "identical" and comparison["comparisons"] == {
        "sail_riscv_config_schema.json": True, "sail_riscv_model.cpp": True, "sail_riscv_model.h": True,
    }, "Q35 historical emulator output comparison differs")
    output_identities = {}
    for label, population in prior["populations"].items():
        name = f"{label}.json"
        _require(population["flags_source"] == name and population["verdict"] == "matches"
                 and population["toolchain_differences"] == []
                 and pair.files[name]["sha256"] == population["retained_receipt_sha256"],
                 f"Q35 retained {label} emulator verdict or receipt differs")
        emission = pair.document(name)
        _require(emission["status"] == "complete" and emission["exit"] == 0
                 and "--dsequential" in emission["argv"],
                 f"Q35 historical {label} emulator execution differs")
        output_identities[label] = emission["outputs"]
        toolchain = emission["toolchain"]
        _require(toolchain["sail"]["sha256"] == population["sail_sha256"]
                 and toolchain["z3"]["sha256"] == population["solver_sha256"]
                 and toolchain["library"]["aggregate"] == population["library_aggregate"]
                 and {item["path"]: item["sha256"] for item in toolchain["loaded_plugins"]}
                 == population["plugins"],
                 f"Q35 retained {label} emulator tool identity differs")
    _require(output_identities["stock"] == output_identities["patched"],
             "Q35 historical emulator generated outputs differ")
    return {"current_model_inputs": live["model_inputs"], "historical_model_inputs": pair_inputs,
            "historical_populations": sorted(prior["populations"])}


def _continuity(
    report: Mapping[str, Any], previous: Mapping[str, Any], native: Mapping[str, Any],
    revision: str, previous_revision: str,
) -> list[str]:
    holdfast = report["holdfast"]
    _require(holdfast["revision"] == revision and holdfast["previous_revision"] == previous_revision
             and previous["holdfast"]["revision"] == previous_revision,
             "Q35 HoldFast revision continuity differs")
    contracts = holdfast["producer_contracts"]
    prior = previous["holdfast"]["producer_contracts"]
    anchor = native["holdfast"]["producer_contracts"]
    _require(set(contracts) == set(prior) == set(anchor) == _PRODUCERS,
             "Q35 producer contract inventory differs")
    for name, entry in contracts.items():
        _require(set(entry) == {"before_sha256", "after_sha256", "producer_clauses_sha256", "non_contract_changed"}
                 and all(_hex(entry[key], 64) for key in ("before_sha256", "after_sha256", "producer_clauses_sha256"))
                 and entry["before_sha256"] == prior[name]["after_sha256"]
                 and entry["producer_clauses_sha256"] == prior[name]["producer_clauses_sha256"]
                 == anchor[name]["producer_clauses_sha256"]
                 and entry["non_contract_changed"] is (entry["before_sha256"] != entry["after_sha256"]),
                 f"Q35 producer contract identity differs: {name}")
    files = holdfast["consumer_files"]
    old_files = previous["holdfast"]["consumer_files"]
    owners = set(holdfast_pin.Q35_SOURCE_PRODUCERS)
    _require(owners <= files.keys() and owners <= old_files.keys(), "Q35 producer source inventory is incomplete")
    for path, identity in files.items():
        _require(set(identity) == {"before", "after"}
                 and all(value is None or _hex(value, 40) for value in identity.values())
                 and (identity["before"] is not None or identity["after"] is not None)
                 and (path not in owners or (
                     identity["before"] is not None and identity["after"] is not None
                     and identity["before"] == old_files[path]["after"])),
                 f"Q35 producer source continuity differs: {path}")
    changed = sorted(path for path in owners if files[path]["before"] != files[path]["after"])
    _require(changed == holdfast["changed_producer_files"], "Q35 changed producer source inventory differs")
    # Historical stop clauses are retained as received, not a current PLAN disposition.
    for key in ("q25am_start", "q25ao_start", "q35p_next_input"):
        _require(report[key] == native[key], f"Q35 historical prerequisite text differs: {key}")
    return sorted(contracts)


def _verify(
    root: Path, pin: Mapping[str, Any], profile_sha256: str,
) -> dict[str, Any]:
    evidence = root / holdfast_pin.EVIDENCE_REL
    revision, previous_revision = pin["revision"], pin["previous_revision"]
    _require(_hex(revision, 40) and _hex(previous_revision, 40) and revision != previous_revision,
             "Q35 pin revisions differ from expected identities")
    active = pin["replays"]["q35"]
    bundle = _Bundle(evidence, active["path"], active["sha256"])
    _require(set(bundle.files) == {"report.json", *_TESTS.values()}, "Q35 active member inventory differs")
    report = bundle.document("report.json")
    _require(set(report) == {
        "schema", "scope", "driver_path", "driver_sha256", "verifiedos_revision",
        "previous_handoff_manifest_sha256", "caller_replay_manifest_sha256",
        "holdfast", "emitter_preflight", "emulator_pair", "emulator_pair_model_inputs",
        "current_reader_sources_sha256", "retained_caller_replay", "private_replay",
        "focused_tests", "controls", "q25am_start", "q25ao_start", "q35p_next_input",
    }, "Q35 active report inventory differs")
    _require(report["schema"] == "verifiedos-holdfast-q35-rebind/14"
             and report["scope"] == "checkout and native inputs"
             and report["driver_path"] == "tools/vos/holdfast_pin_replay.py"
             and _hex(report["driver_sha256"], 64) and _hex(report["verifiedos_revision"], 40),
             "Q35 report scope or producer identity differs")
    candidates = [entry for entry in pin["historical_replays"]
                  if entry["kind"] == "q35" and entry["revision"] == previous_revision]
    _require(len(candidates) == 1 and candidates[0]["sha256"] == report["previous_handoff_manifest_sha256"],
             "Q35 predecessor manifest identity differs")
    predecessor = _Bundle(evidence, candidates[0]["path"], candidates[0]["sha256"]).document("report.json")
    caller = _caller(root, evidence, report)
    contracts = _continuity(report, predecessor, caller["native_report"], revision, previous_revision)
    emulator = _emulator(root, evidence, report, profile_sha256)
    _require(report["controls"] == {
        "stale_pin": {"verdict": "refused", "diagnostic": f"expected current HoldFast pin {revision}"},
        "changed_producer_clause": {"verdict": "refused", "diagnostic": "HoldFast producer contract changed: q25am"},
    }, "Q35 substitution/refusal controls differ")
    focused = report["focused_tests"]
    _require(set(focused) == set(_TESTS), "Q35 focused check inventory differs")
    for module, log in _TESTS.items():
        raw = bundle.member(log)
        match = re.fullmatch(
            rf"=== tests ===\nok {module}: ([1-9]\d*) case\(s\)\n"
            r"the tools behave as their tests hold them to\.\n", raw.decode("utf-8"),
        )
        _require(match is not None, f"Q35 focused check log is not a passing verdict: {module}")
        count = int(cast(re.Match[str], match)[1])
        _require(count >= caller["native_report"]["focused_tests"][module]["cases"]
                 and count >= predecessor["focused_tests"][module]["cases"],
                 f"Q35 focused check inventory shrank: {module}")
        _require(focused[module] == {"cases": count,
                                    "sha256": receipts.digest_bytes(raw)},
                 f"Q35 focused check receipt differs: {module}")
    return {
        "manifest_sha256": active["sha256"],
        "caller_manifest_sha256": _CALLER_SHA,
        "historical_private_replay": caller["private"],
        "emitter": emulator,
        "producer_contracts": contracts,
        "focused_check_cases": {name: result["cases"] for name, result in focused.items()},
        "proof_replayed": False,
        "native_tools_replayed": False,
        "pending_hosted": ["Q35o-ii", "Q35q", "Q35n-ii"],
        "pending_production_machine_inputs": ["Q35p-ii", "Q35b-ii"],
        "f480_classification_landed": True,
        "production_qualified": False,
    }


def verify_active_q35(root: Path, pin: Mapping[str, Any], *, profile_sha256: str) -> dict[str, Any]:
    """Recheck retained machine inputs; do not imply production or fresh proof acceptance."""
    try:
        return _verify(root, pin, profile_sha256)
    except Q35ReceiptError:
        raise
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Q35ReceiptError(f"invalid Q35 receipt or bound input: {error}") from error

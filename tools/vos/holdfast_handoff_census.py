# SPDX-License-Identifier: Apache-2.0
"""Independent checks of the reviewed HoldFast producer census and packet core.

The census is the consumer's reviewed expectation for the schema-1 handoff at
8cb76e0, not an inventory reconstructed from the untrusted producer ledger.
Older retained handoffs used the same schema but predate the stronger control.
Future revisions must satisfy the reviewed census or supply a new reviewed
expectation; a changed revision cannot turn off these checks.
"""

import re
from collections.abc import Mapping
from typing import Final, cast

# The historical handoff revisions already supported by the readiness reader.
# A new revision is not historical merely because its evidence lacks a field.
LEGACY_REVISIONS: Final = frozenset({
    "f594585fed3430e7c385f661ff73e3d70a6b4762",
    "f64137a5f3c71def5f28e432054cb1635306afd8",
    "fed50ab17284e0e077467f183abef6658e4aeecc",
    "6b58087420739a35ba504bf8bf3f9f0f121c8961",
    "ab6802087abbe75a7c94d50fe7a7684b7c7db721",
    "9e354edceff349c1c94ca749c6c014e65432f1d9",
    "4ded1d72e021a409b0da8fc14dc2601a43bd906c",
    "94a5d8832267a9db640c1b575ca7a3315ab74b15",
    "3969cf3d1df68c61657c6f57594b3d001b968030",
    "72816185b77746ce789660e8e30a172abdb9dcce",
    "3476540ad1f9ecd85de367dc329e21ab4ba3855c",
    "3ad4cb88de59b5bf0773cba2786f9d3c30974c18",
    "5a1cc2b1ccf992a69953a3905a4323eb1b74c872",
    "6cb9e015187a61a3718d066ba51c12c1ba194923",
    "930ab67026cf4a85d007f4108747585004e72dec",
    "d781e97e8e7571f08ae4be7e80ac9689eaca19a3",
    "dce693784bc2afab6a9a3c957dff468d78ac76b3",
    "e7a33875740ca8d8513f5680f96761c8045e5515",
    "483efb37d91e34b2d7c86cb037a5cdc24e1546e1",
    "6e00873d5fe0a85ffd954e099cc71fa6cfb75660",
    "faab8f01a17d0b474c9eddab08dec7a315848cd9",
    "6d4c8a208438190dce280a128f95852cbd9e51b1",
})

REVIEWED_REVISION: Final = "8cb76e0c6328f3eed1d7ce79494fdd262656a201"

# Review the producer's exact scope and the core checker/proof pair together.
_REVIEWED_SOURCES: Final = {
    "tools/toolchain/verifiedos_handoff.py": "2febbfa42f736104b0998366b27e44e6fbabe699bad51d9840f9a9b890e518bb",
    "tools/toolchain/core_soundness.py": "a063500ea75d6f968b17c774f4f6bb19658d70ad8239f592acac4f071c440960",
    "tools/rocq/sync_core.v": "f34b456b0f0144d113a982f3156b630e6574e70a3012f10d0e6b3b54adcc657c",
}

_QUALIFIED: Final = "local-qualified-pending-external"
_PARTIAL: Final = "local-partial-pending-external"
_CLOSED: Final = "closed"

# Item -> (module stem, CLI arguments, status, present optional sibling stems).
# The sibling loop_borrowing.py is listed by the producer but is absent from the
# reviewed revision; lending_loop_lowering.py is the present Q25cf sibling.
_SPECS: Final[dict[str, tuple[str, str, str, tuple[str, ...]]]] = {
    "Q25ap": ("packet_entry_audit", "holdfast-parser audit-packet-entry", _QUALIFIED, ()),
    "Q25as": ("core_soundness", "holdfast-parser check-core-soundness --packet-validator", _QUALIFIED, ()),
    "Q25at": ("frontend_correspondence", "holdfast-parser check-frontend-correspondence", _PARTIAL,
              ("elaborate", "packet_source_core")),
    "Q25au": ("diagnostic_session", "holdfast-parser diagnose-session --qualify", _CLOSED, ()),
    "Q25av": ("core_repair_trial", "holdfast-parser run-repair-trial", _QUALIFIED, ()),
    "Q25aw": ("runtime_primitives", "holdfast-parser check-primitives", _QUALIFIED, ()),
    "Q25ay": ("runtime_ownership", "holdfast-parser check-ownership", _QUALIFIED, ()),
    "Q25az": ("sync_lowering", "holdfast-parser lower-sync", _QUALIFIED, ()),
    "Q25ba": ("first_slice", "holdfast-parser first-slice", _QUALIFIED, ()),
    "Q25bb": ("copy_service_trial", "holdfast-parser qualify-copy-service", _QUALIFIED, ()),
    "Q25bc": ("release_closure", "holdfast-parser qualify-release-closure", _QUALIFIED, ()),
    "Q25bd": ("maintenance_rehearsal", "holdfast-parser rehearse-maintenance", _QUALIFIED, ()),
    "Q25be": ("graded_source", "holdfast-parser check-grades", _PARTIAL, ("graded_lowering_erasure",)),
    "Q25bf": ("handler_laws", "holdfast-parser check-handlers", _QUALIFIED, ()),
    "Q25bg": ("extension_clients", "holdfast-parser check-extension-clients", _QUALIFIED, ()),
    "Q25bh": ("mutation_laws", "holdfast-parser check-cells", _QUALIFIED, ()),
    "Q25bi": ("extension_clients", "holdfast-parser check-extension-clients", _QUALIFIED, ()),
    "Q25bj": ("graded_source", "holdfast-parser check-grades", _CLOSED, ()),
    "Q25bl": ("extension_clients", "holdfast-parser check-extension-clients", _QUALIFIED, ()),
    "Q25bp": ("assurance_presets", "holdfast-parser check-assurance", _QUALIFIED, ()),
    "Q25bs": ("arena_systems_trial", "holdfast-parser check-arena-trial", _QUALIFIED, ()),
    "Q25bx": ("bounded_pool", "holdfast-parser check-pool", _QUALIFIED, ()),
    "Q25cd": ("two_phase_lowering", "holdfast-parser check-two-phase-lowering", _QUALIFIED, ()),
    "Q25cf": ("loans", "holdfast-borrow-compare", _PARTIAL, ("lending_loop_lowering",)),
    "Q25cg": ("proof_transfer_trial", "holdfast-parser run-proof-transfer-trial", _CLOSED, ()),
    "Q25cq": ("sync_dwarf", "holdfast-parser emit-sync-dwarf", _QUALIFIED, ()),
    "Q25cx": ("meta_descriptors", "holdfast-parser derive-codec --qualify", _CLOSED, ("meta_construction",)),
    "Q25cy": ("meta_construction", "holdfast-parser check-hygiene", _CLOSED, ()),
    "Q25dd": ("native_stage0_ir", "holdfast-parser check-native-ir", _QUALIFIED, ()),
    "Q25dt": ("lowering_inspection", "holdfast-parser inspect-lowering", _QUALIFIED, ()),
    "Q25eg": ("package_evidence", "holdfast-parser compare-package-evidence", _QUALIFIED, ()),
    "Q25ek": ("secret_tag_trial", "holdfast-parser check-secret-tag", _QUALIFIED, ()),
    "Q25em": ("release_effects", "holdfast-parser check-release-effects", _QUALIFIED, ()),
    "Q25ep": ("quotient_transfer", "holdfast-parser check-quotient", _CLOSED, ()),
    "Q25eq": ("relational_ifc", "holdfast-parser check-ifc", _QUALIFIED, ()),
    "Q25fd": ("elaboration_conversion_trial", "holdfast-parser check-graded-core", _CLOSED, ("graded_core_closure",)),
    "Q25fe": ("smt_trial", "holdfast-parser smt-trial --qualify", _CLOSED, ()),
    "Q25fg": ("opaque_loan_trial", "holdfast-parser check-opaque-loans", _QUALIFIED, ()),
    "Q25fp": ("proof_harness", "holdfast-parser proof-harness --qualify", _CLOSED, ()),
}

_PACKET_OUTCOMES: Final = {
    "framing_short": "FramingShort",
    "bad_magic_or_flags": "BadMagicOrFlags",
    "length_out_of_bounds": "LengthOutOfBounds",
    "protocol_error": "ChecksumRejected",
    "success_returned_view": "ValidatedPacket",
    "success_with_inline_proof": "ValidatedPacket",
}
_CORE_NEGATIVE_CONTROLS: Final = {
    "write_shared_pkt": "without exclusive access",
    "dropped_error_loan_restore": "leaked local loan",
    "proof_only_result_init": "Uninit",
}
_CORE_ROCQ_UNITS: Final = (
    "sync_core", "sync_core_prog_1", "sync_core_prog_2", "sync_core_prog_3",
    "sync_core_prog_4", "sync_core_prog_5", "sync_core_prog_6",
)
_SHA256: Final = re.compile(r"[0-9a-f]{64}")
_REVISION: Final = re.compile(r"[0-9a-f]{40}")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(f"HoldFast handoff census: {message}")


def _mapping(value: object, label: str) -> Mapping[str, object]:
    _require(isinstance(value, Mapping), f"{label} must be an object")
    mapped = cast(Mapping[object, object], value)
    result: dict[str, object] = {}
    for key, item in mapped.items():
        if isinstance(key, str):
            result[key] = item
        else:
            _require(False, f"{label} must have string keys")
    return result


def _module_path(stem: str) -> str:
    return f"tools/toolchain/{stem}.py"


def _closure_digest(closure: Mapping[str, object], path: str) -> str:
    digest = closure.get(path)
    if not isinstance(digest, str) or _SHA256.fullmatch(digest) is None:
        raise ValueError(f"HoldFast handoff census: source_closure lacks a valid SHA-256 for {path}")
    return digest


def _check_core_report(report: Mapping[str, object], *, live: bool) -> None:
    expected: dict[str, object] = {
        "accepted": True,
        "positive_cases": list(_PACKET_OUTCOMES),
        "packet_outcomes": _PACKET_OUTCOMES,
        "negative_controls": _CORE_NEGATIVE_CONTROLS,
        "proof_erasure_verified": True,
        "rocq_verified": True,
        "rocq_units": list(_CORE_ROCQ_UNITS),
    }
    if live:
        expected.update({"ran": True, "check": "packet-core-model"})
    _require(report.keys() == expected.keys(), "Q25as report inventory differs from reviewed core")
    for field, value in expected.items():
        observed = report[field]
        # JSON booleans must not silently compare equal to integers.
        _require(type(observed) is type(value) and observed == value,
                 f"Q25as {field} differs from reviewed core")


def validate_handoff_census(
    handoff: Mapping[str, object], *, core_report: Mapping[str, object] | None = None,
) -> None:
    """Check producer identities and the core report against the reviewed scope.

    The caller binds the manifest and (if supplied) the separately retained
    core report to their authenticated byte identities before calling. This is
    an offline consistency check; it does not replay proof or target artifacts.
    """
    revision = handoff.get("git_revision")
    if not isinstance(revision, str) or _REVISION.fullmatch(revision) is None:
        raise ValueError("HoldFast handoff census: malformed git_revision")
    if revision in LEGACY_REVISIONS:
        return
    _require(type(handoff.get("schema")) is int and handoff["schema"] == 1,
             "unsupported producer schema")
    _require(handoff.get("run_live_checks") is True and handoff.get("replay_rocq") is True,
             "reviewed handoff requires live checks and producer Rocq replay")
    closure = _mapping(handoff.get("source_closure"), "source_closure")
    for path, digest in _REVIEWED_SOURCES.items():
        _require(_closure_digest(closure, path) == digest, f"unreviewed source_closure input {path}")
    _require(_module_path("loop_borrowing") not in closure, "unreviewed Q25cf optional sibling")

    producers = _mapping(handoff.get("local_producers"), "local_producers")
    _require(producers.keys() == _SPECS.keys(), "local_producers item inventory differs from reviewed census")
    core_live: Mapping[str, object] | None = None
    for item, (stem, command, status, siblings) in _SPECS.items():
        entry = _mapping(producers[item], item)
        path = _module_path(stem)
        expected: dict[str, object] = {
            "item": item,
            "module_path": path,
            "module_sha256": _closure_digest(closure, path),
            "present": True,
            "cli_command": f"python3 tools/run.py {command}",
            "local_status": status,
            "optional_sibling_modules": {
                _module_path(sibling): _closure_digest(closure, _module_path(sibling)) for sibling in siblings
            },
        }
        _require(entry.keys() == expected.keys() | {"live_check"}, f"{item} entry fields differ from census")
        for field, value in expected.items():
            observed = entry[field]
            _require(type(observed) is type(value) and observed == value,
                     f"{item} {field} differs from source_closure or reviewed census")
        live = _mapping(entry["live_check"], f"{item}.live_check")
        _require(live.get("ran") is True and type(live.get("accepted")) is bool,
                 f"{item} live_check lacks a Boolean result from an executed check")
        if item == "Q25as":
            _check_core_report(live, live=True)
            core_live = live
    if core_report is not None:
        _check_core_report(core_report, live=False)
        _require(core_live is not None and dict(core_report) == {
            field: value for field, value in core_live.items() if field not in {"ran", "check"}
        }, "retained core report differs from handoff Q25as live_check")

# SPDX-License-Identifier: Apache-2.0
"""Focused independent census and packet core receipt refusal controls."""

import gzip
import json
from collections.abc import Callable
from copy import deepcopy
from typing import Any

from tests.harness import Case, ensure
from vos import holdfast_handoff_census
from vos.corpus import find_root

INDEPENDENT_CASES = True
_SOURCE = (
    find_root() / "docs/implementation/retained-evidence/holdfast-q25ba-6d4c8a2-20261206"
)


def _historical() -> tuple[dict[str, Any], dict[str, Any]]:
    return (
        json.loads(gzip.decompress((_SOURCE / "verifiedos-handoff.json.gz").read_bytes())),
        json.loads((_SOURCE / "core.json").read_bytes()),
    )


def _current() -> tuple[dict[str, Any], dict[str, Any]]:
    # Keep the actual retained schema and all producer items as the positive
    # fixture, substituting the independently reviewed updated source identities
    # and one changed refusal claim. This does not pretend to be a new replay.
    handoff, core = _historical()
    handoff["git_revision"] = "8cb76e0c6328f3eed1d7ce79494fdd262656a201"
    handoff["source_closure"].update({
        "tools/toolchain/verifiedos_handoff.py": "2febbfa42f736104b0998366b27e44e6fbabe699bad51d9840f9a9b890e518bb",
        "tools/toolchain/core_soundness.py": "a063500ea75d6f968b17c774f4f6bb19658d70ad8239f592acac4f071c440960",
        "tools/rocq/sync_core.v": "f34b456b0f0144d113a982f3156b630e6574e70a3012f10d0e6b3b54adcc657c",
    })
    entry = handoff["local_producers"]["Q25as"]
    entry["module_sha256"] = handoff["source_closure"]["tools/toolchain/core_soundness.py"]
    core["negative_controls"]["write_shared_pkt"] = "without exclusive access"
    entry["live_check"] = {"ran": True, "check": "packet-core-model", **deepcopy(core)}
    return handoff, core


def _refuses(mutate: Callable[[dict[str, Any], dict[str, Any]], object], expected: str) -> None:
    handoff, core = _current()
    mutate(handoff, core)
    try:
        holdfast_handoff_census.validate_handoff_census(handoff, core_report=core)
    except ValueError as error:
        ensure(expected in str(error), f"expected {expected!r} in census refusal: {error}")
        return
    raise AssertionError(f"census accepted inconsistent evidence ({expected})")


def _reviewed_and_historical() -> None:
    old, old_core = _historical()
    holdfast_handoff_census.validate_handoff_census(old, core_report=old_core)
    current, core = _current()
    ensure(len(current["local_producers"]) == 39, "positive fixture must retain the full census")
    holdfast_handoff_census.validate_handoff_census(current, core_report=core)
    holdfast_handoff_census.validate_handoff_census(current)
    # A later revision may reuse the same reviewed producer and proof scope.
    current["git_revision"] = "1" * 40
    holdfast_handoff_census.validate_handoff_census(current, core_report=core)
    # But later revisions cannot select the compatibility path by omitting the
    # newly checked evidence or claiming the historical proof identities.
    old["git_revision"] = "1" * 40
    try:
        holdfast_handoff_census.validate_handoff_census(old, core_report=old_core)
    except ValueError:
        return
    raise AssertionError("unreviewed later revision received historical exception")


def _inventory_refusals() -> None:
    _refuses(lambda h, _: h.update({"local_producers": []}), "local_producers must be an object")
    _refuses(lambda h, _: h["local_producers"].update({1: {}}), "local_producers must have string keys")
    _refuses(lambda h, _: h["local_producers"].pop("Q25fg"), "item inventory")
    _refuses(lambda h, _: h["local_producers"].update({"Q25zz": h["local_producers"]["Q25fg"]}), "item inventory")
    _refuses(lambda h, _: h["local_producers"]["Q25bi"].update({"item": "Q25bg"}), "Q25bi item")
    _refuses(lambda h, _: h["local_producers"]["Q25bi"].update({"module_path": "tools/toolchain/graded_source.py"}),
             "Q25bi module_path")
    _refuses(lambda h, _: h["local_producers"]["Q25au"].update({"local_status": "local-qualified-pending-external"}),
             "Q25au local_status")
    _refuses(lambda h, _: h["local_producers"]["Q25au"].update({"cli_command": "not-the-reviewed-command"}),
             "Q25au cli_command")
    _refuses(lambda h, _: h["local_producers"]["Q25au"].update({"present": 1}), "Q25au present")
    _refuses(lambda h, _: h["local_producers"]["Q25au"].update({"module_sha256": "1" * 64}), "Q25au module_sha256")
    _refuses(lambda h, _: h["local_producers"]["Q25au"]["live_check"].update({"ran": False}), "Q25au live_check")

    def false_absence(h: dict[str, Any], _: dict[str, Any]) -> None:
        h["source_closure"].pop("tools/toolchain/diagnostic_session.py")
        h["local_producers"]["Q25au"].update({"present": False, "module_sha256": None, "live_check": None})

    _refuses(false_absence, "source_closure lacks a valid SHA-256 for tools/toolchain/diagnostic_session.py")


def _sibling_refusals() -> None:
    _refuses(lambda h, _: h["local_producers"]["Q25at"]["optional_sibling_modules"].pop("tools/toolchain/elaborate.py"),
             "Q25at optional_sibling_modules")
    _refuses(lambda h, _: h["local_producers"]["Q25at"]["optional_sibling_modules"].update({
        "tools/toolchain/elaborate.py": "1" * 64,
    }), "Q25at optional_sibling_modules")

    def omit_both(h: dict[str, Any], _: dict[str, Any]) -> None:
        h["source_closure"].pop("tools/toolchain/lending_loop_lowering.py")
        h["local_producers"]["Q25cf"]["optional_sibling_modules"].clear()

    _refuses(omit_both, "source_closure lacks a valid SHA-256 for tools/toolchain/lending_loop_lowering.py")

    def extra_sibling(h: dict[str, Any], _: dict[str, Any]) -> None:
        h["source_closure"]["tools/toolchain/loop_borrowing.py"] = "1" * 64
        h["local_producers"]["Q25cf"]["optional_sibling_modules"]["tools/toolchain/loop_borrowing.py"] = "1" * 64

    _refuses(extra_sibling, "unreviewed Q25cf optional sibling")


def _core_source_refusals() -> None:
    _refuses(lambda h, _: h["source_closure"].pop("tools/rocq/sync_core.v"), "source_closure lacks a valid SHA-256")
    _refuses(lambda h, _: h["source_closure"].update({"tools/rocq/sync_core.v": "1" * 64}),
             "unreviewed source_closure input tools/rocq/sync_core.v")
    _refuses(lambda h, _: h["source_closure"].update({"tools/toolchain/verifiedos_handoff.py": "1" * 64}),
             "unreviewed source_closure input tools/toolchain/verifiedos_handoff.py")

    def consistent_but_unreviewed(h: dict[str, Any], _: dict[str, Any]) -> None:
        h["source_closure"]["tools/toolchain/core_soundness.py"] = "1" * 64
        h["local_producers"]["Q25as"]["module_sha256"] = "1" * 64

    _refuses(consistent_but_unreviewed, "unreviewed source_closure input tools/toolchain/core_soundness.py")
    _refuses(lambda h, _: h.update({"replay_rocq": False}), "requires live checks and producer Rocq replay")


def _live(h: dict[str, Any]) -> dict[str, Any]:
    return h["local_producers"]["Q25as"]["live_check"]


def _core_claim_refusals() -> None:
    _refuses(lambda h, _: _live(h)["negative_controls"].update({"write_shared_pkt": "undeclared write effect"}),
             "Q25as negative_controls")
    _refuses(lambda h, _: _live(h)["negative_controls"].pop("dropped_error_loan_restore"), "Q25as negative_controls")
    _refuses(lambda h, _: _live(h)["positive_cases"].pop(), "Q25as positive_cases")
    _refuses(lambda h, _: _live(h)["packet_outcomes"].update({"protocol_error": "ValidatedPacket"}),
             "Q25as packet_outcomes")
    _refuses(lambda h, _: _live(h).update({"rocq_verified": 1}), "Q25as rocq_verified")
    _refuses(lambda h, _: _live(h)["rocq_units"].__setitem__(6, "unrelated_unit"), "Q25as rocq_units")
    _refuses(lambda h, _: _live(h)["rocq_units"].pop(), "Q25as rocq_units")
    _refuses(lambda h, _: _live(h).update({"proof_erasure_verified": False}), "Q25as proof_erasure_verified")
    _refuses(lambda h, _: _live(h).update({"accepted": False}), "Q25as accepted")
    _refuses(lambda h, _: _live(h).update({"production_admission": True}), "Q25as report inventory")
    _refuses(lambda _, c: c["negative_controls"].update({"write_shared_pkt": "undeclared write effect"}),
             "Q25as negative_controls")
    _refuses(lambda _, c: c["rocq_units"].reverse(), "Q25as rocq_units")
    _refuses(lambda _, c: c.update({"proof_erasure_verified": 1}), "Q25as proof_erasure_verified")


def cases() -> list[Case]:
    return [
        Case("holdfast-handoff-census-reviewed-and-historical", _reviewed_and_historical),
        Case("holdfast-handoff-census-item-and-module-inventory", _inventory_refusals),
        Case("holdfast-handoff-census-optional-sibling-inventory", _sibling_refusals),
        Case("holdfast-handoff-census-core-source-binding", _core_source_refusals),
        Case("holdfast-handoff-census-core-claim-inventory", _core_claim_refusals),
    ]

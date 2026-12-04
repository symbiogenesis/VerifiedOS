# SPDX-License-Identifier: Apache-2.0
"""Compare supplied ring observations with their bound identities and declaration."""

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path

from vos import corpus
from vos import ring as ring_owner
from vos.ring_measurement import SCOPE, analyze, project_scalar


def _display(value: str) -> str:
    """Escape capture text for terminals without changing structured identifiers."""
    return json.dumps(value, ensure_ascii=True)[1:-1]


def _evidence(report: dict[str, object]) -> None:
    for field in ("identity", "capture_sha256", "expected_identity_sha256",
                  "declaration_sha256", "sources_sha256"):
        if field in report:
            print(f"  {field}: {json.dumps(report[field], sort_keys=True)}")


def _project_scalar(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        suggest_on_error=True, prog="run.py ring-measurement --project-scalar",
        description="Project one bounded copy-ring replay and its independently supplied charges.",
    )
    parser.add_argument("evidence", type=Path, help="scalar ring layout and expected identities")
    parser.add_argument("--charges", type=Path, required=True, help="independent scalar charge evidence")
    parser.add_argument("--elf", type=Path, required=True, help="exact scalar ELF")
    parser.add_argument("--trace", type=Path, required=True, help="exact scalar commit trace")
    args = parser.parse_args(argv)
    try:
        report = project_scalar(args.evidence.read_bytes(), args.charges.read_bytes(),
                                args.elf.read_bytes(), args.trace.read_bytes(), corpus.find_root())
        rendered = json.dumps(report, indent=2)
    except (OSError, ValueError, RecursionError) as error:
        print(f"FAIL ring-measurement scalar projection: {_display(str(error))}", file=sys.stderr)
        return 2
    print(rendered)
    return 0


def main(argv: list[str] | None = None) -> int:
    args_list = sys.argv[1:] if argv is None else argv
    if args_list[:1] == ["--project-scalar"]:
        return _project_scalar(args_list[1:])
    parser = argparse.ArgumentParser(
        suggest_on_error=True, prog="run.py ring-measurement", description=__doc__,
        epilog="Use --project-scalar --help to project a bounded scalar copy-ring replay.",
    )
    parser.add_argument("capture", type=Path, help="ring capture JSON under roster-measurement")
    parser.add_argument("--expected-identity", type=Path, required=True,
                        help="independent roster, image, composition and capture identities")
    parser.add_argument("--json", action="store_true", help="emit identities, accounting and exact rates")
    args = parser.parse_args(args_list)
    root = corpus.find_root()
    report: dict[str, object] = {"scope": SCOPE, "milestone_acceptance": "open"}
    try:
        sources = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                   for name in ("tools/vos/ring_measurement.py", "tools/vos/jsonutil.py",
                                "tools/vos/cli/ring_measurement.py",
                                "tools/vos/ring.py", "tools/vos/schema.py", "docs/implementation/contracts/roster-measurement.md")}
        report["sources_sha256"] = sources
        inputs: dict[str, bytes] = {}
        read_errors: list[OSError] = []
        for field, path in (("capture", args.capture), ("expected_identity", args.expected_identity),
                            ("declaration", root / ring_owner.DECLARATION)):
            try:
                blob = path.read_bytes()
            except OSError as error:
                read_errors.append(error)
            else:
                inputs[field] = blob
                report[f"{field}_sha256"] = hashlib.sha256(blob).hexdigest()
        # A missing input cannot hide the fingerprints of other readable inputs.
        # Keep the first read error in the same deterministic input order.
        if read_errors:
            raise read_errors[0]
        capture_blob = inputs["capture"]
        expected_blob = inputs["expected_identity"]
        # Preserve available byte identities even when analysis refuses. Roster,
        # image and composition identities are published only after validation.
        result = analyze(capture_blob, expected_blob, root)
        report.update({"identity": result.identity, "capture_sha256": result.capture_sha256,
                       "expected_identity_sha256": result.expected_identity_sha256,
                       "declaration_sha256": result.declaration_sha256, "sources_sha256": sources})
        # Decodable observations can sum or multiply into an exact value beyond
        # the interpreter's decimal conversion limit. Check the entire report
        # before publishing either a success line or partial measurements.
        try:
            rendered = json.dumps({**asdict(result), "sources_sha256": sources}, indent=2)
        except ValueError as error:
            raise ValueError(f"exact measurement report cannot be encoded as JSON: {error}") from error
    except (OSError, ValueError, RecursionError) as error:
        report.update({"verdict": "malformed", "reason": str(error)})
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"FAIL ring-measurement: {_display(str(error))}; {SCOPE}; milestone acceptance open")
            _evidence(report)
        return 2
    if args.json:
        print(rendered)
    else:
        print(f"{'FAIL' if result.findings else 'ok'} ring-measurement: {result.verdict}; "
              f"{SCOPE}; milestone acceptance open")
        for ring in result.rings:
            print(f"  {_display(ring.ring_id)}: queue {ring.queue_high_water}/{ring.capacity}, "
                  f"batch {ring.batch_high_water}/{ring.max_batch_size}, "
                  f"cost {ring.max_activation_cost}/{ring.slot_budget} declaration_units; "
                  f"unmeasured tail {ring.unmeasured_tail_ticks} ticks")
        for finding in result.findings:
            print(f"  {_display(finding)}")
        _evidence(report)
    return 1 if result.findings else 0

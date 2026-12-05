# SPDX-License-Identifier: Apache-2.0
"""Hand-counted observation boundaries and refusal controls for churn accounting."""

import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from hashlib import sha256
from io import BytesIO, StringIO, TextIOWrapper
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tests.harness import Case, ensure
from vos.allocation_churn import SCOPE, ExpectedIdentity, analyze, expected_identity, project_scalar
from vos.cli import allocation_churn as cli
from vos.jsonc import Json


def _capture() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "identity": {"roster_revision": "a" * 40, "image_sha256": "b" * 64,
                     "composition_sha256": "c" * 64},
        "complete": True,
        "window": {"start_tick": 0, "end_tick": 30, "tick_hz": 100},
        "domains": [{"id": "kernel-0", "period_ticks": 10,
                     "background_ticks_per_period": 4, "quarantine_capacity_bytes": 10}],
        "teardowns": [
            {"id": "a", "domain": "kernel-0", "retire_tick": 2, "reuse_tick": 8,
             "swept_capability_bytes": 16, "quarantined_bytes": 6},
            {"id": "b", "domain": "kernel-0", "retire_tick": 5, "reuse_tick": 10,
             "swept_capability_bytes": 8, "quarantined_bytes": 4},
            {"id": "c", "domain": "kernel-0", "retire_tick": 10, "reuse_tick": 20,
             "swept_capability_bytes": 0, "quarantined_bytes": 10},
        ],
        "sweep_quanta": [
            {"domain": "kernel-0", "start_tick": 2, "end_tick": 4},
            {"domain": "kernel-0", "start_tick": 8, "end_tick": 10},
            {"domain": "kernel-0", "start_tick": 12, "end_tick": 16},
            {"domain": "kernel-0", "start_tick": 22, "end_tick": 25},
        ],
    }


def _expected(raw: bytes) -> ExpectedIdentity:
    return ExpectedIdentity("a" * 40, "b" * 64, "c" * 64, sha256(raw).hexdigest())


def _report(capture: dict[str, Any]) -> dict[str, Json]:
    raw = json.dumps(capture).encode("utf-8")
    return analyze(raw, _expected(raw))


def _object(value: Json) -> dict[str, Json]:
    if not isinstance(value, dict):
        raise TypeError("expected a report object")
    return value


def _domain(report: dict[str, Json], index: int = 0) -> dict[str, Json]:
    rows = report["domains"]
    if not isinstance(rows, list):
        raise TypeError("expected domain report rows")
    return _object(rows[index])


def _refused(raw: bytes, expected: ExpectedIdentity | None = None) -> None:
    try:
        analyze(raw, _expected(raw) if expected is None else expected)
    except (TypeError, ValueError) as err:
        ensure(bool(str(err)), "a refused capture needs a diagnostic")
    else:
        raise AssertionError("malformed or mismatched capture was accepted")


def _hand_counted_boundaries() -> None:
    report = _report(_capture())
    totals, domain = _object(report["totals"]), _domain(report)
    ensure(report["within_declared_limits"] is True, "equality at both budgets must pass")
    ensure(totals["teardown_count"] == 3, "three kernel teardown records")
    ensure(totals["teardowns_per_second"] == {"numerator": 10, "denominator": 1},
           "three teardowns in 0.3 seconds")
    ensure(totals["swept_capability_bytes_total"] == 24
           and totals["swept_capability_bytes_mean"] == {"numerator": 8, "denominator": 1}
           and totals["swept_capability_bytes_max"] == 16, "attributed bytes are 16, 8, 0")
    ensure(domain["quarantine_peak_bytes"] == 10 and domain["quarantine_margin_bytes"] == 0,
           "overlap is 6+4; the ten-byte retirement at tick 10 follows release")
    ensure(domain["quarantine_peak_tick"] == 5 and totals["quarantine_peak_tick"] == 5,
           "the first ten-byte overlap locates the peak despite its later tie")
    ensure(domain["sweep_ticks_total"] == 11 and domain["sweep_ticks_peak_per_period"] == 4
           and domain["background_margin_ticks"] == 0
           and domain["sweep_peak_period_start_tick"] == 0,
           "period service is 4, 4, 3 ticks, with its earliest peak at period zero")
    ensure(report["scope"] == SCOPE and report["milestone_acceptance"] == "open",
           "within-budget observations must not close target acceptance")


def _zero_activity_and_fractional_rates() -> None:
    capture = _capture()
    capture["teardowns"] = []
    capture["sweep_quanta"] = []
    report = _report(capture)
    ensure(report["within_declared_limits"] is True, "declared zero activity is valid")
    totals = _object(report["totals"])
    ensure(totals["teardown_count"] == 0 and totals["quarantine_peak_bytes"] == 0
           and totals["swept_capability_bytes_mean"] is None
           and totals["quarantine_peak_tick"] is None
           and _domain(report)["sweep_peak_period_start_tick"] is None,
           "zero activity has neither a mean footprint nor a positive peak location")
    capture = _capture()
    capture["teardowns"] = capture["teardowns"][:1]
    ensure(_object(_report(capture)["totals"])["teardowns_per_second"]
           == {"numerator": 10, "denominator": 3}, "rates retain the exact third")


def _period_spanning_quanta() -> None:
    capture = _capture()
    capture["teardowns"] = []
    capture["domains"][0]["background_ticks_per_period"] = 2
    capture["sweep_quanta"] = [{"domain": "kernel-0", "start_tick": 8, "end_tick": 12}]
    report = _report(capture)
    ensure(report["within_declared_limits"] is True
           and _domain(report)["sweep_ticks_total"] == 4
           and _domain(report)["sweep_ticks_peak_per_period"] == 2
           and _domain(report)["sweep_peak_period_start_tick"] == 0,
           "the boundary splits four ticks into two and two")
    capture["domains"][0]["background_ticks_per_period"] = 10
    capture["sweep_quanta"] = [{"domain": "kernel-0", "start_tick": 8, "end_tick": 22}]
    domain = _domain(_report(capture))
    ensure(domain["sweep_ticks_total"] == 14 and domain["sweep_ticks_peak_per_period"] == 10
           and domain["sweep_peak_period_start_tick"] == 10,
           "two partial periods surround one full ten-tick period")
    capture["window"] = {"start_tick": 10**30, "end_tick": 2 * 10**30, "tick_hz": 1}
    capture["sweep_quanta"] = [{"domain": "kernel-0", "start_tick": 10**30,
                                 "end_tick": 2 * 10**30}]
    domain = _domain(_report(capture))
    ensure(domain["sweep_ticks_peak_per_period"] == 10
           and domain["sweep_peak_period_start_tick"] == 10**30,
           "large coordinates require no expansion of the elapsed window")


def _shifted_peak_boundaries() -> None:
    capture = _capture()
    capture["window"] = {"start_tick": 30, "end_tick": 60, "tick_hz": 100}
    capture["teardowns"] = [
        {"id": name, "domain": "kernel-0", "retire_tick": retire,
         "reuse_tick": reuse, "swept_capability_bytes": 0, "quarantined_bytes": 10}
        for name, retire, reuse in (("a", 32, 35), ("b", 35, 40), ("c", 40, 50))
    ]
    capture["teardowns"].reverse()
    capture["sweep_quanta"] = [
        {"domain": "kernel-0", "start_tick": start, "end_tick": start + 4}
        for start in (42, 32)
    ]
    report = _report(capture)
    domain = _domain(report)
    ensure(report["within_declared_limits"] is True
           and domain["quarantine_peak_bytes"] == 10
           and domain["quarantine_peak_tick"] == 32
           and domain["sweep_ticks_peak_per_period"] == 4
           and domain["sweep_peak_period_start_tick"] == 30,
           "absolute locations keep the earliest tie and release before simultaneous retirement")
    capture["domains"][0]["quarantine_capacity_bytes"] = 9
    capture["domains"][0]["background_ticks_per_period"] = 3
    report = _report(capture)
    ensure(report["within_declared_limits"] is False
           and "at tick 32" in str(report["findings"])
           and "period starting at tick 30" in str(report["findings"]),
           "violations point back to the same captured peak locations")
    for row in capture["teardowns"]:
        row["quarantined_bytes"] = 0
    report = _report(capture)
    ensure(_object(report["totals"])["quarantine_peak_tick"] is None
           and _domain(report)["quarantine_peak_tick"] is None,
           "teardowns with empty extents do not invent a quarantine peak location")


def _budget_excess() -> None:
    capture = _capture()
    capture["domains"][0]["quarantine_capacity_bytes"] = 9
    report = _report(capture)
    ensure(report["within_declared_limits"] is False
           and _domain(report)["quarantine_margin_bytes"] == -1,
           "a one-byte excess is a capacity finding")
    capture = _capture()
    capture["sweep_quanta"] = [{"domain": "kernel-0", "start_tick": 2, "end_tick": 7}]
    report = _report(capture)
    ensure(report["within_declared_limits"] is False
           and _domain(report)["sweep_ticks_total"] == 5
           and _domain(report)["background_margin_ticks"] == -1,
           "five ticks exceed one period's four despite twelve ticks in the whole window")


def _independent_domain_pools() -> None:
    capture = _capture()
    capture["domains"].append({"id": "kernel-1", "period_ticks": 15,
                               "background_ticks_per_period": 1, "quarantine_capacity_bytes": 2})
    capture["teardowns"].append({"id": "d", "domain": "kernel-1", "retire_tick": 21,
                                 "reuse_tick": 30, "swept_capability_bytes": 0,
                                 "quarantined_bytes": 2})
    report = _report(capture)
    ensure(report["within_declared_limits"] is True
           and _domain(report, 1)["quarantine_peak_bytes"] == 2
           and _object(report["totals"])["quarantine_peak_bytes"] == 10,
           "different-time pool peaks are not added into an invented simultaneous peak")


def _many_domain_accounting() -> None:
    # Independently analyze each bucket, then join only its report/findings.
    # Different periods, idle buckets and shuffled records must not change
    # attribution, declared ordering or the whole-capture simultaneous peak.
    for count, reverse in product((1, 3, 17, 64), (False, True)):
        capture = _capture()
        capture["window"]["end_tick"] = 12
        capture["domains"] = []
        capture["teardowns"] = []
        capture["sweep_quanta"] = []
        active = [index for index in range(count) if index % 3]
        for index in range(count):
            name = f"kernel-{index}"
            period = (3, 4, 6)[index % 3]
            capture["domains"].append({
                "id": name, "period_ticks": period,
                "background_ticks_per_period": 1 if index % 2 else period,
                "quarantine_capacity_bytes": index + 1,
            })
            if index not in active:
                continue
            capture["teardowns"].extend([
                {"id": f"{index}-{suffix}", "domain": name, "retire_tick": retire,
                 "reuse_tick": reuse, "swept_capability_bytes": index + suffix,
                 "quarantined_bytes": index + suffix}
                for suffix, retire, reuse in ((1, 1, 3), (2, 3, 6))
            ])
            capture["sweep_quanta"].append({"domain": name, "start_tick": 2, "end_tick": 7})
        if reverse:
            for key in ("domains", "teardowns", "sweep_quanta"):
                capture[key].reverse()
        report = _report(capture)
        findings: list[Json] = []
        for position, domain in enumerate(capture["domains"]):
            isolated = dict(capture)
            isolated["domains"] = [domain]
            for key in ("teardowns", "sweep_quanta"):
                isolated[key] = [row for row in capture[key] if row["domain"] == domain["id"]]
            independent = _report(isolated)
            ensure(json.dumps(_domain(report, position)) == json.dumps(_domain(independent)),
                   "combined domain reports retain independent measurements and field order")
            independent_findings = independent["findings"]
            if not isinstance(independent_findings, list):
                raise TypeError("independent findings are an array")
            findings.extend(independent_findings)
        ensure(report["findings"] == findings
               and report["within_declared_limits"] == (not findings),
               "combined findings retain the declared bucket order and independent decisions")
        totals = _object(report["totals"])
        ensure(totals["teardown_count"] == 2 * len(active)
               and totals["swept_capability_bytes_total"] == sum(2 * index + 3 for index in active)
               and totals["quarantine_peak_bytes"] == sum(index + 2 for index in active)
               and totals["quarantine_peak_tick"] == (3 if active else None),
               "hand-counted whole-capture totals include each independent record once")


def _six_tick_capture() -> dict[str, Any]:
    capture = _capture()
    capture["window"]["end_tick"] = 6
    capture["domains"] = [
        {"id": "kernel-0", "period_ticks": 2,
         "background_ticks_per_period": 1, "quarantine_capacity_bytes": 2},
        {"id": "kernel-1", "period_ticks": 3,
         "background_ticks_per_period": 1, "quarantine_capacity_bytes": 3},
    ]
    capture["teardowns"] = []
    capture["sweep_quanta"] = []
    return capture


def _generated_quarantine_accounting() -> None:
    # A finite tick oracle is independent of the analyzer's endpoint-delta scan.
    # Enumerate every pair of positive intervals, including unordered retirements,
    # simultaneous release/retire boundaries and overlapping independent pools.
    intervals = tuple(combinations(range(7), 2))
    for left, right in product(intervals, repeat=2):
        capture = _six_tick_capture()
        rows: list[dict[str, Any]] = [
            {"id": name, "domain": domain, "retire_tick": interval[0],
             "reuse_tick": interval[1], "swept_capability_bytes": 0,
             "quarantined_bytes": amount}
            for name, domain, interval, amount in (
                ("a", "kernel-0", left, 1), ("b", "kernel-0", right, 2),
                ("c", "kernel-1", (1, 5), 3))
        ]
        capture["teardowns"] = list(reversed(rows))
        report = _report(capture)
        usage = {
            domain: [sum(row["quarantined_bytes"] for row in rows
                         if (domain is None or row["domain"] == domain)
                         and row["retire_tick"] <= tick < row["reuse_tick"])
                     for tick in range(6)]
            for domain in (None, "kernel-0", "kernel-1")
        }
        peaks = {domain: max(amounts) for domain, amounts in usage.items()}
        ensure(_object(report["totals"])["quarantine_peak_bytes"] == peaks[None]
               and _object(report["totals"])["quarantine_peak_tick"]
               == usage[None].index(peaks[None]),
               f"{left}, {right}: simultaneous total agrees with the tick oracle")
        for index, domain in enumerate(capture["domains"]):
            observed = _domain(report, index)
            peak = peaks[domain["id"]]
            ensure(observed["quarantine_peak_bytes"] == peak
                   and observed["quarantine_peak_tick"] == usage[domain["id"]].index(peak)
                   and observed["quarantine_margin_bytes"]
                   == domain["quarantine_capacity_bytes"] - peak,
                   f"{left}, {right}: each pool keeps its own peak and margin")
        ensure(report["within_declared_limits"] == (peaks["kernel-0"] <= 2),
               f"{left}, {right}: only a domain's own capacity decides its limit")


def _generated_period_accounting() -> None:
    # Every six-tick pattern meets identical, alternating and complementary
    # activity in the other domain, without a redundant full Cartesian sweep.
    # One domain coalesces busy ticks into quanta; the other leaves them adjacent.
    # Direct tick counting checks both against their different period boundaries.
    for left, flip, start in product(range(1 << 6), (0, 0b010101, 0b111111), (0, 12)):
        right = left ^ flip
        capture = _six_tick_capture()
        capture["window"].update(start_tick=start, end_tick=start + 6)
        expected_peaks: list[int] = []
        expected_starts: list[int | None] = []
        expected_totals: list[int] = []
        for index, (mask, period) in enumerate(((left, 2), (right, 3))):
            busy = [bool(mask & (1 << tick)) for tick in range(6)]
            charges = [sum(busy[tick:tick + period]) for tick in range(0, 6, period)]
            peak = max(charges)
            expected_peaks.append(peak)
            expected_starts.append(start + charges.index(peak) * period if peak else None)
            expected_totals.append(sum(busy))
            for tick, active in enumerate(busy):
                if not active:
                    continue
                quanta = capture["sweep_quanta"]
                if index == 0 and tick and busy[tick - 1]:
                    quanta[-1]["end_tick"] = start + tick + 1
                else:
                    quanta.append({"domain": f"kernel-{index}",
                                   "start_tick": start + tick, "end_tick": start + tick + 1})
        capture["sweep_quanta"].reverse()
        report = _report(capture)
        for index, peak in enumerate(expected_peaks):
            domain = _domain(report, index)
            ensure(domain["sweep_ticks_total"] == expected_totals[index]
                   and domain["sweep_ticks_peak_per_period"] == peak
                   and domain["sweep_peak_period_start_tick"] == expected_starts[index]
                   and domain["background_margin_ticks"] == 1 - peak,
                   f"{left}, {right}, domain {index}: service agrees with the tick oracle")
        ensure(report["within_declared_limits"] == (max(expected_peaks) <= 1),
               f"{left}, {right}: every period's reservation decides the verdict")


def _malformed_records() -> None:
    changes: list[tuple[str, str, object]] = [
        ("capture", "complete", False), ("capture", "schema_version", True),
        ("capture", "accepted", True), ("capture", "domains", []),
        ("capture", "teardowns", None),
        ("capture", "sweep_quanta", []), ("window", "tick_hz", 0),
        ("window", "start_tick", 1), ("window", "end_tick", 0),
        ("domain", "id", ""), ("domain", "period_ticks", -1),
        ("domain", "background_ticks_per_period", 0),
        ("domain", "background_ticks_per_period", 11),
        ("domain", "quarantine_capacity_bytes", 0),
        ("teardown", "reuse_tick", None), ("teardown", "reuse_tick", 31),
        ("teardown", "reuse_tick", 2), ("teardown", "retire_tick", 30),
        ("teardown", "domain", "missing"), ("teardown", "quarantined_bytes", True),
        ("teardown", "swept_capability_bytes", 1.0),
        ("quantum", "domain", "missing"), ("quantum", "end_tick", 2),
        ("quantum", "end_tick", 31),
    ]
    for section, field, value in changes:
        capture = _capture()
        rows = {"capture": capture, "window": capture["window"],
                "domain": capture["domains"][0], "teardown": capture["teardowns"][0],
                "quantum": capture["sweep_quanta"][0]}
        rows[section][field] = value
        _refused(json.dumps(capture).encode("utf-8"))
    for group in ("domains", "teardowns", "sweep_quanta"):
        capture = _capture()
        capture[group].append(capture[group][0])
        _refused(json.dumps(capture).encode("utf-8"))
    capture = _capture()
    del capture["teardowns"][0]["reuse_tick"]
    _refused(json.dumps(capture).encode("utf-8"))
    raw = json.dumps(_capture()).encode("utf-8")
    _refused(raw.replace(b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1'))
    for raw in (b'{"number":NaN}', b'\xff', b'{', b'[' * 2000 + b'0' + b']' * 2000):
        _refused(raw)


def _independent_identity_and_raw_bytes() -> None:
    raw = json.dumps(_capture()).encode("utf-8")
    expected = _expected(raw)
    for field, value in (("roster_revision", "d" * 40), ("image_sha256", "d" * 64),
                         ("composition_sha256", "d" * 64), ("capture_sha256", "d" * 64)):
        _refused(raw, replace(expected, **{field: value}))
    _refused(raw + b"\n", expected)
    ensure(expected_identity(json.dumps(asdict(expected)).encode("utf-8")) == expected,
           "the independent descriptor preserves all four identities")


def _source_hashes() -> dict[str, str]:
    checkout = Path(__file__).resolve().parents[2]
    return {
        name: sha256((checkout / name).read_bytes()).hexdigest()
        for name in ("tools/vos/allocation_churn.py", "tools/vos/cli/allocation_churn.py",
                     "tools/vos/jsonutil.py", "tools/vos/roster_measurement.py",
                     "docs/implementation/contracts/roster-measurement.md")
    }


def _cli_verdicts() -> None:
    with TemporaryDirectory(prefix="vos-churn-") as directory:
        root = Path(directory).resolve()
        capture_path, expected_path = root / "capture.json", root / "expected.json"
        for budget, code in ((4, 0), (3, 1)):
            capture = _capture()
            capture["domains"][0]["background_ticks_per_period"] = budget
            raw = json.dumps(capture).encode("utf-8")
            capture_path.write_bytes(raw)
            expected_path.write_text(json.dumps(asdict(_expected(raw))), encoding="utf-8", newline="")
            output = StringIO()
            with redirect_stdout(output):
                actual = cli.main([str(capture_path), "--expected-identity", str(expected_path), "--json"])
            report = json.loads(output.getvalue())
            ensure(actual == code and report["milestone_acceptance"] == "open",
                   "CLI distinguishes observations within and beyond budgets")
            ensure(report["sources_sha256"] == _source_hashes()
                   and report["identity"]["capture_sha256"] == sha256(raw).hexdigest(),
                   "report binds capture and implementation inputs")
        capture_path.write_bytes(raw + b"\n")
        for flags in ([], ["--json"]):
            output = StringIO()
            with redirect_stdout(output):
                actual = cli.main([str(capture_path), "--expected-identity", str(expected_path), *flags])
            ensure(actual == 2 and "capture" in output.getvalue(),
                   "both renderings diagnose mismatched input without crashing")


def _cli_refusal_evidence() -> None:
    source_hashes = _source_hashes()
    with TemporaryDirectory(prefix="vos-churn-refusal-evidence-") as directory:
        root = Path(directory).resolve()
        capture_path, expected_path = root / "capture.json", root / "expected.json"
        for defect in ("none", "budget-excess", "invalid-interval", "duplicate-key",
                       "stale-identity", "changed-capture", "malformed-expected"):
            capture = _capture()
            if defect == "budget-excess":
                capture["domains"][0]["quarantine_capacity_bytes"] = 9
            elif defect == "invalid-interval":
                capture["teardowns"][0]["reuse_tick"] = 31
            # Bind original bytes, including whitespace, rather than a decoded
            # object reserialized for the diagnostic.
            raw = b"\n " + json.dumps(capture).encode("utf-8") + b" \n"
            if defect == "duplicate-key":
                raw = raw.replace(b'"complete": true', b'"complete": true, "complete": true')
            expected = _expected(raw)
            if defect == "stale-identity":
                expected = replace(expected, image_sha256="d" * 64)
            expected_raw = b"\n" + json.dumps(asdict(expected)).encode("utf-8") + b"\n"
            if defect == "changed-capture":
                raw += b"\n"
            elif defect == "malformed-expected":
                expected_raw = b"{"
            capture_path.write_bytes(raw)
            expected_path.write_bytes(expected_raw)
            evidence = {"capture_sha256": sha256(raw).hexdigest(),
                        "expected_identity_sha256": sha256(expected_raw).hexdigest(),
                        "sources_sha256": source_hashes}
            for flags in ([], ["--json"]):
                output = StringIO()
                with redirect_stdout(output):
                    code = cli.main([str(capture_path), "--expected-identity", str(expected_path), *flags])
                rendered = output.getvalue()
                accepted = defect in ("none", "budget-excess")
                ensure(code == (0 if defect == "none" else 1 if accepted else 2),
                       f"{defect}: retained evidence leaves the verdict unchanged")
                if flags:
                    report = json.loads(rendered)
                    ensure(all(report.get(field) == value for field, value in evidence.items()),
                           f"{defect}: available raw-byte and implementation hashes survive")
                    ensure(report["milestone_acceptance"] == "open", "evidence cannot qualify the target")
                    if accepted:
                        ensure(report["identity"] == asdict(expected), "identity follows validated input")
                    else:
                        ensure("identity" not in report and "totals" not in report
                               and "domains" not in report and "within_declared_limits" not in report,
                               "input refusal publishes no matched identity or partial measurements")
                else:
                    ensure(all(f"  {field}: {json.dumps(value, sort_keys=True)}\n" in rendered
                               for field, value in evidence.items()),
                           f"{defect}: text preserves the same exact fingerprints")
                    if not accepted:
                        ensure(rendered.startswith("FAIL allocation-churn:")
                               and "  identity:" not in rendered and "  measurements:" not in rendered,
                               "text input refusal publishes no matched identity or partial measurements")
        for missing in ("capture", "expected"):
            paths = [capture_path, expected_path]
            paths[0 if missing == "capture" else 1] = root / "missing.json"
            available: dict[str, object] = {"sources_sha256": source_hashes}
            if missing == "expected":
                available["capture_sha256"] = sha256(capture_path.read_bytes()).hexdigest()
            else:
                available["expected_identity_sha256"] = sha256(expected_path.read_bytes()).hexdigest()
            for flags in ([], ["--json"]):
                output = StringIO()
                with redirect_stdout(output):
                    code = cli.main([str(paths[0]), "--expected-identity", str(paths[1]), *flags])
                rendered = output.getvalue()
                ensure(code == 2, "an unreadable input remains a refusal")
                if flags:
                    report = json.loads(rendered)
                    actual = {field: report[field] for field in evidence if field in report}
                    ensure(actual == available and "identity" not in report,
                           "unreadable input retains only fingerprints already observed")
                else:
                    ensure(all(f"  {field}: {json.dumps(value, sort_keys=True)}\n" in rendered
                               for field, value in available.items()),
                           "text refusal retains the available fingerprints")
                    ensure("  identity:" not in rendered,
                           "unreadable input publishes no matched identity")


def _cli_large_integer_refusal() -> None:
    # Ten separately decodable powers of ten can sum to one decimal digit past
    # the interpreter's active bound; nine remain within it. This hand-counted
    # witness checks output refusal without changing the process-wide bound.
    limit = sys.get_int_max_str_digits()
    amount = 10 ** ((limit or 4300) - 1)
    with TemporaryDirectory(prefix="vos-churn-integer-") as directory:
        root = Path(directory).resolve()
        capture_path, expected_path = root / "capture.json", root / "expected.json"
        for count in (9, 10):
            capture = _capture()
            capture["teardowns"] = [
                {"id": str(index), "domain": "kernel-0", "retire_tick": 2, "reuse_tick": 3,
                 "swept_capability_bytes": amount, "quarantined_bytes": 0}
                for index in range(count)
            ]
            raw = json.dumps(capture).encode("utf-8")
            expected = _expected(raw)
            measured = analyze(raw, expected)
            ensure(measured["within_declared_limits"] is True
                   and _object(measured["totals"])["swept_capability_bytes_total"] == count * amount
                   and _object(measured["totals"])["swept_capability_bytes_mean"]
                   == {"numerator": amount, "denominator": 1},
                   "the analyzer retains the hand-counted exact total and mean")
            capture_path.write_bytes(raw)
            expected_path.write_text(json.dumps(asdict(expected)), encoding="utf-8", newline="")
            refused = bool(limit and count == 10)
            for flags in ([], ["--json"]):
                output = StringIO()
                with redirect_stdout(output):
                    actual = cli.main([str(capture_path), "--expected-identity",
                                       str(expected_path), *flags])
                rendered = output.getvalue()
                ensure(actual == (2 if refused else 0),
                       "report representability decides a refusal, not an altered measurement")
                if flags:
                    report = json.loads(rendered)
                    ensure(report["scope"] == SCOPE and report["milestone_acceptance"] == "open"
                           and report["identity"] == asdict(expected)
                           and report["sources_sha256"] == _source_hashes(),
                           "both report outcomes preserve the input and implementation identities")
                    if refused:
                        ensure("exact measurement report" in report["error"]
                               and "within_declared_limits" not in report
                               and "totals" not in report and "domains" not in report,
                               "an unrenderable report publishes no partial measurement verdict")
                    else:
                        ensure(report["within_declared_limits"] is True
                               and report["totals"]["swept_capability_bytes_total"] == count * amount,
                               "a representable report retains its exact integer measurements")
                elif refused:
                    ensure(rendered.startswith("FAIL allocation-churn:")
                           and "exact measurement report" in rendered
                           and "ok allocation-churn:" not in rendered
                           and "within declared limits" not in rendered
                           and "  measurements:" not in rendered
                           and "  identity:" in rendered and "  sources_sha256:" in rendered,
                           "text refusal emits no preceding success or partial measurements")
            ensure(sys.get_int_max_str_digits() == limit,
                   "reporting leaves the process-wide integer conversion limit unchanged")


def _cli_escaped_diagnostics() -> None:
    # JSON can carry escaped lone surrogates; valid identifiers retain their
    # semantics, while refusal diagnostics must survive strict UTF-8 output.
    with TemporaryDirectory(prefix="vos-churn-unicode-") as directory:
        root = Path(directory).resolve()
        capture_path, expected_path = root / "capture.json", root / "expected.json"
        for defect in ("none", "duplicate-key", "duplicate-domain", "unaligned-window",
                       "duplicate-teardown", "invalid-teardown", "overlap", "absent-service"):
            capture = _capture()
            capture["domains"][0]["id"] = "kernel-\ud800"
            for row in [*capture["teardowns"], *capture["sweep_quanta"]]:
                row["domain"] = "kernel-\ud800"
            capture["teardowns"][0]["id"] = "teardown-\ud800"
            if defect == "duplicate-domain":
                capture["domains"].append(capture["domains"][0])
            elif defect == "unaligned-window":
                capture["window"]["start_tick"] = 1
            elif defect == "duplicate-teardown":
                capture["teardowns"].append(capture["teardowns"][0])
            elif defect == "invalid-teardown":
                capture["teardowns"][0]["reuse_tick"] = 0
            elif defect == "overlap":
                capture["sweep_quanta"].append(capture["sweep_quanta"][0])
            elif defect == "absent-service":
                capture["sweep_quanta"] = []
            raw = json.dumps(capture).encode("utf-8")
            if defect == "duplicate-key":
                raw = b'{"\\ud800": 0, "\\ud800": 0, ' + raw[1:]
            capture_path.write_bytes(raw)
            expected_path.write_text(json.dumps(asdict(_expected(raw))), encoding="utf-8", newline="")
            for flags in ([], ["--json"]):
                buffer = BytesIO()
                with TextIOWrapper(buffer, encoding="utf-8", errors="strict") as output:
                    with redirect_stdout(output):
                        actual = cli.main([str(capture_path), "--expected-identity",
                                           str(expected_path), *flags])
                    output.flush()
                    rendered = buffer.getvalue().decode("utf-8")
                ensure(actual == (0 if defect == "none" else 2),
                       f"{defect}: UTF-8 diagnostics preserve the capture verdict")
                ensure("\\ud800" in rendered, f"{defect}: output escapes the lone surrogate")
                if flags:
                    report = json.loads(rendered)
                    ensure(report["milestone_acceptance"] == "open"
                           and (defect == "none" or isinstance(report["error"], str)),
                           f"{defect}: JSON retains a structured verdict")


def _cli_legacy_encoding() -> None:
    # Redirected Windows output may use a legacy code page rather than UTF-8.
    # A valid Unicode identifier must not turn findings or refusals into crashes.
    with TemporaryDirectory(prefix="vos-churn-codepage-") as directory:
        root = Path(directory).resolve()
        capture_path, expected_path = root / "capture.json", root / "expected.json"
        domain = "kernel-\u96ea"
        for defect, expected_code in (("none", 0), ("budget-excess", 1), ("duplicate-domain", 2)):
            capture = _capture()
            capture["domains"][0]["id"] = domain
            for row in [*capture["teardowns"], *capture["sweep_quanta"]]:
                row["domain"] = domain
            if defect == "budget-excess":
                capture["domains"][0]["background_ticks_per_period"] = 3
            elif defect == "duplicate-domain":
                capture["domains"].append(capture["domains"][0])
            raw = json.dumps(capture).encode("utf-8")
            capture_path.write_bytes(raw)
            expected_path.write_text(json.dumps(asdict(_expected(raw))), encoding="utf-8", newline="")
            for flags in ([], ["--json"]):
                buffer = BytesIO()
                with TextIOWrapper(buffer, encoding="cp1252", errors="strict") as output:
                    with redirect_stdout(output):
                        actual = cli.main([str(capture_path), "--expected-identity",
                                           str(expected_path), *flags])
                    output.flush()
                    rendered = buffer.getvalue().decode("cp1252")
                ensure(actual == expected_code and "\\u96ea" in rendered,
                       f"{defect}: legacy output escapes identifiers and preserves the verdict")
                if flags:
                    report = json.loads(rendered)
                    ensure(report["milestone_acceptance"] == "open",
                           "encoding cannot close target acceptance")
                    if defect == "duplicate-domain":
                        ensure(domain in report["error"], "JSON preserves the refused identifier")
                    else:
                        ensure(report["domains"][0]["id"] == domain
                               and report["totals"]["teardowns_per_second"]
                               == {"numerator": 10, "denominator": 1},
                               "JSON preserves Unicode identifiers and exact measurements")


def _projection_inputs() -> tuple[dict[str, Any], dict[str, Any]]:
    retirement = {
        "sequence": 2, "members": 4, "request_epoch": 1, "reported_epoch": 2,
        "added_bitmap_mask": 16, "request_trace_order": 120, "bitmap_before_trace_order": 121,
        "previous_bitmap_word": 2, "bitmap_trace_order": 122, "published_bitmap_word": 18,
        "bitmap_readback_trace_order": 126, "observed_bitmap_word": 18, "ack_trace_order": 190,
        "ack_clock_sample": 9, "status": "OK",
    }
    case = {
        "ok": True, "verdict": "pass", "code": 0, "image_sha256": "b" * 64, "trace_sha256": "d" * 64,
        "boot_observation": {"returncode": 0, "htif_exit": 0, "image_sha256": "b" * 64,
                             "emulator_verdict": "SUCCESS", "timed_out": False, "findings": [],
                             "wall_seconds": 1.25},
        "observations": {"ok": True, "retirement_finding": None, "retirement_acknowledgments": [retirement],
                         "copy_reset": {"retirement_sequence": 2, "span_base": 0x8000,
                                        "cleared_bytes": 64, "begin_trace_order": 130,
                                        "end_trace_order": 160, "finish_trace_order": 165}},
    }
    capture = _capture()
    ledger = {
        "schema_version": 1, "image_sha256": case["image_sha256"], "trace_sha256": case["trace_sha256"],
        "window": capture["window"], "domains": capture["domains"], "sweep_quanta": capture["sweep_quanta"],
        "allocation": {**capture["teardowns"][0], "sequence": 2, "members": 4, "request_epoch": 1,
                       "reported_epoch": 2, "added_bitmap_mask": 16, "span_base": 0x9000, "barrier_tick": 3},
    }
    return case, ledger


def _projection_bytes(case: dict[str, Any], ledger: dict[str, Any]) -> tuple[bytes, bytes, bytes]:
    case_raw, ledger_raw = json.dumps(case).encode(), json.dumps(ledger).encode()
    descriptor = {"schema_version": 1, "case_sha256": sha256(case_raw).hexdigest(),
                  "ledger_sha256": sha256(ledger_raw).hexdigest()}
    return json.dumps(descriptor).encode(), case_raw, ledger_raw


def _projection_positive() -> None:
    case, ledger = _projection_inputs()
    report = project_scalar(*_projection_bytes(case, ledger))
    ensure(report["scope"] == "bounded scalar allocation projection"
           and report["milestone_acceptance"] == "open"
           and "complete" not in report and "identity" not in report, "projection is not a complete capture")
    expected = _capture()["teardowns"][0]
    ensure(report["teardowns"] == [expected] and _object(report["private_copy_reset"])["cleared_bytes"] == 64,
           "quarantine and swept footprint come from independent ledger, never private reset")
    ensure(report["window"] == ledger["window"] and report["domains"] == ledger["domains"]
           and report["sweep_quanta"] == ledger["sweep_quanta"], "exact observation and reservation projection")
    ensure(report["allocation"] == ledger["allocation"] and report["trace_sha256"] == case["trace_sha256"]
           and report["case_sha256"] == sha256(_projection_bytes(case, ledger)[1]).hexdigest(),
           "retains the joined allocation and case identity")
    # Budget excess is evidence for the later analyzer, not malformed projection.
    ledger["domains"][0]["quarantine_capacity_bytes"] = 1
    ensure(project_scalar(*_projection_bytes(case, ledger))["teardowns"] == [expected],
           "projection does not erase a limit-exceeding observation")


def _projection_refusals() -> None:
    def refused(inputs: tuple[bytes, bytes, bytes], reason: str) -> None:
        try:
            project_scalar(*inputs)
        except (TypeError, ValueError) as error:
            ensure(reason in str(error), f"expected {reason!r}, received {error!r}")
        else:
            raise AssertionError(f"projection accepted {reason!r} defect")

    case, ledger = _projection_inputs()
    evidence, case_raw, ledger_raw = _projection_bytes(case, ledger)
    refused((evidence, case_raw + b" ", ledger_raw), "byte binding differs")
    refused((evidence, case_raw, ledger_raw + b" "), "byte binding differs")
    for path, value, reason in (
        (("boot_observation", "timed_out"), True, "completed boot observation"),
        (("boot_observation", "htif_exit"), 1, "completed boot observation"),
        (("boot_observation", "returncode"), False, "integer"),
        (("boot_observation", "findings"), ["cutoff"], "completed boot observation"),
        (("boot_observation", "image_sha256"), "f" * 64, "completed boot observation"),
        (("observations", "retirement_acknowledgments"), [], "exactly one"),
        (("observations", "retirement_acknowledgments", 0, "status"), "INCOMPLETE", "not successful"),
        (("observations", "retirement_acknowledgments", 0, "bitmap_trace_order"), None, "integer"),
        (("observations", "retirement_acknowledgments", 0, "published_bitmap_word"), 16, "bitmap and epoch"),
        (("observations", "retirement_acknowledgments", 0, "added_bitmap_mask"), 0, "bitmap and epoch"),
        (("observations", "copy_reset", "retirement_sequence"), 7, "does not bind"),
        (("observations", "copy_reset", "finish_trace_order"), 191, "does not bind"),
    ):
        case, ledger = _projection_inputs()
        target: Any = case
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        refused(_projection_bytes(case, ledger), reason)

    for path, value, reason in (
        (("image_sha256",), "f" * 64, "case identity differs"),
        (("trace_sha256",), "f" * 64, "case identity differs"),
        (("allocation", "sequence"), 4, "retirement identity"),
        (("allocation", "members"), 8, "retirement identity"),
        (("allocation", "request_epoch"), 2, "retirement identity"),
        (("allocation", "reported_epoch"), 3, "retirement identity"),
        (("allocation", "added_bitmap_mask"), 32, "retirement identity"),
        (("allocation", "span_base"), 0x8010, "overlaps"),
        (("allocation", "span_base"), (1 << 64) - 1, "wraps"),
        (("allocation", "quarantined_bytes"), 0, "integer"),
        (("allocation", "reuse_tick"), 31, "quarantine interval"),
        (("allocation", "barrier_tick"), 9, "outside"),
        (("allocation", "domain"), "unknown", "unknown domain"),
        (("window", "tick_hz"), 0, "integer"),
        (("sweep_quanta",), [], "post-barrier quantum"),
        (("allocation", "barrier_tick"), 8, "post-barrier quantum"),
        (("schema_version",), True, "integer"),
    ):
        case, ledger = _projection_inputs()
        target = ledger
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        refused(_projection_bytes(case, ledger), reason)
    case, ledger = _projection_inputs()
    del case["observations"]
    refused(_projection_bytes(case, ledger), "missing fields")
    case, ledger = _projection_inputs()
    del ledger["window"]["tick_hz"]
    refused(_projection_bytes(case, ledger), "missing or unknown fields")


def _projection_cli() -> None:
    with TemporaryDirectory(prefix="vos-churn-projection-") as directory:
        case, ledger = _projection_inputs()
        # Independent expected bytes are supplied before invoking the command.
        evidence_path, case_path, ledger_path = (Path(directory) / name
                                                 for name in ("expected.json", "case.json", "ledger.json"))
        for path, blob in zip((evidence_path, case_path, ledger_path), _projection_bytes(case, ledger), strict=True):
            path.write_bytes(blob)
        args = ["--project-scalar", str(evidence_path), "--case", str(case_path), "--ledger", str(ledger_path)]
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            ensure(cli.main(args) == 0, "matched independent inputs produce projection")
        ensure(json.loads(output.getvalue())["milestone_acceptance"] == "open" and not errors.getvalue(),
               "prints the bounded projection only")
        ledger_path.write_bytes(ledger_path.read_bytes() + b" ")
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            ensure(cli.main(args) == 2, "changed ledger refuses")
        ensure(not output.getvalue() and "byte binding" in errors.getvalue(),
               "failed CLI emits no projection")


def cases() -> list[Case]:
    return [Case("hand-counted-boundaries", _hand_counted_boundaries),
            Case("zero-and-exact-rates", _zero_activity_and_fractional_rates),
            Case("period-spanning-quanta", _period_spanning_quanta),
            Case("shifted-peak-boundaries", _shifted_peak_boundaries),
            Case("budget-excess", _budget_excess),
            Case("independent-domain-pools", _independent_domain_pools),
            Case("many-domain-accounting", _many_domain_accounting),
            Case("generated-quarantine-accounting", _generated_quarantine_accounting),
            Case("generated-period-accounting", _generated_period_accounting),
            Case("malformed-records", _malformed_records),
            Case("identity-and-raw-bytes", _independent_identity_and_raw_bytes),
            Case("cli-verdicts", _cli_verdicts),
            Case("cli-refusal-byte-and-source-evidence", _cli_refusal_evidence),
            Case("cli-large-integer-refusal", _cli_large_integer_refusal),
            Case("cli-escaped-diagnostics", _cli_escaped_diagnostics),
            Case("cli-legacy-encoding", _cli_legacy_encoding),
            Case("scalar-allocation-projection", _projection_positive),
            Case("scalar-allocation-projection-refusals", _projection_refusals),
            Case("scalar-allocation-projection-cli", _projection_cli)]

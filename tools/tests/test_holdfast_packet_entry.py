# SPDX-License-Identifier: Apache-2.0
"""Controls for the independent reader of HoldFast's packet entry replay."""

import gzip
import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from tests.harness import Case, ensure
from vos import (
    composition_packet,
    dialect,
    holdfast_packet_caller,
    holdfast_packet_entry,
    image,
    trace,
)

_REVISION = "a" * 40
_BASE = 0x80000000
_TOHOST = _BASE + 0x1000
_RESULT = _TOHOST + 8
_NOP = 0x13
_GUARD = _BASE + 4
_LENGTH_READ = _GUARD + 4
_BOUND_CHECK = _LENGTH_READ + 8
_REFUSAL = _BOUND_CHECK + 8
_BODY = _REFUSAL + 8
_RESUME = _BODY + 4
_SYMBOLS = {
    "__holdfast_packet_checked_entry": (".text", _GUARD),
    "__holdfast_packet_descriptor_bound_check": (".text", _BOUND_CHECK),
    "__holdfast_packet_raw_entry": (".text", _BODY),
    "__holdfast_packet_entry_refused": (".text", _REFUSAL),
    "__holdfast_packet_caller_resume": (".text", _RESUME),
    "tohost": (".data", _TOHOST),
}
_WORDS = {
    _BASE: _NOP,
    _GUARD: _NOP,
    _LENGTH_READ: dialect.encode("cgetlen", [5, 13], _LENGTH_READ),
    _LENGTH_READ + 4: dialect.encode("addiw", [7, 0, 40], _LENGTH_READ + 4),
    _BOUND_CHECK: dialect.encode("bne", [5, 7, _REFUSAL], _BOUND_CHECK),
    _REFUSAL - 4: dialect.encode("cjal", [0, _BODY], _REFUSAL - 4),
    _REFUSAL: dialect.encode("addiw", [10, 0, 1], _REFUSAL),
    _REFUSAL + 4: dialect.encode("cjalr", [0, 1, 0], _REFUSAL + 4),
    _BODY: _NOP,
    _RESUME: _NOP,
}


def _write(path: Path, data: bytes) -> str:
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _trace(length: int, *, guard_read: bool = False, omitted: int | None = None) -> list[str]:
    steps = [
        (_BASE, [f"X 11 1 {_RESULT:016X}"]),
        (_GUARD, [f"R {_RESULT:016X} 4 0 00000000"] if guard_read else []),
        (_LENGTH_READ, [f"X 5 0 {length:016X}"]),
        (_LENGTH_READ + 4, ["X 7 0 0000000000000028"]),
        (_BOUND_CHECK, []),
    ]
    if length == 32:
        steps.extend([(_REFUSAL, ["X 10 0 0000000000000001"]), (_REFUSAL + 4, [])])
    else:
        steps.extend([(_REFUSAL - 4, []), (_BODY, [f"W {_RESULT:016X} 8 0 0000000100000000"])])
    steps.append((_RESUME, [f"W {_TOHOST:016X} 8 0 0000000000000001"]))
    result: list[str] = []
    for order, (pc, effects) in enumerate(step for step in steps if step[0] != omitted):
        result.extend([f"I {order} {pc:016X} {_WORDS[pc]:08X}", *effects])
    return [*result, "SUCCESS"]


def _record(directory: Path) -> dict[str, Any]:
    elf = image.elf_bytes([
        image.FixedSection(".text", _BASE, b"".join(word.to_bytes(4, "little") for word in _WORDS.values()),
                           executable=True),
        image.FixedSection(".data", _TOHOST, bytes(16), writable=True),
    ], _SYMBOLS, _BASE)
    (directory / "compiler").mkdir()
    record: dict[str, Any] = {"scope": "compiled-development-protected-packet-entry", "producer_revision": _REVISION}
    for path, field in (("packet_component.c", "component_sha256"),
                        ("compiler/packet_component.i", "preprocessed_sha256"),
                        ("compiler/packet_component.s", "component_assembly_sha256")):
        record[field] = _write(directory / path, path.encode())
    cases = {}
    for name, length in (("short", 40), ("overlap", 40), ("truncated", 32)):
        truncated = name == "truncated"
        lines = _trace(length)
        cases[name] = {
            "symbols": {symbol: pc for symbol, (_, pc) in _SYMBOLS.items()},
            "guard_pc": _GUARD,
            "body_pc": None if truncated else _BODY,
            "refusal_pc": _REFUSAL if truncated else None,
            "resume_pc": _RESUME,
            "result_address": _RESULT,
            "outcome": "descriptor-refused" if truncated else "FramingShort",
            "packet_capability_length": length,
            "guard_memory_events": 0,
            "assembly_sha256": _write(directory / f"{name}.s", b"fixture"),
            "elf_sha256": _write(directory / f"{name}.elf", elf),
            "log_sha256": _write(directory / f"{name}.sail.log", "\n".join(lines).encode()),
            "normalized_trace_digest": trace.commit_digest(lines).short_digest(),
        }
    return {**record, "cases": cases}


def _fixture_replays() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-packet-entry-") as tmp:
        path = Path(tmp) / "report.json"
        record = _record(path.parent)
        result = holdfast_packet_entry.replay(path, _write(path, json.dumps(record).encode()), _REVISION)
        ensure(result["cases"] == {
            name: {"outcome": case["outcome"], "packet_capability_length": case["packet_capability_length"],
                   "retired": 8, "trace_digest": case["normalized_trace_digest"]}
            for name, case in record["cases"].items()
        }, "unexpected development replay verdict")
        result_cases = result["cases"]
        if not isinstance(result_cases, dict):
            raise AssertionError("expected case observations")
        for name, case in record["cases"].items():
            retained = holdfast_packet_entry.observe_retained_case(
                name, case, (path.parent / f"{name}.sail.log").read_bytes())
            ensure(retained == result_cases[name], "retained trace disagrees with native observations")


def _altered_trace_refuses(name: str, lines: list[str], expected: str) -> None:
    with tempfile.TemporaryDirectory(prefix="vos-packet-entry-altered-") as tmp:
        path = Path(tmp) / "report.json"
        record = _record(path.parent)
        case = record["cases"][name]
        case["log_sha256"] = _write(path.parent / f"{name}.sail.log", "\n".join(lines).encode())
        case["normalized_trace_digest"] = trace.commit_digest(lines).short_digest()
        digest = _write(path, json.dumps(record).encode())
        try:
            holdfast_packet_entry.replay(path, digest, _REVISION)
        except ValueError as exc:
            ensure(expected in str(exc), f"unexpected refusal: {exc}")
        else:
            raise AssertionError("recomputed digests allowed an altered guard trace")


def _guard_read_refuses() -> None:
    _altered_trace_refuses("truncated", _trace(32, guard_read=True), "guard or refusal path has a memory effect")


def _guard_path_omissions_refuse() -> None:
    for name, length, omitted in (("truncated", 32, _BOUND_CHECK), ("truncated", 32, _REFUSAL + 4),
                                  ("short", 40, _REFUSAL - 4)):
        _altered_trace_refuses(name, _trace(length, omitted=omitted), "incomplete or unexpected retired guard path")


def _retained_trace_refusals() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-packet-entry-retained-") as tmp:
        directory = Path(tmp)
        record = _record(directory)
        case = record["cases"]["short"]
        valid = (directory / "short.sail.log").read_bytes()

        def refuses(candidate: dict[str, Any], raw: bytes, expected: str) -> None:
            try:
                holdfast_packet_entry.observe_retained_case("short", candidate, raw)
            except ValueError as exc:
                ensure(expected in str(exc), f"unexpected retained refusal: {exc}")
            else:
                raise AssertionError(f"retained trace did not refuse {expected}")

        refuses(case, valid + b"\n", "SHA-256 mismatch")
        refuses({**case, "normalized_trace_digest": "0" * 16}, valid, "normalized trace digest")
        refuses({**case, "outcome": "different"}, valid, "expected entry result")
        missing_verdict = valid.removesuffix(b"SUCCESS")
        refuses({**case, "log_sha256": hashlib.sha256(missing_verdict).hexdigest()},
                missing_verdict, "matching HTIF and simulator success")
        incomplete = _trace(40, omitted=_REFUSAL - 4)
        raw = "\n".join(incomplete).encode()
        refuses({**case, "log_sha256": hashlib.sha256(raw).hexdigest(),
                 "normalized_trace_digest": trace.commit_digest(incomplete).short_digest()},
                raw, "incomplete or unexpected retired guard path")


def _caller_trace_controls() -> None:
    root = Path(__file__).resolve().parents[2]
    bundle = root / "docs/implementation/retained-evidence/holdfast-q25ba-7281618-20261205"
    layout = json.loads((root / composition_packet.CALL_LAYOUT_REL).read_bytes())
    cases = json.loads((bundle / "protected-entry-report.json").read_bytes())["cases"]
    for name, case in cases.items():
        lines = gzip.decompress((bundle / f"{name}.sail.log.gz").read_bytes()).decode().splitlines()
        coordinates = (case["guard_pc"], case["resume_pc"], case["result_address"])
        observation = holdfast_packet_caller.observe(lines, name, *coordinates, layout)
        ensure(observation["packet_span"] == ({"arena_offset": 68, "bytes": 8} if name == "overlap"
                                              else {"arena_offset": 128, "bytes": 3}), name)

    def refuses(lines: list[str], expected: str) -> None:
        case = cases["short"]
        try:
            holdfast_packet_caller.observe(lines, "short", case["guard_pc"], case["resume_pc"],
                                          case["result_address"], layout)
        except ValueError as exc:
            ensure(expected in str(exc), f"unexpected caller refusal: {exc}")
        else:
            raise AssertionError(f"caller trace accepted without {expected}")

    lines = gzip.decompress((bundle / "short.sail.log.gz").read_bytes()).decode().splitlines()
    case = cases["short"]
    observation = holdfast_packet_caller.observe(lines, "short", case["guard_pc"], case["resume_pc"],
                                                case["result_address"], layout)
    bases = observation["object_bases"]
    write_permission = bases["packet_descriptor"] + layout["descriptor_fields"]["write_permission"]["offset"]
    store = f"W {write_permission:016X} 4 0 00000001"
    refuses([line for line in lines if line != store], "lacks a fresh scalar value")
    refuses([store[:-1] + "0" if line == store else line for line in lines], "does not represent")
    seal = dialect.encode("csealentry", [14, 14], case["resume_pc"] - 8)
    refuses([line.replace(f" {seal:08X}", f" {_NOP:08X}") for line in lines], "seal and call")
    mask = dialect.encode("candperm", [13, 13, 5], 0)
    refuses([line.replace(f" {mask:08X}", f" {_NOP:08X}") for line in lines], "derivation differs")


def cases() -> list[Case]:
    return [Case("holdfast-packet-entry-replays-bound-elf-and-trace", _fixture_replays),
            Case("holdfast-packet-entry-refuses-guard-memory-effect", _guard_read_refuses),
            Case("holdfast-packet-entry-refuses-omitted-guard-instructions", _guard_path_omissions_refuse),
            Case("holdfast-packet-entry-retained-trace-refusals", _retained_trace_refusals),
            Case("holdfast-packet-caller-idl-and-initialization", _caller_trace_controls)]

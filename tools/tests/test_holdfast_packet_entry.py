# SPDX-License-Identifier: Apache-2.0
"""Controls for the independent reader of HoldFast's packet entry replay."""

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from tests.harness import Case, ensure
from vos import dialect, holdfast_packet_entry, image, trace

_REVISION = "a" * 40
_BASE = 0x80000000
_TOHOST = _BASE + 0x1000
_RESULT = _TOHOST + 8
_GUARD_LENGTH = dialect.encode("cgetlen", [5, 13], _BASE + 8)
_NOP = 0x13
_SYMBOLS = {
    "__holdfast_packet_checked_entry": (".text", _BASE + 4),
    "__holdfast_packet_raw_entry": (".text", _BASE + 12),
    "__holdfast_packet_entry_refused": (".text", _BASE + 16),
    "__holdfast_packet_caller_resume": (".text", _BASE + 20),
    "tohost": (".data", _TOHOST),
}


def _write(path: Path, data: bytes) -> str:
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _trace(length: int, *, guard_read: bool = False) -> list[str]:
    truncated = length == 32
    steps = [
        (_BASE, _NOP, [f"X 11 1 {_RESULT:016X}"]),
        (_BASE + 4, _NOP, [f"R {_RESULT:016X} 4 0 00000000"] if guard_read else []),
        (_BASE + 8, _GUARD_LENGTH, [f"X 5 0 {length:016X}"]),
        (_BASE + (16 if truncated else 12), _NOP,
         [] if truncated else [f"W {_RESULT:016X} 8 0 0000000100000000"]),
        (_BASE + 20, _NOP, [f"W {_TOHOST:016X} 8 0 0000000000000001"]),
    ]
    result: list[str] = []
    for order, (pc, word, effects) in enumerate(steps):
        result.extend([f"I {order} {pc:016X} {word:08X}", *effects])
    return [*result, "SUCCESS"]


def _record(directory: Path) -> dict[str, Any]:
    words = [_NOP, _NOP, _GUARD_LENGTH, _NOP, _NOP, _NOP]
    elf = image.elf_bytes([
        image.FixedSection(".text", _BASE, b"".join(word.to_bytes(4, "little") for word in words),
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
            "guard_pc": _BASE + 4,
            "body_pc": None if truncated else _BASE + 12,
            "refusal_pc": _BASE + 16 if truncated else None,
            "resume_pc": _BASE + 20,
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
                   "retired": 5, "trace_digest": case["normalized_trace_digest"]}
            for name, case in record["cases"].items()
        }, "unexpected development replay verdict")


def _guard_read_refuses() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-packet-entry-guard-") as tmp:
        path = Path(tmp) / "report.json"
        record = _record(path.parent)
        lines = _trace(32, guard_read=True)
        case = record["cases"]["truncated"]
        case["log_sha256"] = _write(path.parent / "truncated.sail.log", "\n".join(lines).encode())
        case["normalized_trace_digest"] = trace.commit_digest(lines).short_digest()
        digest = _write(path, json.dumps(record).encode())
        try:
            holdfast_packet_entry.replay(path, digest, _REVISION)
        except ValueError as exc:
            ensure("guard or refusal path has a memory effect" in str(exc), f"unexpected refusal: {exc}")
        else:
            raise AssertionError("recomputed digests allowed a memory effect during entry refusal")


def cases() -> list[Case]:
    return [Case("holdfast-packet-entry-replays-bound-elf-and-trace", _fixture_replays),
            Case("holdfast-packet-entry-refuses-guard-memory-effect", _guard_read_refuses)]

# SPDX-License-Identifier: Apache-2.0
"""Replay the finite HoldFast packet entry evidence against its development ELF files."""

import hashlib
import json
import re
import struct
from pathlib import Path
from typing import cast

from vos import boot, dialect, image, package_artifacts, trace
from vos.jsonutil import unique_object

_SCOPE = "compiled-development-protected-packet-entry"
_OUTCOMES = {"short": "FramingShort", "overlap": "FramingShort", "truncated": "descriptor-refused"}
_ENTRIES = {
    "__holdfast_packet_checked_entry": "guard",
    "__holdfast_packet_raw_entry": "body",
    "__holdfast_packet_entry_refused": "refusal",
    "__holdfast_packet_caller_resume": "resume",
}
_SHA256 = re.compile(r"[a-f0-9]{64}")
_REVISION = re.compile(r"[a-f0-9]{40}")
_CURSOR_MASK = (1 << 36) - 1
_FRAMING_SHORT = tuple(struct.pack("<II", 0, 1))


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise TypeError(f"{label}: expected a JSON object")
    return cast(dict[str, object], value)


def _address(value: object, label: str) -> int:
    if type(value) is not int or not 0 <= value <= _CURSOR_MASK or value % 4:
        raise ValueError(f"{label}: expected an aligned physical address")
    return value


def _read_bound(path: Path, expected: object) -> bytes:
    if not isinstance(expected, str) or _SHA256.fullmatch(expected) is None:
        raise ValueError(f"{path.name}: missing or malformed SHA-256")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"{path.name}: SHA-256 mismatch")
    return raw


def _observe_result(
    lines: list[str], entries: dict[int, str], result: int, outcome: str, packet_length: int,
) -> None:
    """Check the guard interval and read the caller-visible status from fresh stores."""
    state = "caller"
    result_cap: int | None = None
    status: dict[int, int] = {}
    packet_length_insn = dialect.encode("cgetlen", [5, 13], 0)
    length_instruction = False
    lengths: list[int] = []
    for record in trace.iter_commit(lines):
        parts = record.split()
        kind = parts[0]
        if kind == "I":
            label = entries.get(int(parts[1], 16))
            if label == "guard" and result_cap != result:
                raise ValueError("result address differs from the tagged ABI result argument")
            if label is not None:
                state = label
            length_instruction = state == "guard" and int(parts[2], 16) == packet_length_insn
        elif kind == "X" and parts[1] == "11":
            result_cap = int(parts[3], 16) & _CURSOR_MASK if parts[2] == "1" else None
        elif kind == "X" and parts[1] == "5" and length_instruction and parts[2] == "0":
            lengths.append(int(parts[3], 16))
        elif kind in ("R", "W") and state in ("guard", "refusal"):
            raise ValueError("guard or refusal path has a memory effect")
        elif kind == "W" and state == "body":
            address, width = int(parts[1], 16), int(parts[2])
            start, end = max(address, result), min(address + width, result + 8)
            if start < end:
                if parts[3] != "0":
                    raise ValueError("unexpected write to the result status")
                value = int(parts[4], 16)
                for byte in range(start, end):
                    status[byte - result] = (value >> (8 * (byte - address))) & 0xFF
    if lengths != [packet_length]:
        raise ValueError("guard did not read the expected packet capability length")
    if outcome == "FramingShort" and tuple(status.get(index) for index in range(8)) != _FRAMING_SHORT:
        raise ValueError("raw validator did not store a fresh FramingShort result")


def _replay_case(directory: Path, name: str, case: dict[str, object]) -> dict[str, object]:
    symbols = _object(case.get("symbols"), f"{name}.symbols")
    addresses = {role: _address(symbols.get(symbol), symbol) for symbol, role in _ENTRIES.items()}
    entries = {pc: role for role, pc in addresses.items()}
    if len(entries) != len(addresses):
        raise ValueError(f"{name}: entry labels must have distinct addresses")
    tohost = _address(symbols.get("tohost"), "tohost")
    result = _address(case.get("result_address"), f"{name}.result_address")
    _read_bound(directory / f"{name}.s", case.get("assembly_sha256"))
    elf_bytes = _read_bound(directory / f"{name}.elf", case.get("elf_sha256"))
    elf = image.read_fixed_loads(elf_bytes)
    sections, _, elf_symbols = package_artifacts._elf_symbols(elf_bytes)
    for symbol in (*_ENTRIES, "tohost"):
        matches = [value for label, _, section, value in elf_symbols
                   if label == symbol.encode() and 0 < section < len(sections)]
        if matches != [symbols[symbol]]:
            raise ValueError(f"{name}: {symbol} differs from its unique defined ELF symbol")
    if tohost % 8 or not any(load.flags & image.PF_W and load.address <= tohost
                             and tohost + 8 <= load.address + len(load.data) for load in elf.segments):
        raise ValueError(f"{name}: tohost is outside a writable ELF word")
    executable = image.ExecutableImage(tuple(
        (load.address, load.data) for load in elf.segments if load.flags & image.PF_X
    ))
    if any(executable.word(pc) is None for pc in entries):
        raise ValueError(f"{name}: entry label is outside executable ELF text")
    lines = _read_bound(directory / f"{name}.sail.log", case.get("log_sha256")).decode("utf-8").splitlines()
    projection = boot.project(lines, entries, tohost, image_word=executable.word, strict_trace=True)
    first = next(trace.iter_commit(lines), "").split()
    trace_finding = projection.trace_finding
    if trace_finding is not None or projection.instruction_findings or first[:2] != ["I", f"{elf.entry:016X}"]:
        detail = trace_finding if trace_finding is not None else projection.instruction_findings or "wrong first retired PC"
        raise ValueError(f"{name}: invalid image-bound trace: {detail}")
    if projection.htif_exit != 0 or boot.verdict_code(projection.verdict) != 0 or "TRAP" in projection.events:
        raise ValueError(f"{name}: trace must complete with matching HTIF and simulator success")
    if projection.trace_digest != case.get("normalized_trace_digest"):
        raise ValueError(f"{name}: normalized trace digest disagrees with the report")
    outcome = _OUTCOMES[name]
    selected = "refusal" if outcome == "descriptor-refused" else "body"
    path = [event.removeprefix("ENTER ") for event in projection.events if event.startswith("ENTER ")]
    if path != ["guard", selected, "resume"]:
        raise ValueError(f"{name}: unexpected entry path {path!r}")
    for role, address in addresses.items():
        if case.get(f"{role}_pc") != (address if role in path else None):
            raise ValueError(f"{name}: report disagrees with observed {role} PC")
    if case.get("outcome") != outcome or type(case.get("guard_memory_events")) is not int or case["guard_memory_events"] != 0:
        raise ValueError(f"{name}: report disagrees with the expected entry result")
    packet_length = 32 if name == "truncated" else 40
    if case.get("packet_capability_length") != packet_length:
        raise ValueError(f"{name}: report disagrees with the expected packet capability length")
    _observe_result(lines, entries, result, outcome, packet_length)
    return {"outcome": outcome, "packet_capability_length": packet_length, "retired": projection.retired,
            "trace_digest": projection.trace_digest}


def replay(report: Path, expected_sha256: str, producer_revision: str) -> dict[str, object]:
    """Verify a selected development report and replay all three exact image observations."""
    raw = _read_bound(report, expected_sha256)
    record = _object(json.loads(raw, object_pairs_hook=unique_object), "report")
    if record.get("scope") != _SCOPE:
        raise ValueError("expected a compiled development packet entry report")
    if _REVISION.fullmatch(producer_revision) is None or record.get("producer_revision") != producer_revision:
        raise ValueError("packet entry report disagrees with expected HoldFast revision")
    for name, field in (("packet_component.c", "component_sha256"),
                        ("compiler/packet_component.i", "preprocessed_sha256"),
                        ("compiler/packet_component.s", "component_assembly_sha256")):
        _read_bound(report.parent / name, record.get(field))
    cases = _object(record.get("cases"), "cases")
    if cases.keys() != _OUTCOMES.keys():
        raise ValueError("packet entry report requires short, overlap and truncated cases")
    return {
        "scope": _SCOPE,
        "producer_revision": producer_revision,
        "report_sha256": expected_sha256,
        "cases": {name: _replay_case(report.parent, name, _object(cases[name], name)) for name in _OUTCOMES},
    }

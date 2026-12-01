# SPDX-License-Identifier: Apache-2.0
"""Derive the one-stop Parser phase map before launching an inferior.

The [observation predicate](../../docs/implementation/contracts/contained-checker-observation.md#one-stopped-parser-observation)
owns the selected checker and installed sources.
"""

import hashlib
import re
import struct
import subprocess
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from vos.q39_parser_observation import DECLARATION, Phase, ReplayError, SiteMap, TextSegment
from vos.q39_parser_timed_capture import ArgumentLayout
from vos.q39_parser_timing import ArgumentSites
from vos.receipts import digest

# The entry can tail-call the recursive comparison and disappear from the stack.
_CLOSURE = ("camlConversion__ccnv_2642", "camlConversion__eqwhnf_2644")
_MOD_CHECKING = "/workspace_root/checker/mod_checking.ml"
_TYPEOPS = "/workspace_root/kernel/typeops.ml"
_INSTRUCTION_SIZE = 4
_ELF_HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
_PROGRAM_HEADER = struct.Struct("<IIQQQQQQ")
_SYMBOL = re.compile(r"([0-9a-f]+)\s+[lg]\s+F\s+\.text\s+([0-9a-f]+)\s+(\S+)")
_CALL = re.compile(r"\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+bl\s+([0-9a-f]+) <([^>]+)>")
_WORD = re.compile(r"\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+[^\n]+")
_APPLY = "camlTypeops__type_of_apply_1866"
_LOOP = "camlTypeops__apply_rec_1907"
_CONVERSION = "camlConversion__gen_conv_inner_4735"
_CONVERSION_SOURCE = "/workspace_root/kernel/conversion.ml"

# Exact instructions for the sealed checker, from application entry through the
# preserved caller and first index, argument comparison and successful advance.
_ARGUMENT_WORDS = {
    0x4A7FD0: 0xD10143FF,  # Reserve the application frame.
    0x4A7FD4: 0xF90027FE,  # Save the return register at sp + 72.
    0x4A80C8: 0xB24003E0,  # Encode initial index 0 in x0.
    0x4A80D0: 0xF94027FE,  # Restore the original return register.
    0x4A80D4: 0x910143FF,  # Restore the original stack pointer.
    0x4A80D8: 0x14000004,  # Tail branch to apply_rec.
    0x4A80E8: 0xD10143FF,  # Reserve the loop frame.
    0x4A80EC: 0xF90027FE,  # Save the same caller return at sp + 72.
    0x4A8130: 0xF9001BE0,  # Save the tagged index at sp + 48.
    0x4A82CC: 0x97FF70CB,  # Call the bound conversion entry.
    0x4A82D0: 0x385F8000,  # Read the conversion result after normal return.
    0x4A8394: 0xF9401BE5,  # Recover the tagged index on success.
    0x4A8398: 0x910008A0,  # Add two to the tagged index.
    0x4A83A0: 0x17FFFF54,  # Branch to the loop without reallocating its frame.
}
_ARGUMENT_DEBUG = (
    (0x4A7FD0, _APPLY, _TYPEOPS, 210),
    (0x4A80F0, _LOOP, _TYPEOPS, 215),
    (0x4A82CC, _LOOP, _CONVERSION_SOURCE, 1050),
    (0x4A82D0, _LOOP, _TYPEOPS, 227),
)


@dataclass(frozen=True)
class FileBinding:
    path: Path
    sha256: str

    def verify(self, data: bytes | None = None) -> None:
        if not self.path.is_absolute():
            raise ReplayError(f"static map requires an absolute input path: {self.path}")
        actual = digest(self.path) if data is None else hashlib.sha256(data).hexdigest()
        if actual != self.sha256:
            raise ReplayError(f"static map input changed: {self.path}")


@dataclass(frozen=True)
class StaticEvidence:
    sites: SiteMap
    disassembly: bytes
    symbols: bytes
    source_lines: bytes


@dataclass(frozen=True)
class ArgumentStaticEvidence:
    sites: ArgumentSites
    layout: ArgumentLayout
    disassembly: bytes
    source_lines: bytes


@dataclass(frozen=True)
class _Site:
    phase: Phase | None
    callee: str
    debug_path: str
    line: int
    fragment: bytes


_SITES = (
    _Site(None, "camlFlags__if_verbose_424", _MOD_CHECKING, 57, b"Feedback.msg_notice"),
    _Site("type_inference", "camlTypeops__infer_type_3318", _MOD_CHECKING, 73, b"Typeops.infer_type"),
    _Site("body_inference", "camlTypeops__infer_hconstr_3301", _TYPEOPS, 855, b"infer_hconstr env c"),
    _Site("final_comparison", "camlConversion__fun_4777", _MOD_CHECKING, 93, b"conv_leq env"),
)


def _segments(elf: bytes) -> tuple[TextSegment, ...]:
    if len(elf) < _ELF_HEADER.size:
        raise ReplayError("truncated checker ELF header")
    ident, kind, machine, version, _, offset, _, _, size, entry_size, count, *_ = (
        _ELF_HEADER.unpack_from(elf)
    )
    if (ident[:7] != b"\x7fELF\x02\x01\x01" or kind != 3 or machine != 183 or version != 1
            or size != _ELF_HEADER.size or entry_size != _PROGRAM_HEADER.size
            or offset < size or offset + count * entry_size > len(elf)):
        raise ReplayError("expected the retained AArch64 PIE program header layout")
    segments = []
    for entry in range(count):
        kind, flags, start, address, _, file_size, memory_size, _ = _PROGRAM_HEADER.unpack_from(
            elf, offset + entry * entry_size
        )
        if kind == 1 and flags & 1:
            if not 0 < file_size <= memory_size or start + file_size > len(elf):
                raise ReplayError("invalid executable checker load extent")
            segments.append(TextSegment(start, file_size, address))
    if not segments:
        raise ReplayError("checker has no executable load segment")
    for attr in ("file_offset", "virtual_address"):
        if any(getattr(left, attr) + left.file_size > getattr(right, attr)
               for left, right in pairwise(sorted(segments, key=lambda seg: getattr(seg, attr)))):
            raise ReplayError("overlapping executable checker load extents")
    return tuple(segments)


def _symbol_extents(raw: bytes, names: set[str]) -> dict[str, tuple[int, int]]:
    extents: dict[str, tuple[int, int]] = {}
    for line in raw.decode("utf-8").splitlines():
        if match := _SYMBOL.fullmatch(line):
            address, size, name = match.groups()
            if name in names:
                start, length = int(address, 16), int(size, 16)
                if name in extents or length == 0:
                    raise ReplayError(f"missing or ambiguous checker function extent: {name}")
                extents[name] = (start, start + length)
    if names != extents.keys():
        raise ReplayError("checker symbol table is missing a selected function")
    return extents


def _call_sites(elf: bytes, segments: tuple[TextSegment, ...], disassembly: bytes,
                symbols: bytes) -> tuple[int, tuple[tuple[str, int, int], ...], dict[str, int]]:
    callees = {site.callee for site in _SITES}
    extents = _symbol_extents(symbols, {DECLARATION, *_CLOSURE} | callees)
    for name, (start, end) in extents.items():
        if start % _INSTRUCTION_SIZE or not any(
            seg.virtual_address <= start < end <= seg.virtual_address + seg.file_size for seg in segments
        ):
            raise ReplayError(f"checker function extent lies outside executable bytes: {name}")
    caller_start, caller_end = extents[DECLARATION]
    sites: dict[str, int] = {}
    for line in disassembly.decode("utf-8").splitlines():
        if match := _CALL.fullmatch(line):
            address_text, word_text, target_text, callee = match.groups()
            if callee in callees:
                address = int(address_text, 16)
                if callee in sites or not caller_start <= address < address + _INSTRUCTION_SIZE < caller_end:
                    raise ReplayError(f"missing or ambiguous declaration call site: {callee}")
                segment = next(seg for seg in segments
                               if seg.virtual_address <= address < seg.virtual_address + seg.file_size)
                offset = segment.file_offset + address - segment.virtual_address
                word = int.from_bytes(elf[offset:offset + _INSTRUCTION_SIZE], "little")
                target, _ = extents[callee]
                displacement = word & 0x03ff_ffff
                if displacement >= 0x0200_0000:
                    displacement -= 0x0400_0000
                if (address % _INSTRUCTION_SIZE or word != int(word_text, 16)
                        or word >> 26 != 0b100101 or target != int(target_text, 16)
                        or address + _INSTRUCTION_SIZE * displacement != target):
                    raise ReplayError(f"declaration call does not match the bound checker ELF: {callee}")
                sites[callee] = address
    if sites.keys() != callees or any(
        earlier >= later for earlier, later in pairwise(sites[site.callee] for site in _SITES)
    ):
        raise ReplayError("expected four distinct ordered declaration call sites")
    return caller_end, tuple((name, *extents[name]) for name in _CLOSURE), sites


def _check_source_lines(raw: bytes, addresses: dict[str, int], sources: dict[str, bytes]) -> None:
    expected = []
    for site in _SITES:
        expected.extend((f"0x{addresses[site.callee]:016x}", DECLARATION,
                         f"{site.debug_path}:{site.line}"))
        lines = sources[site.debug_path].splitlines()
        if len(lines) < site.line or site.fragment not in lines[site.line - 1]:
            raise ReplayError(f"installed source does not resolve {site.callee}")
    # Body inference is inlined in the caller, but its decoded line belongs to the wrapper.
    mod_lines = sources[_MOD_CHECKING].splitlines()
    if raw.decode("utf-8").splitlines() != expected or b"Typeops.infer env" not in mod_lines[91]:
        raise ReplayError("debug line evidence does not match the four installed source sites")


def _inspect(tool: Path, *args: str) -> bytes:
    try:
        result = subprocess.run([str(tool), *args], check=True, capture_output=True, timeout=10,
                                env={"LC_ALL": "C", "DEBUGINFOD_URLS": ""})
    except (OSError, subprocess.SubprocessError) as error:
        raise ReplayError(f"static checker inspection failed: {tool}") from error
    if result.stderr:
        raise ReplayError(f"static checker inspection reported diagnostics: {tool}")
    return result.stdout


def replay_static_map(*, checker: FileBinding, mod_checking: FileBinding, typeops: FileBinding,
                      evidence: StaticEvidence) -> SiteMap:
    """Check the retained static evidence against current bound ELF and source bytes."""
    elf, mod_source, type_source = (binding.path.read_bytes()
                                    for binding in (checker, mod_checking, typeops))
    for binding, raw in zip((checker, mod_checking, typeops), (elf, mod_source, type_source), strict=True):
        binding.verify(raw)
    segments = _segments(elf)
    caller_end, closures, addresses = _call_sites(elf, segments, evidence.disassembly, evidence.symbols)
    _check_source_lines(evidence.source_lines, addresses, {_MOD_CHECKING: mod_source, _TYPEOPS: type_source})
    sites = _mapped_sites(segments, caller_end, closures, addresses)
    if sites != evidence.sites:
        raise ReplayError("retained static site map differs from the replayed map")
    return sites


def derive_static_map(*, checker: FileBinding, mod_checking: FileBinding, typeops: FileBinding,
                      objdump: FileBinding, addr2line: FileBinding) -> StaticEvidence:
    """Produce linked call returns and raw static evidence from explicitly bound files."""
    bindings = (checker, mod_checking, typeops, objdump, addr2line)
    elf, mod_source, type_source = (binding.path.read_bytes() for binding in bindings[:3])
    for binding, data in zip(bindings, (elf, mod_source, type_source, None, None), strict=True):
        binding.verify(data)

    segments = _segments(elf)
    disassembly = _inspect(objdump.path, "-d", f"--disassemble={DECLARATION}", str(checker.path))
    symbols = _inspect(objdump.path, "-t", str(checker.path))
    caller_end, closures, addresses = _call_sites(elf, segments, disassembly, symbols)
    source_lines = _inspect(addr2line.path, "-a", "-f", "-i", "-e", str(checker.path),
                            *(hex(addresses[site.callee]) for site in _SITES))
    _check_source_lines(source_lines, addresses, {_MOD_CHECKING: mod_source, _TYPEOPS: type_source})
    for binding in bindings:
        binding.verify()

    return StaticEvidence(_mapped_sites(segments, caller_end, closures, addresses), disassembly, symbols,
                          source_lines)


def replay_argument_sites(elf: bytes, typeops: bytes, phase: StaticEvidence,
                          disassembly: bytes, source_lines: bytes) -> ArgumentSites:
    """Verify the exact argument-loop words, symbols and debug lines before arming probes."""
    sites = ArgumentSites(0x4A7FD0, 0x4A82CC, 0x4A82D0, 0x3DA8B0)
    if ("body_inference", sites.body_inference_return) not in phase.sites.caller_returns:
        raise ReplayError("Q39 argument sites do not bind the saved body-inference phase")
    extents = _symbol_extents(phase.symbols, {_APPLY, _LOOP, _CONVERSION})
    if extents != {_APPLY: (0x4A7FD0, 0x4A80E4), _LOOP: (0x4A80E8, 0x4A843C),
                   _CONVERSION: (0x4845F8, 0x484710)}:
        raise ReplayError("Q39 argument sites do not bind the application and conversion symbols")
    words = [(int(item[1], 16), int(item[2], 16)) for line in disassembly.decode().splitlines()
             if (item := _WORD.fullmatch(line)) and int(item[1], 16) in _ARGUMENT_WORDS]
    if len(words) != len(_ARGUMENT_WORDS) or dict(words) != _ARGUMENT_WORDS:
        raise ReplayError("Q39 argument disassembly omitted or substituted a bound instruction")
    for address, expected in words:
        offsets = [segment.file_offset + address - segment.virtual_address for segment in phase.sites.segments
                   if segment.virtual_address <= address <= segment.virtual_address + segment.file_size - 4]
        if len(offsets) != 1 or elf[offsets[0]:offsets[0] + 4] != expected.to_bytes(4, "little"):
            raise ReplayError("Q39 argument instruction does not match executable ELF bytes")
    expected_lines = [entry for address, symbol, source, number in _ARGUMENT_DEBUG
                      for entry in (f"0x{address:016x}", symbol, f"{source}:{number}")]
    typeops_lines = typeops.splitlines()
    if (source_lines.decode().splitlines() != expected_lines or len(typeops_lines) < 227
            or b"let type_of_apply" not in typeops_lines[209]
            or b"let rec apply_rec" not in typeops_lines[214]
            or b"conv_leq env argt c1" not in typeops_lines[225]
            or b"apply_rec (i+1)" not in typeops_lines[226]):
        raise ReplayError("Q39 argument debug lines do not bind the indexed source loop")
    return sites


def derive_argument_sites(*, checker: FileBinding, typeops: FileBinding, phase: StaticEvidence,
                          objdump: FileBinding, addr2line: FileBinding) -> ArgumentStaticEvidence:
    """Read and verify the timed argument sites without running the checker."""
    elf, source = checker.path.read_bytes(), typeops.path.read_bytes()
    checker.verify(elf)
    typeops.verify(source)
    objdump.verify()
    addr2line.verify()
    disassembly = _inspect(objdump.path, "-d", "--start-address=0x4a7fd0", "--stop-address=0x4a843c",
                           str(checker.path))
    lines = _inspect(addr2line.path, "-a", "-f", "-i", "-e", str(checker.path),
                     *(hex(address) for address, _, _, _ in _ARGUMENT_DEBUG))
    sites = replay_argument_sites(elf, source, phase, disassembly, lines)
    for binding in (checker, typeops, objdump, addr2line):
        binding.verify()
    layout = ArgumentLayout(DECLARATION, _APPLY, _LOOP, 80, 72, 48)
    return ArgumentStaticEvidence(sites, layout, disassembly, lines)


def _mapped_sites(segments: tuple[TextSegment, ...], caller_end: int,
                  closures: tuple[tuple[str, int, int], ...], addresses: dict[str, int]) -> SiteMap:
    returns = {site.phase: addresses[site.callee] + _INSTRUCTION_SIZE for site in _SITES}
    return SiteMap(returns[None], caller_end, segments,
                   tuple((phase, pc) for phase, pc in returns.items() if phase is not None), closures)

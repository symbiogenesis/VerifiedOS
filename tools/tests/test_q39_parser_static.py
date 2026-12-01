# SPDX-License-Identifier: Apache-2.0
"""Focused static mapping controls for the one-stop Q39 Parser observation."""

import hashlib
import struct
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.harness import Case, ensure
from vos import q39_parser_static as static
from vos.q39_parser_observation import DECLARATION, ReplayError, SiteMap, TextSegment

_CLOSURE = "camlConversion__ccnv_2642"
_RECURSIVE = "camlConversion__eqwhnf_2644"
_CALLS = (
    (0x1220, 0x1420, "camlFlags__if_verbose_424", "checker/mod_checking.ml:57"),
    (0x1230, 0x1440, "camlTypeops__infer_type_3318", "checker/mod_checking.ml:73"),
    (0x1240, 0x1100, "camlTypeops__infer_hconstr_3301", "kernel/typeops.ml:855"),
    (0x1250, 0x1460, "camlConversion__fun_4777", "checker/mod_checking.ml:93"),
)


def _installed_source(count: int, lines: dict[int, bytes]) -> bytes:
    return b"\n".join(lines.get(number, b"") for number in range(1, count + 1)) + b"\n"


def _fixture(work: Path) -> tuple[dict[str, static.FileBinding], dict[str, bytes]]:
    image = bytearray(0x900)
    struct.pack_into("<16sHHIQQQIHHHHHH", image, 0, b"\x7fELF\x02\x01\x01", 3, 183, 1,
                     0, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", image, 64, 1, 5, 0x100, 0x1000, 0, 0x800, 0x800, 0x1000)
    symbols = [f"{0x1200:016x} g     F .text\t0000000000000080 {DECLARATION}",
               f"{0x1500:016x} g     F .text\t0000000000000020 {_CLOSURE}",
               f"{0x1520:016x} g     F .text\t0000000000000040 {_RECURSIVE}"]
    disassembly = []
    source_lines = []
    for address, target, name, location in _CALLS:
        word = 0x9400_0000 | ((target - address) // 4 & 0x03ff_ffff)
        struct.pack_into("<I", image, address - 0x1000 + 0x100, word)
        symbols.append(f"{target:016x} g     F .text\t0000000000000020 {name}")
        disassembly.append(f"  {address:x}:\t{word:08x} \tbl\t{target:x} <{name}>")
        source_lines.extend((f"0x{address:016x}", DECLARATION, f"/workspace_root/{location}"))
    inputs = {
        "checker": bytes(image),
        "mod_checking": _installed_source(93, {
            57: b"Feedback.msg_notice", 73: b"Typeops.infer_type",
            92: b"Typeops.infer env", 93: b"conv_leq env",
        }),
        "typeops": _installed_source(855, {855: b"infer_hconstr env c"}),
        "objdump": b"test objdump",
        "addr2line": b"test addr2line",
    }
    bindings = {}
    for name, content in inputs.items():
        path = work / name
        path.write_bytes(content)
        bindings[name] = static.FileBinding(path, hashlib.sha256(content).hexdigest())
    raw = {"-d": disassembly, "-t": symbols, "-a": source_lines}
    return bindings, {key: ("\n".join(rows) + "\n").encode() for key, rows in raw.items()}


def _derive(bindings: dict[str, static.FileBinding],
            raw: dict[str, bytes]) -> static.StaticEvidence:
    with patch.object(static, "_inspect", side_effect=lambda _path, mode, *_args: raw[mode]):
        return static.derive_static_map(**bindings)


def _refused(action: Callable[[], object], diagnostic: str) -> None:
    try:
        action()
    except ReplayError as error:
        ensure(diagnostic in str(error), f"expected {diagnostic!r}, got {error}")
    else:
        raise AssertionError(f"static mapping accepted {diagnostic!r}")


def _maps_exact_sites() -> None:
    with TemporaryDirectory() as path:
        bindings, raw = _fixture(Path(path))
        result = _derive(bindings, raw)
    ensure(result.sites == SiteMap(
        0x1224, 0x1280, (TextSegment(0x100, 0x800, 0x1000),),
        (("type_inference", 0x1234), ("body_inference", 0x1244), ("final_comparison", 0x1254)),
        ((_CLOSURE, 0x1500, 0x1520), (_RECURSIVE, 0x1520, 0x1560)),
    ), str(result.sites))
    ensure((result.disassembly, result.symbols, result.source_lines) == (raw["-d"], raw["-t"], raw["-a"]),
           "raw static inspection evidence was not retained")


def _refuses_wrong_static_evidence() -> None:
    with TemporaryDirectory() as path:
        bindings, raw = _fixture(Path(path))
        last_call = raw["-d"].splitlines(keepends=True)[-1]
        _refused(lambda: _derive(bindings, raw | {"-d": raw["-d"] + last_call}), "ambiguous")
        bad_target = raw["-d"].replace(b"\t1460 ", b"\t1464 ")
        _refused(lambda: _derive(bindings, raw | {"-d": bad_target}), "bound checker ELF")
        wrong_line = raw["-a"].replace(b"typeops.ml:855", b"typeops.ml:856")
        _refused(lambda: _derive(bindings, raw | {"-a": wrong_line}), "debug line evidence")
        closure_row = raw["-t"].splitlines(keepends=True)[1]
        _refused(lambda: _derive(bindings, raw | {"-t": raw["-t"] + closure_row}), "ambiguous")
        missing_recursive = raw["-t"].replace(_RECURSIVE.encode(), b"other")
        _refused(lambda: _derive(bindings, raw | {"-t": missing_recursive}), "missing a selected function")


def _refuses_drift_and_malformed_elf() -> None:
    with TemporaryDirectory() as path:
        bindings, raw = _fixture(Path(path))
        checker = bindings["checker"]
        changed = checker.path.read_bytes()[:64]
        checker.path.write_bytes(changed)
        with patch.object(static, "_inspect") as inspect:
            _refused(lambda: static.derive_static_map(**bindings), "input changed")
            ensure(not inspect.called, "an inspection ran for a mismatched ELF")
        broken = replace(checker, sha256=hashlib.sha256(changed).hexdigest())
        _refused(lambda: _derive(bindings | {"checker": broken}, raw), "program header layout")
        bindings, raw = _fixture(Path(path))

        def change_source(_path: Path, mode: str, *_args: str) -> bytes:
            if mode == "-a":
                bindings["typeops"].path.write_bytes(b"changed during inspection")
            return raw[mode]

        with patch.object(static, "_inspect", side_effect=change_source):
            _refused(lambda: static.derive_static_map(**bindings), "input changed")


def _replay_checks_retained_evidence() -> None:
    with TemporaryDirectory() as path:
        bindings, raw = _fixture(Path(path))
        evidence = _derive(bindings, raw)
        kwargs = {name: bindings[name] for name in ("checker", "mod_checking", "typeops")}
        ensure(static.replay_static_map(**kwargs, evidence=evidence) == evidence.sites,
               "the retained evidence did not reproduce its phase map")
        shifted = replace(evidence, sites=replace(evidence.sites, notice_return=0x1228))
        _refused(lambda: static.replay_static_map(**kwargs, evidence=shifted), "differs from the replayed map")
        wrong = replace(evidence, source_lines=evidence.source_lines.replace(b"typeops.ml:855", b"typeops.ml:854"))
        _refused(lambda: static.replay_static_map(**kwargs, evidence=wrong), "debug line evidence")


def _timed_argument_sites() -> None:
    start, end = 0x4A7FD0, 0x4A843C
    elf = bytearray(end - start)
    for address, word in static._ARGUMENT_WORDS.items():
        struct.pack_into("<I", elf, address - start, word)
    disassembly = "".join(f" {address:x}:\t{word:08x}\tdecoded\n"
                          for address, word in static._ARGUMENT_WORDS.items()).encode()
    debug = "".join(f"0x{address:016x}\n{name}\n{source}:{line}\n"
                    for address, name, source, line in static._ARGUMENT_DEBUG).encode()
    symbols = (b"00000000004a7fd0 g F .text 0000000000000114 camlTypeops__type_of_apply_1866\n"
               b"00000000004a80e8 g F .text 0000000000000354 camlTypeops__apply_rec_1907\n"
               b"00000000004845f8 g F .text 0000000000000118 camlConversion__gen_conv_inner_4735\n")
    phase = static.StaticEvidence(SiteMap(0x3DA690, 0x3DA900, (TextSegment(0, len(elf), start),),
                                          (("body_inference", 0x3DA8B0),), ()), b"", symbols, b"")
    typeops = _installed_source(227, {210: b"let type_of_apply", 215: b"let rec apply_rec",
                                      226: b"conv_leq env argt c1", 227: b"apply_rec (i+1)"})
    site = static.replay_argument_sites(bytes(elf), typeops, phase, disassembly, debug)
    ensure((site.application_entry, site.comparison_call, site.comparison_return) == (start, 0x4A82CC, 0x4A82D0),
           str(site))
    _refused(lambda: static.replay_argument_sites(bytes(elf), typeops, phase,
                                                   disassembly.replace(b"f9001be0", b"f9001fe0"), debug),
             "substituted")
    _refused(lambda: static.replay_argument_sites(bytes(elf), typeops, phase,
                                                   disassembly, debug.replace(b"227", b"228")), "debug lines")
    elf[0x4A82D0 - start] ^= 1
    _refused(lambda: static.replay_argument_sites(bytes(elf), typeops, phase, disassembly, debug), "ELF bytes")


def cases() -> list[Case]:
    return [
        Case("replay the static site map from retained call and line evidence", _replay_checks_retained_evidence),
        Case("derive linked return addresses and offsets from the bound static inputs", _maps_exact_sites),
        Case("refuse ambiguous symbols and substituted call or source evidence", _refuses_wrong_static_evidence),
        Case("refuse malformed ELF layout and bound input drift", _refuses_drift_and_malformed_elf),
        Case("bind timed loop sites and refuse substituted slot, return and source evidence", _timed_argument_sites),
    ]

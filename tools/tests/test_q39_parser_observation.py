# SPDX-License-Identifier: Apache-2.0
"""Focused replay controls for the one-stop Q39 Parser observation."""

from dataclasses import replace

from tests.harness import Case, ensure
from vos import q39_parser_observation as parser

_DECLARATION = ("  checking cst:" + parser.TARGET + "\n").encode()
_PREVIOUS = b"  checking cst:compcert.cparser.Parser.Previous\n"
_LATER_MODULE = b"  checking module: compcert.cparser.Parser.Next\n"
_CLOSURE = "camlConversion__ccnv_2642"
_RECURSIVE = "camlConversion__eqwhnf_2644"
_EXE = "/retained/bin/coqchk"
_PID = 41
_INTERRUPT = 3_100_000_000
_SITES = parser.SiteMap(
    notice_return=0x1268,
    declaration_end=0x1390,
    segments=(parser.TextSegment(0x1000, 0x1000, 0x1200),),
    caller_returns=(("type_inference", 0x1274), ("body_inference", 0x1304),
                    ("final_comparison", 0x1320)),
    closure_symbols=((_CLOSURE, 0x16A0, 0x16C0), (_RECURSIVE, 0x16C0, 0x1700)),
)


def _frame(level: int | None, address: int, func: str) -> str:
    prefix = f'level="{level}",' if level is not None else ""
    return f'frame={{{prefix}addr="{address:#x}",func="{func}",arch="aarch64"}}'


def _capture(base: int = 0x8A000000, caller: int = 0x1320) -> parser.Capture:
    frame_line = _frame(0, base + 0x4AC, _CLOSURE)
    frame_next = _frame(1, base + caller - 0x1200, parser.DECLARATION)
    stopped = (
        '*stopped,reason="signal-received",signal-name="SIGINT",'
        f'{_frame(None, base + 0x4AC, _CLOSURE)},'
        'thread-id="1",stopped-threads="all"'
    )
    mi = (
        '=thread-group-added,id="i1"\n'
        f'=thread-group-started,id="i1",pid="{_PID}"\n'
        '=thread-created,id="1",group-id="i1"\n'
        '1^running\n'
        '2^done\n'
        f'{stopped}\n'
        f'3^done,stack=[{frame_line},{frame_next}]\n'
        '=thread-exited,id="1",group-id="i1"\n'
        '*stopped,reason="exited-signalled",signal-name="SIGTERM"\n'
        '4^exit\n'
    ).encode()
    maps = f"{base:x}-{base + 0x1000:x} r-xp 00001000 08:01 1234 {_EXE}\n".encode()
    process = parser.Process(_PID, 123, _EXE, (8, 1), 1234)
    timing = parser.Timing(2_000_000_000, 3_000_000_000, _INTERRUPT, _INTERRUPT + 123)
    commands = (
        parser.Command(2_010_000_000, 1, "-exec-run"),
        parser.Command(_INTERRUPT, 2, "-exec-interrupt --all"),
        parser.Command(_INTERRUPT + 100, 3, "-stack-list-frames --thread 1 0 24"),
        parser.Command(_INTERRUPT + 500, 4, "-gdb-exit"),
    )
    ledger = (("checker", "c" * 64), ("sealed Parser", "a" * 64))
    return parser.Capture(_PREVIOUS + _DECLARATION, mi, maps, process, process,
                          timing, commands, ledger, ledger, ledger)


def _accepts_two_translated_phases() -> None:
    for base in (0x8A000000, 0x7FB000000000):
        final = parser.replay(_capture(base), _SITES)
        body = parser.replay(_capture(base, 0x1304), _SITES)
        type_inference = parser.replay(_capture(base, 0x1274), _SITES)
        ensure(final.supports_hypothesis and final.phase == "final_comparison", str(final))
        ensure(final.caller_pc == base + 0x120 and final.caller_return == 0x1320, str(final))
        ensure(not body.supports_hypothesis and body.phase == "body_inference", str(body))
        ensure(not type_inference.supports_hypothesis and type_inference.phase == "type_inference",
               str(type_inference))
    capture = _capture()
    commands = tuple(replace(command, text="-stack-list-frames --thread 1")
                     if command.text.startswith("-stack-list-frames") else command for command in capture.commands)
    ensure(parser.replay(replace(capture, commands=commands), _SITES).supports_hypothesis,
           "a thread-scoped full stack did not replay")


def _refused(capture: parser.Capture, reason: str, sites: parser.SiteMap = _SITES) -> None:
    try:
        parser.replay(capture, sites)
    except parser.ReplayError as error:
        ensure(reason in str(error), f"expected {reason!r}, got {error}")
    else:
        raise AssertionError(f"unexpected completed observation for {reason!r}")


def _console_controls() -> None:
    capture = _capture()
    for console in (_PREVIOUS, _DECLARATION + _PREVIOUS, _DECLARATION + _LATER_MODULE,
                    _DECLARATION * 2):
        _refused(replace(capture, console=console), "last notice")
    _refused(replace(capture, console=_DECLARATION + b"  checking cst:partial"), "partial")
    _refused(replace(capture, console=_DECLARATION + b'*stopped,reason="signal-received"\n'),
             "lookalike")


def _stop_controls() -> None:
    capture = _capture()
    stop = next(line for line in capture.mi.splitlines(keepends=True)
                if line.startswith(b'*stopped,reason="signal-received"'))
    _refused(replace(capture, mi=capture.mi.replace(stop, b"")), "one nonterminal stop")
    _refused(replace(capture, mi=capture.mi.replace(stop, stop * 2)), "one nonterminal stop")
    _refused(replace(capture, mi=capture.mi.replace(b'pid="41"', b'pid="42"')), "PID or thread")
    _refused(replace(capture, mi=capture.mi.replace(b'thread-id="1"', b'thread-id="2"')),
             "PID or thread")
    _refused(replace(capture, mi=capture.mi.replace(b'SIGTERM', b'SIGKILL')), "SIGTERM exit")
    _refused(replace(capture, commands=(*capture.commands, capture.commands[1])), "one launch")
    _refused(replace(capture, timing=replace(capture.timing, notice=_INTERRUPT - 1)), "timing")


def _site_controls() -> None:
    capture = _capture()
    _refused(replace(capture, mappings=capture.mappings.replace(b"08:01", b"08:02")),
             "checker mapping")
    _refused(replace(capture, stopped=replace(capture.stopped, inode=5)), "start identity")
    _refused(replace(capture, mappings=capture.mappings * 2), "checker mapping")
    _refused(replace(capture, mi=capture.mi.replace(parser.DECLARATION.encode(), b"unknown")),
             "one live declaration caller")
    _refused(replace(capture, mi=capture.mi.replace(b"0x8a0004ac", b"0x8a0001ac")),
             "outside its bound symbol")
    _refused(_capture(caller=0x1340), "known phase")
    ambiguous = replace(_SITES, caller_returns=(*_SITES.caller_returns, ("body_inference", 0x1320)))
    _refused(capture, "known phase", ambiguous)


def _recursive_comparison_without_entry_frame() -> None:
    capture = _capture(caller=0x1304)
    recursive = capture.mi.replace(_CLOSURE.encode(), _RECURSIVE.encode())
    _refused(replace(capture, mi=recursive), "outside its bound symbol")
    recursive = recursive.replace(b"0x8a0004ac", b"0x8a0004d0")
    result = parser.replay(replace(capture, mi=recursive), _SITES)
    ensure(result.phase == "body_inference" and not result.supports_hypothesis, str(result))


def _digest_controls() -> None:
    capture = _capture()
    _refused(replace(capture, before=capture.before[:-1]), "input bytes changed")
    _refused(replace(capture, after=(capture.after[0], ("sealed Parser", "b" * 64))),
             "input bytes changed")
    _refused(replace(capture, expected=(), before=(), after=()), "incomplete identities")


def cases() -> list[Case]:
    return [
        Case("resolve phases at translated mappings", _accepts_two_translated_phases),
        Case("refuse incomplete and mismatched declaration streams", _console_controls),
        Case("require the owned stop, commands and cleanup", _stop_controls),
        Case("refuse wrong or ambiguous mapped caller sites", _site_controls),
        Case("recognize a bound recursive comparison without its entry frame", _recursive_comparison_without_entry_frame),
        Case("require independently expected and stable digest bindings", _digest_controls),
    ]

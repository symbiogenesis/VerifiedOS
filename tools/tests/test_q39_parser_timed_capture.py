# SPDX-License-Identifier: Apache-2.0
"""Controls for reading timed argument frames from scoped debugger replies."""

from dataclasses import replace

from tests.harness import Case, ensure
from vos.q39_parser_observation import (
    DECLARATION,
    TARGET_NOTICE,
    Command,
    Process,
    ReplayError,
    SiteMap,
    TextSegment,
)
from vos.q39_parser_timed_capture import (
    ArgumentLayout,
    RawArgumentStop,
    Reply,
    StoppedInferior,
    collect_stop,
    replay_stops,
)
from vos.q39_parser_timing import ArgumentInterval, ArgumentSites, ArgumentTiming, Site

_PROCESS = Process(421, 1721, "/sealed/checker", (8, 64), 1841)
_SITES = ArgumentSites(0x4A7FD0, 0x4A82CC, 0x4A82D0, 0x3DA8B0)
_PHASE = SiteMap(0x3DA804, 0x3DB004, (TextSegment(0, 0x600000, 0),),
                 (("body_inference", _SITES.body_inference_return),), ())
_LAYOUT = ArgumentLayout(DECLARATION, "application", "argument_loop", 80, 72, 48)
_START = 0x90000000
_PARENT = 0x4AB174
_MAPS = f"{_START:x}-{_START + 0x600000:x} r-xp 00000000 08:40 1841 {_PROCESS.executable}\n".encode()
_MS = 1_000_000
_CONSOLE = (TARGET_NOTICE + "\n").encode()


def _clock(ticks: int) -> bytes:
    values = ["t", *["0"] * 49]
    values[11], values[17], values[19] = str(ticks), "1", str(_PROCESS.start_ticks)
    return f"{_PROCESS.pid} (coqchk) {' '.join(values)}\n".encode()


def _frame(pc: int, name: str) -> bytes:
    return f'addr="{_START + pc:#x}",func="{name}",arch="aarch64"'.encode()


def _fixture(site: Site, milliseconds: int, ticks: int, *, live: bool = False, word: int = 1,
             resume: bool = True) -> tuple[StoppedInferior, bytes, tuple[int, ...]]:
    declaration = _frame(_SITES.body_inference_return, DECLARATION)
    outside = _frame(0x4AB15C, "body")
    caller = _frame(_PARENT, "application_parent")
    if site in ("arm", "timer"):
        frames = [_frame(0x48203C, "comparison")]
        if site == "timer" or live:
            frames.extend((_frame(_SITES.comparison_return, _LAYOUT.loop), caller))
        frames.extend((outside, declaration))
        values = (0x1000, _START + _PARENT, word) if site == "timer" or live else ()
        request = site
        kind = 'signal-received",signal-name="SIGINT'
    else:
        pc = {"application": _SITES.application_entry, "entry": _SITES.comparison_call,
              "return": _SITES.comparison_return}[site]
        frames = [_frame(pc, _LAYOUT.application if site == "application" else _LAYOUT.loop),
                  caller, declaration]
        values = (0x1050, _START + _PARENT) if site == "application" else (0x1000, _START + _PARENT, word)
        request = "breakpoint"
        kind = "breakpoint-hit"
    event = f'*stopped,reason="{kind}",thread-id="1",stopped-threads="all",frame={{'.encode() + frames[0] + b"}"
    stack = b"stack=[" + b",".join(
        f'frame={{level="{i}",'.encode() + frame + b"}" for i, frame in enumerate(frames)) + b"]"
    stopped = StoppedInferior(request, milliseconds * _MS, (milliseconds + 1) * _MS if resume else None,
                              event, _MAPS, _clock(ticks))
    return stopped, stack, values


def _stop(site: Site, milliseconds: int, ticks: int, *, live: bool = False, word: int = 1,
          resume: bool = True) -> RawArgumentStop:
    inferior, stack, values = _fixture(site, milliseconds, ticks, live=live, word=word, resume=resume)
    remaining = iter((stack, *(f'value="{value}"'.encode() for value in values)))
    token = milliseconds * 10

    def read(command: str) -> Reply:
        nonlocal token
        token += 1
        return Reply(Command(inferior.time_ns, token, command), f"{token}^done,".encode() + next(remaining))

    return collect_stop(inferior, read, layout=_LAYOUT, sites=_SITES, process=_PROCESS, phase=_PHASE)


def _replay(*stops: RawArgumentStop, console: bytes = _CONSOLE) -> ArgumentTiming:
    return replay_stops(stops, console=console, layout=_LAYOUT, sites=_SITES, process=_PROCESS, phase=_PHASE,
                        hertz=100, launched_at_ns=0)


def _refuse(*stops: RawArgumentStop, console: bytes = _CONSOLE) -> None:
    try:
        _replay(*stops, console=console)
    except ReplayError:
        return
    raise AssertionError("malformed raw Q39 stop received a timing verdict")


def _matched_arguments_and_frame_reuse() -> None:
    arm, app = _stop("arm", 100, 3), _stop("application", 114, 3)
    entry, ret = _stop("entry", 130, 3), _stop("return", 151, 5)
    result = _replay(arm, app, entry, ret, _stop("entry", 160, 5, word=3),
                     _stop("return", 170, 5, word=3, resume=False))
    ensure(result == ArgumentTiming("successive_short_arguments", (
        ArgumentInterval(1, 0, 10 * _MS, 30 * _MS, True, True),
        ArgumentInterval(1, 1, 0, 10 * _MS, True, True),
    )), str(result))
    reused = _replay(arm, app, entry, ret, _stop("application", 152, 5), _stop("entry", 160, 5, word=3),
                     _stop("return", 170, 5, word=3, resume=False))
    ensure(reused.outcome == "unresolved" and [item.application for item in reused.intervals] == [1, 2], str(reused))


def _interrupted_suffix() -> None:
    arm = _stop("arm", 100, 3, live=True)
    timed = _stop("timer", 352, 15, resume=False)
    result = _replay(arm, timed)
    ensure(result == ArgumentTiming("long_argument", (
        ArgumentInterval(1, 0, 110 * _MS, 130 * _MS, False, False),
    )), str(result))
    ensure(' --frame 1 "*(unsigned long *) ($sp + 48)"' in timed.values[-1].command.text,
           "interrupted sample must read the loop frame, not the top conversion frame")


def _refuse_substituted_raw_evidence() -> None:
    arm, entry, ret = _stop("arm", 100, 3), _stop("entry", 110, 3), _stop("return", 123, 4, resume=False)
    _refuse(arm, ret)
    _refuse(arm, entry, ret, console=_CONSOLE + b"checking cst:Later\n")
    for change in (
        replace(ret.inferior, proc_stat=ret.inferior.proc_stat[:-1]),
        replace(ret.inferior, proc_stat=ret.inferior.proc_stat.replace(b"1721", b"1722")),
        replace(ret.inferior, mappings=_MAPS.replace(b"1841", b"1842")),
        replace(ret.inferior, event=ret.inferior.event.replace(b'thread-id="1"', b'thread-id="2"')),
    ):
        _refuse(arm, entry, replace(ret, inferior=change))
    for reply in (
        replace(ret.values[-1], raw=ret.values[-1].raw.replace(b'value="1"', b'value="3"')),
        replace(ret.values[-1], command=replace(ret.values[-1].command,
                                                text=ret.values[-1].command.text.replace("+ 48", "+ 72"))),
        replace(ret.values[-1], command=replace(ret.values[-1].command, token=entry.values[-1].command.token)),
    ):
        _refuse(arm, entry, replace(ret, values=(*ret.values[:-1], reply)))
    other_compare = replace(ret, stack=replace(ret.stack, raw=ret.stack.raw.replace(
        b'addr="0x904a82d0"', b'addr="0x904a82d4"')))
    _refuse(arm, entry, other_compare)


def cases() -> list[Case]:
    return [Case("bind consecutive indexes and distinguish reused application frames from raw MI",
                 _matched_arguments_and_frame_reuse),
            Case("read a live interrupted suffix without turning it into a return", _interrupted_suffix),
            Case("refuse changed raw clocks, executable mappings, frames or MI command bindings",
                 _refuse_substituted_raw_evidence)]

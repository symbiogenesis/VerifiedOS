# SPDX-License-Identifier: Apache-2.0
"""Focused replay controls for Q39 argument identity, pairing and timing."""

from dataclasses import replace

from tests.harness import Case, ensure
from vos.q39_parser_observation import Process, ReplayError
from vos.q39_parser_timing import (
    ArgumentFrame,
    ArgumentInterval,
    ArgumentSites,
    ArgumentTiming,
    Site,
    Stop,
    replay,
)

_PROCESS = Process(421, 1721, "/sealed/checker", (8, 64), 1841)
_SITES = ArgumentSites(0x4A7FD0, 0x4A82CC, 0x4A82D0, 0x3DA8B0)
_FRAME = ArgumentFrame(0x1010, 0x4AB174, 0x800, _SITES.comparison_return, 1)
_MS = 1_000_000


def _clock(ticks: int, *, pid: int = _PROCESS.pid, start: int = _PROCESS.start_ticks) -> bytes:
    fields = ["t", *(["0"] * 49)]
    fields[11], fields[17], fields[19] = str(ticks), "1", str(start)
    return f"{pid} (checker (root)) {' '.join(fields)}\n".encode()


def _stop(site: Site, when_ms: int, ticks: int, *, word: int = 1,
          resume: bool = True) -> Stop:
    pcs = {"arm": 0x4A633C, "application": _SITES.application_entry,
           "entry": _SITES.comparison_call, "return": _SITES.comparison_return, "timer": 0x47F8F0}
    return Stop(site, when_ms * _MS, (when_ms + 1) * _MS if resume else None,
                pcs[site], _SITES.body_inference_return, _clock(ticks),
                _FRAME.activation_anchor if site == "application" else None,
                replace(_FRAME, index_word=word) if site in ("entry", "return", "timer") else None)


def _replay(*stops: Stop) -> ArgumentTiming:
    return replay(stops, sites=_SITES, process=_PROCESS, hertz=100, launched_at_ns=0)


def _reject(*stops: Stop) -> None:
    try:
        _replay(*stops)
    except ReplayError:
        return
    raise AssertionError("malformed Q39 observation received a timing verdict")


def _short_consecutive() -> None:
    result = _replay(_stop("arm", 100, 3), _stop("application", 120, 3),
                     _stop("entry", 130, 3), _stop("return", 151, 5),
                     _stop("entry", 160, 5, word=3), _stop("return", 170, 5, word=3, resume=False))
    ensure(result == ArgumentTiming("successive_short_arguments", (
        ArgumentInterval(1, 0, 10 * _MS, 30 * _MS, True, True),
        ArgumentInterval(1, 1, 0, 10 * _MS, True, True),
    )), str(result))


def _long_and_partial() -> None:
    arm = replace(_stop("arm", 100, 3), argument=_FRAME)
    timed = _stop("timer", 352, 15, resume=False)
    result = _replay(arm, timed)
    ensure(result == ArgumentTiming("long_argument", (
        ArgumentInterval(1, 0, 110 * _MS, 130 * _MS, False, False),
    )), str(result))
    completion = _replay(_stop("arm", 100, 3), _stop("entry", 121, 4),
                         _stop("return", 245, 15, resume=False))
    ensure(completion == ArgumentTiming("long_argument", (
        ArgumentInterval(1, 0, 100 * _MS, 120 * _MS, True, True),
    )), str(completion))
    uncertain = _replay(arm, replace(timed, proc_stat=_clock(13)))
    ensure(uncertain.outcome == "unresolved" and not uncertain.intervals[0].returned, str(uncertain))


def _frame_reuse() -> None:
    result = _replay(_stop("arm", 100, 3), _stop("application", 120, 3),
                     _stop("entry", 130, 3), _stop("return", 140, 4),
                     _stop("application", 141, 4), _stop("entry", 150, 4, word=3),
                     _stop("return", 160, 5, word=3, resume=False))
    ensure(result.outcome == "unresolved" and [item.application for item in result.intervals] == [1, 2], str(result))


def _refuse_stale_clock_and_order() -> None:
    arm, enter = _stop("arm", 100, 3), _stop("entry", 110, 3)
    returned = _stop("return", 122, 4, resume=False)
    for changed in (_clock(4, start=99), _clock(4, pid=42), _clock(4)[:-1], _clock(4)[:-3] + b"\n", _clock(2), _clock(43),
                    _clock(4).replace(b" t ", b" S ")):
        _reject(arm, enter, replace(returned, proc_stat=changed))
    _reject(arm, replace(enter, resumed_at_ns=None), returned)
    _reject(arm, enter, replace(returned, time_ns=105 * _MS))
    _reject(arm, enter, _stop("timer", 120, 4, resume=False))
    _reject(arm, enter, _stop("timer", 2_101, 14, resume=False))


def _refuse_mismatched_argument() -> None:
    arm, enter = _stop("arm", 100, 3), _stop("entry", 110, 3)
    returned = _stop("return", 122, 4, resume=False)
    _reject(arm, returned)
    _reject(arm, enter, _stop("application", 120, 3))
    _reject(arm, enter, _stop("entry", 120, 3))
    _reject(arm, enter, replace(returned, argument=replace(_FRAME, index_word=3)))
    _reject(arm, enter, replace(returned, argument=replace(_FRAME, index_word=2)))
    _reject(arm, enter, replace(returned, argument=replace(_FRAME, comparison_return=0x4A82D4)))
    _reject(arm, enter, replace(returned, declaration_return=0x3DA8DC))
    _reject(arm, enter, replace(returned, pc=0x4A82D4))


def cases() -> list[Case]:
    return [Case("distinguish two fully observed short consecutive argument indexes", _short_consecutive),
            Case("record long arguments and preserve an interrupted conversion suffix", _long_and_partial),
            Case("keep activations distinct across reused stack storage", _frame_reuse),
            Case("refuse stale, incomplete, impossible or out-of-order CPU clock readings",
                 _refuse_stale_clock_and_order),
            Case("refuse return or reentry with an unbound argument identity", _refuse_mismatched_argument)]

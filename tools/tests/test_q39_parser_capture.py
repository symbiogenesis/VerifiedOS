# SPDX-License-Identifier: Apache-2.0
"""Exercise the live controller's input boundaries without launching a checker."""

import gzip
import selectors
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.harness import TOOLS, Case, ensure
from vos.q39_parser_capture import _OUTPUT_CAP, _ArgumentTimer, _bound_breakpoint, _Session
from vos.q39_parser_inputs import ParserInvocation
from vos.q39_parser_observation import Process, ReplayError, SiteMap, TextSegment, mapped_address
from vos.q39_parser_timing import _TIMER_NS, ArgumentFrame, Stop

_CHECKER_LOG = (TOOLS.parent / "docs/implementation/retained-evidence/q39"
                / "bounded-parser-profile-20261013/parser.log.gz")


def _console_boundary() -> None:
    notice = gzip.decompress(_CHECKER_LOG.read_bytes()).splitlines(keepends=True)[-1]
    spaced_notice = notice.replace(b"checking cst:", b"checking cst: ", 1)
    with TemporaryDirectory() as work:
        cwd = Path(work)
        session = _Session(ParserInvocation(cwd, (), (), (), ()))
        session.pidfd = 1
        key = selectors.SelectorKey(1, 1, selectors.EVENT_READ, "console")
        process = Process(123, 234, "/checker", (8, 1), 3)
        try:
            chunks = [spaced_notice, notice[:20], notice[20:], notice]
            with (patch.object(session.selector, "select", return_value=[(key, selectors.EVENT_READ)]),
                  patch("os.read", side_effect=chunks), patch.object(session, "_identity", return_value=process)):
                session._pump(0)
                ensure(session.notice is None, "a space after the checker notice label triggered the clock")
                session._pump(0)
                ensure(session.notice is None, "a partial declaration notice triggered the stop clock")
                session._pump(0)
                ensure(session.notice is not None and session.running == process, "complete notice was not bound")
                try:
                    session._pump(0)
                except ReplayError as error:
                    ensure("duplicated" in str(error), str(error))
                else:
                    raise AssertionError("duplicate target notice was accepted")
            ensure((cwd / "console.log").read_bytes() == spaced_notice + notice * 2,
                   "console bytes were not retained before refusal")
        finally:
            session.pidfd = None
            session.close()


def _combined_output_bound() -> None:
    with TemporaryDirectory() as work:
        cwd = Path(work)
        session = _Session(ParserInvocation(cwd, (), (), (), ()))
        try:
            session.output = _OUTPUT_CAP - 4
            session._save("mi.log", b"ok")
            try:
                session._save("console.log", b"abc")
            except ReplayError as error:
                ensure("total output limit" in str(error), str(error))
            else:
                raise AssertionError("combined capture output exceeded its cap")
            ensure(session.output_limit_hit, "cleanup could not report that the capture was truncated")
            ensure((cwd / "mi.log").read_bytes() == b"ok" and (cwd / "console.log").read_bytes() == b"ab",
                   "output cap did not preserve the exact available prefix")
        finally:
            session.close()


def _terminal_observations() -> None:
    with TemporaryDirectory() as work:
        session = _Session(ParserInvocation(Path(work), (), (), (), ()))
        try:
            session.mi.extend([b'*stopped,reason="signal-received",signal-name="SIGINT"',
                               b'*stopped,reason="exited-signalled",signal-name="SIGTERM"',
                               b'*stopped,reason="exited",signal-name='])
            ensure(session._terminal() == [{"reason": "exited-signalled", "signal": "SIGTERM"},
                                           {"reason": "unreadable", "signal": None}],
                   "cleanup terminal observations were lost or substituted")
        finally:
            session.close()


def _argument_timer() -> None:
    timer = _ArgumentTimer()
    selected = ArgumentFrame(0xA00, 0xAA00, 0x9F0, 0xC04, 1)
    nested = ArgumentFrame(0x900, 0xBB00, 0x8F0, 0xC04, 1)
    second = ArgumentFrame(0xA00, 0xAA00, 0x9F0, 0xC04, 3)
    timer.update(Stop("entry", 90, 100, 0xC00, 0xD00, b"", argument=selected))
    timer.update(Stop("entry", 190, 200, 0xC00, 0xD00, b"", argument=nested))
    timer.update(Stop("return", 290, 300, 0xC04, 0xD00, b"", argument=nested))
    ensure(timer.due == 100 + _TIMER_NS, "nested stops extended or cleared the selected timer")
    timer.update(Stop("return", 390, 400, 0xC04, 0xD00, b"", argument=selected))
    ensure(timer.due is None, "the timer remained armed for a completed conversion")
    timer.update(Stop("entry", 490, 500, 0xC00, 0xD00, b"", argument=second))
    ensure(timer.due == 500 + _TIMER_NS, "the next selected argument did not start its own timer")
    timer.update(Stop("timer", 500 + _TIMER_NS, 600 + _TIMER_NS, 0xC08, 0xD00, b"", argument=second))
    timer.update(Stop("entry", 690 + _TIMER_NS, 700 + _TIMER_NS, 0xC00, 0xD00, b"", argument=second))
    ensure(timer.due is None, "the one-shot interrupt was rearmed")


def _mapped_breakpoint() -> None:
    process = Process(1, 2, "/checker", (8, 1), 3)
    phase = SiteMap(0, 0, (TextSegment(0x1000, 0x3000, 0x11000),), (), ())
    mapping = b"700000-703000 r-xp 00001000 08:01 3 /checker\n"
    ensure(mapped_address(0x12000, mapping, process, phase) == 0x701000,
           "breakpoint translation did not join the executable ELF segment to procfs")
    for invalid in (mapping + mapping, mapping.replace(b"08:01", b"08:02"), mapping.replace(b"r-xp", b"r--p")):
        try:
            mapped_address(0x12000, invalid, process, phase)
        except ReplayError:
            continue
        raise AssertionError("a substituted or ambiguous executable mapping was accepted")


def _native_breakpoint_reply() -> None:
    result = (b'12^done,bkpt={number="1",type="breakpoint",disp="keep",enabled="y",addr="0x0000b33c4037f718",'
              b'func="camlTimed_control__application_387",file="timed_control.ml",line="16",'
              b'thread-groups=["i1"],times="0",original-location="*0xb33c4037f718"}')
    _bound_breakpoint(result, 0xB33C4037F718, "i1")
    for changed in (result.replace(b'thread-groups=["i1"]', b'thread-groups=["i1","i2"]'),
                    result.replace(b'thread-groups=["i1"]', b'thread-groups=["i2"]'),
                    result.replace(b'addr="0x0000b33c4037f718"', b'addr="0x0000b33c4037f71c"')):
        try:
            _bound_breakpoint(changed, 0xB33C4037F718, "i1")
        except ReplayError:
            continue
        raise AssertionError("breakpoint reply accepted an unrelated group or instruction address")


def cases() -> list[Case]:
    return [Case("start the stop clock at a complete unique owned notice", _console_boundary),
            Case("cap the combined streams while preserving the raw prefix", _combined_output_bound),
            Case("keep actual and malformed terminal records distinct", _terminal_observations),
            Case("time only the selected conversion through nested stops", _argument_timer),
            Case("translate a breakpoint only through its bound executable mapping", _mapped_breakpoint),
            Case("bind the observed GDB breakpoint reply to one group and address", _native_breakpoint_reply)]

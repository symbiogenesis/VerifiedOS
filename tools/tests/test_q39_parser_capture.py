# SPDX-License-Identifier: Apache-2.0
"""Exercise the live controller's input boundaries without launching a checker."""

import gzip
import selectors
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.harness import TOOLS, Case, ensure
from vos.q39_parser_capture import _OUTPUT_CAP, _Session
from vos.q39_parser_inputs import ParserInvocation
from vos.q39_parser_observation import Process, ReplayError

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


def cases() -> list[Case]:
    return [Case("start the stop clock at a complete unique owned notice", _console_boundary),
            Case("cap the combined streams while preserving the raw prefix", _combined_output_bound),
            Case("keep actual and malformed terminal records distinct", _terminal_observations)]

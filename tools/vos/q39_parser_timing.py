# SPDX-License-Identifier: Apache-2.0
"""Replay bounded Q39 argument timings from scoped debugger stops.

The [timed observation](../../docs/implementation/contracts/contained-checker-observation.md#one-timed-parser-argument-observation)
owns the argument identities, decisive thresholds, and launch and cleanup limits.
"""

import re
from dataclasses import dataclass
from typing import Literal

from vos.q39_parser_observation import Process, ReplayError

_NS_PER_SECOND = 1_000_000_000
_LAUNCH_NS = 90 * _NS_PER_SECOND
_ARMED_NS = 2 * _NS_PER_SECOND
_TIMER_NS = 250_000_000
_THRESHOLD_NS = 100_000_000
_MAX_ARMED_STOPS = 16
_DECIMAL = re.compile(rb"[0-9]{1,20}")
_PROC_NUMBER = re.compile(rb"-?[0-9]{1,20}")

type Site = Literal["arm", "application", "entry", "return", "timer"]
type Outcome = Literal["long_argument", "successive_short_arguments", "unresolved"]


@dataclass(frozen=True)
class ArgumentSites:
    application_entry: int
    comparison_call: int
    comparison_return: int
    body_inference_return: int


@dataclass(frozen=True)
class ArgumentFrame:
    """Linked call-chain evidence and the raw word in the application slot."""

    caller_stack: int
    caller_return: int
    comparison_stack: int
    comparison_return: int
    index_word: int

    @property
    def activation_anchor(self) -> tuple[int, int]:
        return self.caller_stack, self.caller_return

    @property
    def index(self) -> int:
        return (self.index_word - 1) // 2


@dataclass(frozen=True)
class Stop:
    """One all-stop with linked PCs, unwound frame evidence, and original procfs bytes."""

    site: Site
    time_ns: int
    resumed_at_ns: int | None
    pc: int
    declaration_return: int
    proc_stat: bytes
    activation_anchor: tuple[int, int] | None = None
    argument: ArgumentFrame | None = None


@dataclass(frozen=True)
class ArgumentInterval:
    application: int
    index: int
    lower_ns: int
    upper_ns: int
    complete: bool
    returned: bool


@dataclass(frozen=True)
class ArgumentTiming:
    outcome: Outcome
    intervals: tuple[ArgumentInterval, ...]


@dataclass(frozen=True)
class _Pending:
    application: int
    frame: ArgumentFrame
    ticks: int
    observed_entry: bool
    resumed_at_ns: int | None


def user_ticks(raw: bytes, process: Process) -> int:
    """Bind the user clock reading to the same stopped one-thread process."""
    if not raw.endswith(b"\n") or len(raw) > 4096:
        raise ReplayError("incomplete Q39 procfs clock record")
    pid, opening, remainder = raw.partition(b" (")
    command, closing, fields = remainder.rpartition(b") ")
    values = fields.split()
    if (not opening or not command or not closing or len(values) != 50
            or values[0] != b"t" or values[17] != b"1"
            or pid != str(process.pid).encode("ascii")
            or values[19] != str(process.start_ticks).encode("ascii")
            or not _DECIMAL.fullmatch(values[11])
            or any(not _PROC_NUMBER.fullmatch(value) for value in values[1:])):
        raise ReplayError("Q39 procfs clock does not bind the stopped process and user clock")
    return int(values[11])


def _bounds(delta_ticks: int, hertz: int) -> tuple[int, int]:
    lower = max(0, delta_ticks - 1) * _NS_PER_SECOND // hertz
    upper = ((delta_ticks + 1) * _NS_PER_SECOND + hertz - 1) // hertz
    return lower, upper


def _frame(stop: Stop, sites: ArgumentSites) -> ArgumentFrame:
    frame = stop.argument
    if (frame is None or any(value <= 0 or value % 16 for value in
                             (frame.caller_stack, frame.comparison_stack))
            or frame.caller_return <= 0 or frame.caller_return % 4
            or frame.comparison_return != sites.comparison_return
            or not 0 < frame.index_word < 1 << 63 or not frame.index_word % 2):
        raise ReplayError("invalid Q39 argument frame, tagged index or return address")
    return frame


def replay(stops: tuple[Stop, ...], *, sites: ArgumentSites, process: Process,
           hertz: int, launched_at_ns: int) -> ArgumentTiming:
    """Decide only intervals backed by matched activation, frame, argument and clock data.

    The capture reader supplies linked addresses from the bound executable mappings and
    actual debugger replies. This classifier checks the argument and clock relation.
    """
    if (not 1 <= hertz <= 1_000_000 or launched_at_ns < 0
            or min(process.pid, process.start_ticks) <= 0
            or len(stops) > _MAX_ARMED_STOPS
            or not 0 < sites.application_entry < sites.comparison_call
            or sites.comparison_return != sites.comparison_call + 4
            or any(address <= 0 or address % 4 for address in (
                sites.application_entry, sites.comparison_call, sites.body_inference_return))):
        raise ReplayError("invalid Q39 clock, process or observation sites")
    if not stops:
        return ArgumentTiming("unresolved", ())
    arm = stops[0]
    if arm.site != "arm" or not launched_at_ns <= arm.time_ns <= launched_at_ns + _LAUNCH_NS:
        raise ReplayError("Q39 arming stop is missing or outside its launch window")

    previous: Stop | None = None
    previous_ticks = 0
    identities: dict[tuple[int, int], int] = {}
    pending: dict[tuple[int, int], _Pending] = {}
    returned: dict[int, ArgumentInterval] = {}
    intervals: list[ArgumentInterval] = []
    next_application = 1
    selected: int | None = None
    outcome: Outcome = "unresolved"
    timer_seen = False
    for stop in stops:
        ticks = user_ticks(stop.proc_stat, process)
        if (outcome != "unresolved" or not arm.time_ns <= stop.time_ns <= arm.time_ns + _ARMED_NS
                or stop.pc <= 0 or stop.pc % 4
                or (stop.resumed_at_ns is not None and
                    not stop.time_ns <= stop.resumed_at_ns <= arm.time_ns + _ARMED_NS)
                or (previous is not None and (
                    previous.resumed_at_ns is None or stop.time_ns < previous.resumed_at_ns
                    or ticks < previous_ticks or _bounds(ticks - previous_ticks, hertz)[0]
                    > stop.time_ns - previous.resumed_at_ns))):
            raise ReplayError("Q39 time, resume or stop order is inconsistent")
        previous, previous_ticks = stop, ticks
        if stop.site == "arm":
            if stop is not arm or stop.activation_anchor is not None:
                raise ReplayError("Q39 capture contains a substituted arming stop")
            if stop.argument is None:
                continue
        if stop.declaration_return != sites.body_inference_return:
            raise ReplayError("Q39 argument does not bind the scoped body-inference caller")
        if stop.site == "application":
            anchor = stop.activation_anchor
            if (stop.pc != sites.application_entry or stop.argument is not None or anchor is None
                    or len(anchor) != 2 or anchor[0] <= 0 or anchor[0] % 16
                    or anchor[1] <= 0 or anchor[1] % 4 or anchor in pending):
                raise ReplayError("Q39 application entry is unbound or reused a live frame")
            identities[anchor] = next_application
            next_application += 1
            continue
        frame = _frame(stop, sites)
        anchor = frame.activation_anchor
        if stop.activation_anchor is not None:
            raise ReplayError("Q39 argument stop unexpectedly contains an application marker")
        if stop.site in ("arm", "entry"):
            if anchor in pending or (stop.site == "entry" and stop.pc != sites.comparison_call):
                raise ReplayError("Q39 comparison reentered or hit a different call site")
            if anchor not in identities:
                # The first observed application may already have been active when probes armed.
                if selected is not None:
                    raise ReplayError("Q39 subsequent comparison has no observed application activation")
                identities[anchor] = next_application
                next_application += 1
            application = identities[anchor]
            if application in returned and frame.index != returned[application].index + 1:
                raise ReplayError("Q39 argument index did not advance within the application")
            if selected is None:
                selected = application
            pending[anchor] = _Pending(application, frame, ticks, stop.site == "entry", stop.resumed_at_ns)
            continue
        entry = pending.get(anchor)
        if (entry is None or entry.frame != frame or entry.application != identities.get(anchor)
                or entry.resumed_at_ns is None):
            raise ReplayError("Q39 return or timer does not match the observed argument entry")
        if stop.site == "return":
            if stop.pc != sites.comparison_return:
                raise ReplayError("Q39 return did not reach the bound continuation")
            del pending[anchor]
        elif (stop.site != "timer" or timer_seen or entry.application != selected
              or stop.pc in (sites.comparison_call, sites.comparison_return)
              or stop.time_ns < entry.resumed_at_ns + _TIMER_NS):
            raise ReplayError("Q39 timer does not bind a stopped live selected conversion")
        else:
            timer_seen = True

        lower, upper = _bounds(ticks - entry.ticks, hertz)
        did_return = stop.site == "return"
        interval = ArgumentInterval(entry.application, frame.index, lower, upper,
                                    entry.observed_entry and did_return, did_return)
        intervals.append(interval)
        last = returned.get(entry.application)
        if entry.application == selected:
            if lower >= _THRESHOLD_NS:
                outcome = "long_argument"
            elif (interval.complete and upper < _THRESHOLD_NS and last is not None
                  and last.complete and last.upper_ns < _THRESHOLD_NS and frame.index == last.index + 1):
                outcome = "successive_short_arguments"
        if did_return:
            returned[entry.application] = interval
    return ArgumentTiming(outcome, tuple(intervals))

# SPDX-License-Identifier: Apache-2.0
"""Read timed argument stops from raw GDB/MI and procfs evidence.

The [observation predicate](../../docs/implementation/contracts/contained-checker-observation.md#one-timed-parser-argument-observation)
requires the live argument identity and the original clock sample at each stop.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from vos.q39_parser_observation import (
    Command,
    MiValue,
    Process,
    ReplayError,
    SiteMap,
    _fields,
    _frame_pc,
    _lines,
    _link_address,
    _notice,
)
from vos.q39_parser_timing import (
    _MAX_ARMED_STOPS,
    ArgumentFrame,
    ArgumentSites,
    ArgumentTiming,
    Site,
    Stop,
    replay,
)

type StopRequest = Literal["arm", "breakpoint", "timer"]
_NUMBER = re.compile(r"(?:[0-9]{1,20}|0[xX][0-9a-fA-F]{1,16})")


@dataclass(frozen=True)
class ArgumentLayout:
    """Names and stack slots read from the executable's bound static evidence."""

    declaration: str
    application: str
    loop: str
    stack_size: int
    caller_slot: int
    index_slot: int


@dataclass(frozen=True)
class Reply:
    command: Command
    raw: bytes


@dataclass(frozen=True)
class StoppedInferior:
    requested: StopRequest
    time_ns: int
    resumed_at_ns: int | None
    event: bytes
    mappings: bytes
    proc_stat: bytes


@dataclass(frozen=True)
class RawArgumentStop:
    inferior: StoppedInferior
    stack: Reply
    values: tuple[Reply, ...]


@dataclass(frozen=True)
class _ReadPlan:
    site: Site
    pc: int
    declaration_return: int
    caller_pc: int
    expressions: tuple[str, ...]


def _record(raw: bytes, prefix: bytes) -> dict[str, MiValue]:
    if not raw.startswith(prefix) or b"\n" in raw or b"\r" in raw:
        raise ReplayError("Q39 expected one complete MI record")
    try:
        return _fields(raw[len(prefix):].decode())
    except UnicodeDecodeError as error:
        raise ReplayError("invalid encoding in Q39 MI record") from error


def _result(reply: Reply, command: str) -> dict[str, MiValue]:
    if reply.command.text != command or reply.command.token <= 0:
        raise ReplayError("Q39 MI reply did not bind the requested read")
    return _record(reply.raw, f"{reply.command.token}^done,".encode())


def _stack_command(inferior: StoppedInferior) -> tuple[str, dict[str, MiValue]]:
    event = _record(inferior.event, b"*stopped,")
    thread = event.get("thread-id")
    expected = "breakpoint-hit" if inferior.requested == "breakpoint" else "signal-received"
    if (not isinstance(thread, str) or not re.fullmatch(r"[1-9][0-9]*", thread)
            or event.get("stopped-threads") != "all" or event.get("reason") != expected
            or (expected == "signal-received" and event.get("signal-name") != "SIGINT")):
        raise ReplayError("Q39 stop does not match the requested all-stop observation")
    return f"-stack-list-frames --thread {thread}", event


def _plan(inferior: StoppedInferior, stack: Reply, *, layout: ArgumentLayout, sites: ArgumentSites,
          process: Process, phase: SiteMap) -> _ReadPlan:
    command, event = _stack_command(inferior)
    top = event.get("frame")
    frames = _result(stack, command).get("stack")
    if (not isinstance(frames, list) or not frames or not isinstance(top, dict)
            or any(top.get(key) != frames[0].get(key) for key in ("addr", "func", "arch"))
            or any(frame.get("level") != str(level) or frame.get("arch") != "aarch64"
                   for level, frame in enumerate(frames))):
        raise ReplayError("Q39 MI stack is incomplete or belongs to a different stop")

    def linked(frame: dict[str, MiValue]) -> int:
        return _link_address(_frame_pc(frame), inferior.mappings, process, phase)

    pc = linked(frames[0])
    site: Site
    level = 0
    callers = [i for i, frame in enumerate(frames) if frame.get("func") == layout.declaration]
    if len(callers) != 1:
        raise ReplayError("Q39 argument stop does not bind one live declaration")
    (caller,) = callers
    declaration_return = linked(frames[caller])
    if inferior.requested == "breakpoint":
        if pc == sites.application_entry and frames[0].get("func") == layout.application:
            site = "application"
        elif pc == sites.comparison_call and frames[0].get("func") == layout.loop:
            site = "entry"
        elif pc == sites.comparison_return and frames[0].get("func") == layout.loop:
            site = "return"
        else:
            raise ReplayError("Q39 breakpoint did not stop at a bound argument site")
    else:
        site = inferior.requested
        live = [i for i, frame in enumerate(frames[1:caller], start=1)
                if frame.get("func") == layout.loop and linked(frame) == sites.comparison_return]
        if not live and site == "arm":
            return _ReadPlan(site, pc, declaration_return, 0, ())
        if not live:
            raise ReplayError("Q39 timed interrupt has no live argument comparison below it")
        level = live[0]
    if level >= caller or declaration_return != sites.body_inference_return:
        raise ReplayError("Q39 argument is outside the scoped body-inference caller")
    registers = ("(unsigned long) $sp", "(unsigned long) $x30") if site == "application" else (
        "(unsigned long) $sp",
        f"*(unsigned long *) ($sp + {layout.caller_slot})",
        f"*(unsigned long *) ($sp + {layout.index_slot})",
    )
    thread = event["thread-id"]
    prefix = f"-data-evaluate-expression --thread {thread} --frame {level}"
    return _ReadPlan(site, pc, declaration_return, _frame_pc(frames[level + 1]),
                     tuple(f'{prefix} "{expression}"' for expression in registers))


def _values(raw: RawArgumentStop, plan: _ReadPlan) -> tuple[int, ...]:
    if len(raw.values) != len(plan.expressions):
        raise ReplayError("Q39 stop is missing the scoped frame readings")
    previous = raw.stack.command
    values = []
    for reply, command in zip(raw.values, plan.expressions, strict=True):
        if (reply.command.token <= previous.token or reply.command.time < previous.time
                or (raw.inferior.resumed_at_ns is not None
                    and reply.command.time > raw.inferior.resumed_at_ns)):
            raise ReplayError("Q39 frame readings were not taken in stopped command order")
        result = _result(reply, command).get("value")
        if not isinstance(result, str) or not _NUMBER.fullmatch(result):
            raise ReplayError("Q39 frame reading did not return one unsigned word")
        value = int(result, 16 if result.lower().startswith("0x") else 10)
        if not 0 <= value < 1 << 64:
            raise ReplayError("Q39 frame reading exceeds the native word width")
        values.append(value)
        previous = reply.command
    return tuple(values)


def collect_stop(inferior: StoppedInferior, read: Callable[[str], Reply], *, layout: ArgumentLayout,
                 sites: ArgumentSites, process: Process, phase: SiteMap) -> RawArgumentStop:
    """Issue only the stack and frame-scoped reads required by the owned stop."""
    command, _ = _stack_command(inferior)
    stack = read(command)
    plan = _plan(inferior, stack, layout=layout, sites=sites, process=process, phase=phase)
    raw = RawArgumentStop(inferior, stack, tuple(read(command) for command in plan.expressions))
    _stop(raw, plan, layout=layout, sites=sites, process=process, phase=phase)
    return raw


def read_stop(raw: RawArgumentStop, *, layout: ArgumentLayout, sites: ArgumentSites,
              process: Process, phase: SiteMap) -> Stop:
    """Resolve the recorded GDB replies to the exact stopped argument."""
    plan = _plan(raw.inferior, raw.stack, layout=layout, sites=sites, process=process, phase=phase)
    return _stop(raw, plan, layout=layout, sites=sites, process=process, phase=phase)


def _stop(raw: RawArgumentStop, plan: _ReadPlan, *, layout: ArgumentLayout, sites: ArgumentSites,
          process: Process, phase: SiteMap) -> Stop:
    inferior = raw.inferior
    if (raw.stack.command.time < inferior.time_ns
            or (inferior.resumed_at_ns is not None and raw.stack.command.time > inferior.resumed_at_ns)):
        raise ReplayError("Q39 stack reading lies outside the stopped interval")
    values = _values(raw, plan)
    anchor = None
    argument = None
    if values:
        sp, caller_pc, *index = values
        if caller_pc != plan.caller_pc or not 0 < sp < (1 << 64) - layout.stack_size:
            raise ReplayError("Q39 observed caller return disagrees with the unwound parent")
        caller_return = _link_address(caller_pc, inferior.mappings, process, phase)
        if plan.site == "application":
            anchor = (sp, caller_return)
        else:
            (index_word,) = index
            argument = ArgumentFrame(sp + layout.stack_size, caller_return, sp, sites.comparison_return, index_word)
    return Stop(plan.site, inferior.time_ns, inferior.resumed_at_ns, plan.pc, plan.declaration_return,
                inferior.proc_stat, anchor, argument)


def replay_stops(raw: tuple[RawArgumentStop, ...], *, console: bytes, layout: ArgumentLayout,
                 sites: ArgumentSites, process: Process, phase: SiteMap, hertz: int,
                 launched_at_ns: int) -> ArgumentTiming:
    """Derive scoped frames from raw replies, then apply the bounded timing predicate."""
    if not 0 < len(raw) <= _MAX_ARMED_STOPS or raw[0].inferior.requested != "arm":
        raise ReplayError("missing Q39 arming evidence or exceeded the armed stop limit")
    _notice(console)

    def executable_mappings(stop: RawArgumentStop) -> tuple[str, ...]:
        return tuple(line for line in _lines(stop.inferior.mappings)
                     if len(parts := line.split(maxsplit=5)) == 6
                     and parts[1] == "r-xp" and parts[5] == process.executable)

    baseline = executable_mappings(raw[0])
    if not baseline or any(executable_mappings(stop) != baseline for stop in raw):
        raise ReplayError("Q39 executable mappings changed after arming")
    commands = [reply.command for stop in raw for reply in (stop.stack, *stop.values)]
    if any(right.token <= left.token or right.time < left.time for left, right in pairwise(commands)):
        raise ReplayError("Q39 timed stop reads do not have distinct ordered MI commands")
    stops = tuple(read_stop(stop, layout=layout, sites=sites, process=process, phase=phase) for stop in raw)
    return replay(stops, sites=sites, process=process, hertz=hertz, launched_at_ns=launched_at_ns)

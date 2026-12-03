# SPDX-License-Identifier: Apache-2.0
"""Replay the single-stop Parser phase decision from separately captured streams.

The [observation predicate](../../docs/implementation/contracts/contained-checker-observation.md#one-stopped-parser-observation)
owns input selection, capture and classification.
"""

import json
import re
from dataclasses import dataclass
from typing import Literal

TARGET = "compcert.cparser.Parser.MenhirLibParser.Complete.Valid.is_validator_forall_items"
TARGET_NOTICE = f"checking cst:{TARGET}"
DECLARATION = "camlCoq_checklib__Mod_checking__check_constant_declaration_1269"
_STOP_DELAY_NS = 100_000_000
_LAUNCH_CAP_NS = 90_000_000_000
_COLLECT_CAP_NS = 5_000_000_000

type Phase = Literal["type_inference", "body_inference", "final_comparison"]
type DigestLedger = tuple[tuple[str, str], ...]

_STRING = r'"(?:[^"\\]|\\.)*"'
_TOKEN = re.compile(rf'{_STRING}|[a-zA-Z0-9_-]+|[][{{}},=]')
_IDENTIFIER = re.compile(r"[a-zA-Z0-9_-]+")
_CONSOLE_MI = re.compile(r"(?:[0-9]+\^|[=*+][a-z-]+,)")
_NOTICE = re.compile(r"checking (?:cst:|module(?: type)?: ).+")
_SHA256 = re.compile(r"[a-f0-9]{64}")
_HEX = re.compile(r"0x[0-9a-fA-F]+")
type MiValue = str | dict[str, MiValue] | list[dict[str, MiValue]]


class ReplayError(ValueError):
    """A raw observation cannot decide the Parser hypothesis."""


@dataclass(frozen=True)
class Process:
    pid: int
    start_ticks: int
    executable: str
    device: tuple[int, int]
    inode: int


@dataclass(frozen=True)
class TextSegment:
    file_offset: int
    file_size: int
    virtual_address: int


@dataclass(frozen=True)
class SiteMap:
    notice_return: int
    declaration_end: int
    segments: tuple[TextSegment, ...]
    caller_returns: tuple[tuple[Phase, int], ...]
    closure_symbols: tuple[tuple[str, int, int], ...]


@dataclass(frozen=True)
class Timing:
    launch: int
    notice: int
    interrupt: int
    collected: int


@dataclass(frozen=True)
class Command:
    time: int
    token: int
    text: str


@dataclass(frozen=True)
class Capture:
    """Raw records with separately measured process, command and digest identities."""

    console: bytes
    mi: bytes
    mappings: bytes
    running: Process
    stopped: Process
    timing: Timing
    commands: tuple[Command, ...]
    expected: DigestLedger
    before: DigestLedger
    after: DigestLedger


@dataclass(frozen=True)
class Observation:
    notice: str
    pid: int
    caller_pc: int
    caller_return: int
    phase: Phase

    @property
    def supports_hypothesis(self) -> bool:
        return self.phase == "final_comparison"


def _lines(raw: bytes) -> list[str]:
    if not raw.endswith(b"\n"):
        raise ReplayError("empty or partial raw stream")
    try:
        return [line.removesuffix("\r") for line in raw.decode("utf-8").split("\n")[:-1]]
    except UnicodeDecodeError as error:
        raise ReplayError("invalid UTF-8 in raw stream") from error


def _notice(raw: bytes) -> str:
    notices = []
    for raw_line in _lines(raw):
        line = raw_line.strip()
        if _CONSOLE_MI.match(line):
            raise ReplayError("inferior console contains a debugger record lookalike")
        if _NOTICE.fullmatch(line):
            notices.append(line)
    if notices.count(TARGET_NOTICE) != 1 or notices[-1] != TARGET_NOTICE:
        last = notices[-1] if notices else "none"
        raise ReplayError(f"the named declaration must appear once as the last notice (read {last})")
    return TARGET


def _fields(raw: str) -> dict[str, MiValue]:
    """Read the small MI result subset used by the selected records."""
    tokens = [match.group() for match in _TOKEN.finditer(raw)]
    if "".join(tokens) != raw:
        raise ReplayError("malformed MI record")
    position = 0

    def take() -> str:
        nonlocal position
        if position >= len(tokens):
            raise ReplayError("truncated MI record")
        token = tokens[position]
        position += 1
        return token

    def fields(depth: int, end: str) -> dict[str, MiValue]:
        if depth > 4:
            raise ReplayError("unsupported MI nesting")
        result: dict[str, MiValue] = {}
        while position < len(tokens) and tokens[position] != end:
            name = take()
            if not _IDENTIFIER.fullmatch(name) or name in result or take() != "=":
                raise ReplayError("malformed or duplicate MI field")
            value = take()
            if value.startswith('"'):
                try:
                    result[name] = json.loads(value)
                except json.JSONDecodeError as error:
                    raise ReplayError("invalid MI string") from error
            elif value == "{":
                result[name] = fields(depth + 1, "}")
            elif value == "[" and name == "thread-groups":
                group = take()
                if not re.fullmatch(r'"i[1-9][0-9]*"', group) or take() != "]":
                    raise ReplayError("expected one owned MI thread group")
                result[name] = group[1:-1]
            elif value == "[" and name in {"stack", "args"}:
                frames: list[dict[str, MiValue]] = []
                if position < len(tokens) and tokens[position] != "]":
                    while True:
                        if name == "stack" and (take() != "frame" or take() != "="):
                            raise ReplayError("unexpected MI stack element")
                        if take() != "{":
                            raise ReplayError("expected MI tuple")
                        frames.append(fields(depth + 1, "}"))
                        if position < len(tokens) and tokens[position] == "]":
                            break
                        if take() != ",":
                            raise ReplayError("invalid MI list separator")
                if take() != "]":
                    raise ReplayError("invalid MI list ending")
                result[name] = frames
            else:
                raise ReplayError("unsupported MI field value")
            if position == len(tokens) or tokens[position] == end:
                break
            if take() != "," or position == len(tokens) or tokens[position] == end:
                raise ReplayError("invalid MI field separator")
        if end and take() != end:
            raise ReplayError("invalid MI tuple ending")
        return result

    return fields(0, "")


def _stack(capture: Capture) -> list[dict[str, MiValue]]:
    lines = _lines(capture.mi)
    start = [(index, _fields(line.removeprefix("=thread-group-started,")))
             for index, line in enumerate(lines) if line.startswith("=thread-group-started,")]
    stops = [(index, _fields(line.removeprefix("*stopped,")))
             for index, line in enumerate(lines) if line.startswith("*stopped,")]
    active = [(index, record) for index, record in stops
              if record.get("reason") not in ("exited", "exited-normally", "exited-signalled")]
    if len(start) != 1 or len(active) != 1:
        raise ReplayError("expected one inferior and one nonterminal stop")

    (start_index, group), = start
    (stop_index, stop), = active
    group_id = group.get("id")
    thread = stop.get("thread-id")
    threads = [_fields(line.removeprefix("=thread-created,"))
               for line in lines[start_index + 1:stop_index] if line.startswith("=thread-created,")]
    matching_threads = [item for item in threads if item.get("id") == thread]
    if (group.get("pid") != str(capture.stopped.pid) or not isinstance(group_id, str)
            or not isinstance(thread, str) or len(matching_threads) != 1
            or matching_threads[0].get("group-id") != group_id
            or stop.get("reason") != "signal-received" or stop.get("signal-name") != "SIGINT"
            or stop.get("stopped-threads") != "all"):
        raise ReplayError("PID or thread does not bind to the expected all-stop")
    terminal = [(index, record) for index, record in stops if index != stop_index]
    if (len(terminal) != 1 or terminal[0][1].get("reason") != "exited-signalled"
            or terminal[0][1].get("signal-name") != "SIGTERM"):
        raise ReplayError("the owned inferior's actual SIGTERM exit is missing or ambiguous")

    launches = [command for command in capture.commands if command.text == "-exec-run"]
    interrupts = [command for command in capture.commands
                  if command.text.startswith("-exec-interrupt")]
    stack_commands = [command for command in capture.commands
                      if command.text.startswith("-stack-list-frames")]
    if len(launches) != 1 or len(interrupts) != 1 or len(stack_commands) != 1:
        raise ReplayError("expected one launch, interrupt and stack command")
    (launch,) = launches
    (interrupt_command,) = interrupts
    (stack_command,) = stack_commands
    clock = capture.timing
    if len(capture.commands) != len({item.token for item in capture.commands}) or not (
        interrupt_command.text == "-exec-interrupt --all"
        and re.fullmatch(rf"-stack-list-frames --thread {re.escape(thread)}(?: 0 [0-9]+)?", stack_command.text)
        and clock.launch <= launch.time <= clock.notice <= interrupt_command.time == clock.interrupt
        <= stack_command.time <= clock.collected
        and 0 < launch.token < interrupt_command.token < stack_command.token
    ):
        raise ReplayError("issued MI commands do not bind to the selected stop and thread")

    interrupt = f"{interrupt_command.token}^done"
    interrupt_indices = [index for index, line in enumerate(lines) if line == interrupt]
    stack_prefix = f"{stack_command.token}^done,"
    stacks = [(index, _fields(line.removeprefix(stack_prefix)))
              for index, line in enumerate(lines) if line.startswith(stack_prefix)]
    if len(interrupt_indices) != 1 or len(stacks) != 1 or not (
        start_index < interrupt_indices[0] < stop_index < stacks[0][0] < terminal[0][0]
    ):
        raise ReplayError("MI interrupt, stop, stack and cleanup records do not correlate")

    frame_zero = stop.get("frame")
    frames = stacks[0][1].get("stack")
    if not isinstance(frames, list) or not frames or not isinstance(frame_zero, dict):
        raise ReplayError("missing MI stack")
    if any(frame_zero.get(key) != frames[0].get(key) for key in ("addr", "func", "arch")) or any(
        frame.get("level") != str(index) or frame.get("arch") != "aarch64"
        for index, frame in enumerate(frames)
    ):
        raise ReplayError("MI stack is incomplete or belongs to a different stop")
    return frames


def _executable_mappings(mappings: bytes, process: Process) -> tuple[tuple[int, int, int], ...]:
    matches = []
    for line in _lines(mappings):
        columns = line.split(maxsplit=5)
        if len(columns) != 6 or columns[-1] != process.executable:
            continue
        extent, mode, offset, device, inode, _ = columns
        try:
            start, end = (int(value, 16) for value in extent.split("-"))
            major, minor = (int(value, 16) for value in device.split(":"))
            if (mode == "r-xp" and (major, minor) == process.device
                    and int(inode, 10) == process.inode):
                matches.append((start, end, int(offset, 16)))
        except ValueError as error:
            raise ReplayError("malformed checker mapping") from error
    if any(start >= end for start, end, _ in matches):
        raise ReplayError("empty executable mapping")
    return tuple(matches)


def _link_address(pc: int, mappings: bytes, process: Process, sites: SiteMap) -> int:
    file_offsets = [offset + pc - start for start, end, offset in _executable_mappings(mappings, process)
                    if start <= pc < end]
    if len(file_offsets) != 1:
        raise ReplayError("caller PC does not have one executable checker mapping")
    (offset,) = file_offsets
    linked = [seg.virtual_address + offset - seg.file_offset for seg in sites.segments
              if seg.file_offset <= offset < seg.file_offset + seg.file_size]
    if len(linked) != 1:
        raise ReplayError("caller offset does not have one executable ELF load segment")
    return linked[0]


def mapped_address(address: int, mappings: bytes, process: Process, sites: SiteMap) -> int:
    """Find the live instruction corresponding to one linked executable address."""
    offsets = [seg.file_offset + address - seg.virtual_address for seg in sites.segments
               if seg.virtual_address <= address < seg.virtual_address + seg.file_size]
    if len(offsets) != 1:
        raise ReplayError("Q39 breakpoint offset does not have one executable ELF segment")
    (offset,) = offsets
    candidates = [start + offset - base for start, end, base in _executable_mappings(mappings, process)
                  if base <= offset < base + end - start]
    if len(candidates) != 1 or _link_address(candidates[0], mappings, process, sites) != address:
        raise ReplayError("Q39 breakpoint address does not have one matching executable mapping")
    return candidates[0]


def replay(capture: Capture, sites: SiteMap) -> Observation:
    """Decide the observed phase from a complete, bound and correlated capture."""
    if (not capture.expected or capture.expected != capture.before or capture.expected != capture.after
            or len({path for path, _ in capture.expected}) != len(capture.expected)
            or any(not path or not _SHA256.fullmatch(digest) for path, digest in capture.expected)):
        raise ReplayError("bound input bytes changed or have incomplete identities")
    process = capture.stopped
    if (capture.running != process or min(process.pid, process.start_ticks, process.inode) <= 0
            or not process.executable.startswith("/")):
        raise ReplayError("checker PID, start identity or executable changed")
    clock = capture.timing
    if not (0 <= clock.launch <= clock.notice <= clock.interrupt <= clock.collected
            and clock.interrupt - clock.notice >= _STOP_DELAY_NS
            and clock.interrupt - clock.launch <= _LAUNCH_CAP_NS
            and clock.collected - clock.interrupt <= _COLLECT_CAP_NS):
        raise ReplayError("capture timing does not satisfy the one-stop windows")

    notice = _notice(capture.console)
    frames = _stack(capture)
    callers = [index for index, frame in enumerate(frames) if frame.get("func") == DECLARATION]
    if len(callers) != 1:
        raise ReplayError("expected one live declaration caller")
    caller = callers[0]
    closure_symbols = {name: (start, end) for name, start, end in sites.closure_symbols}
    if not closure_symbols or len(closure_symbols) != len(sites.closure_symbols):
        raise ReplayError("the site map must bind distinct closure-conversion symbols")
    closure_active = False
    for frame in frames[:caller]:
        name = frame.get("func")
        if isinstance(name, str) and name in closure_symbols:
            start, end = closure_symbols[name]
            address = _link_address(_frame_pc(frame), capture.mappings, process, sites)
            if not start <= address < end:
                raise ReplayError("closure-conversion frame lies outside its bound symbol")
            closure_active = True
    if not closure_active:
        raise ReplayError("expected closure conversion below the declaration caller")

    caller_pc = _frame_pc(frames[caller])
    address = _link_address(caller_pc, capture.mappings, process, sites)
    matches = [phase for phase, pc in sites.caller_returns if pc == address]
    if not sites.notice_return < address < sites.declaration_end or len(matches) != 1:
        raise ReplayError("caller does not resolve after the notice PC to one known phase")
    return Observation(notice, process.pid, caller_pc, address, matches[0])


def _frame_pc(frame: dict[str, MiValue]) -> int:
    encoded_pc = frame.get("addr")
    if not isinstance(encoded_pc, str) or not _HEX.fullmatch(encoded_pc):
        raise ReplayError("missing or invalid stack frame PC")
    return int(encoded_pc, 16)

# SPDX-License-Identifier: Apache-2.0
"""Capture the bounded Q39 Parser stop using the qualified parent debugger.

The [observation predicate](../../docs/implementation/contracts/contained-checker-observation.md#one-stopped-parser-observation)
defines the launch, stop, collection and cleanup bounds.
"""

import base64
import errno
import json
import os
import platform
import select
import selectors
import signal
import subprocess
import sys
import time
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from vos.q39_parser_inputs import ContinuationLedger, ParserInvocation, PreparedObservation
from vos.q39_parser_observation import (
    TARGET_NOTICE,
    Capture,
    Command,
    Observation,
    Process,
    ReplayError,
    Timing,
    _fields,
    mapped_address,
)
from vos.q39_parser_static import ArgumentStaticEvidence, FileBinding, StaticEvidence
from vos.q39_parser_timed_capture import (
    RawArgumentStop,
    Reply,
    StoppedInferior,
    StopRequest,
    collect_stop,
    read_stop,
    replay_stops,
)
from vos.q39_parser_timing import (
    _ARMED_NS,
    _MAX_ARMED_STOPS,
    _TIMER_NS,
    ArgumentTiming,
    Stop,
)

_NOTICE = TARGET_NOTICE.encode("ascii")
_DELAY = 100_000_000
_OUTPUT_CAP = 16 * 1024 * 1024


def _bound_breakpoint(result: bytes, address: int, group: str) -> None:
    _, comma, raw = result.partition(b",")
    binding = _fields(raw.decode()).get("bkpt") if comma else None
    recorded = binding.get("addr") if isinstance(binding, dict) else None
    if (not isinstance(binding, dict) or binding.get("type") != "breakpoint"
            or binding.get("enabled") != "y" or binding.get("thread-groups") != group
            or binding.get("original-location") != f"*{address:#x}"
            or not isinstance(recorded, str) or not recorded.startswith("0x")
            or recorded[2:].lstrip("0") != f"{address:x}"):
        raise ReplayError("Q39 breakpoint did not bind the verified instruction address and inferior")


def _limit_child() -> None:
    if sys.platform != "linux":
        raise OSError("Q39 debugger limits require Linux")
    import resource

    for kind, maximum in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_AS, 512 * 1024 * 1024),
                          (resource.RLIMIT_FSIZE, _OUTPUT_CAP), (resource.RLIMIT_CPU, 90)):
        resource.setrlimit(kind, (maximum, maximum))


def _json(value: object) -> bytes:
    return (json.dumps(value, default=str, indent=2, sort_keys=True) + "\n").encode()


@dataclass(frozen=True)
class CaptureResult:
    observation: Observation | None
    failure: str | None


@dataclass(frozen=True)
class _Stop:
    timing: Timing
    running: Process
    stopped: Process
    console_bytes: int
    mappings: bytes


@dataclass
class _ArgumentTimer:
    selected: tuple[int, int] | None = None
    due: int | None = None
    spent: bool = False

    def update(self, stop: Stop) -> None:
        frame = stop.argument
        if frame is None:
            if self.selected is not None and stop.activation_anchor == self.selected:
                self.spent = True
                self.due = None
            return
        if self.selected is None:
            self.selected = frame.activation_anchor
        if self.spent or self.selected != frame.activation_anchor:
            return
        self.due = (stop.resumed_at_ns + _TIMER_NS if stop.site in ("arm", "entry")
                    and stop.resumed_at_ns is not None else None)
        self.spent = stop.site == "timer"


class _Session:
    def __init__(self, invocation: ParserInvocation) -> None:
        self.invocation = invocation
        self.debugger: subprocess.Popen[bytes] | None = None
        self.selector = selectors.DefaultSelector()
        self.pending = dict.fromkeys(("mi", "console", "stderr"), b"")
        self.mi: list[bytes] = []
        self.stops: list[tuple[int, bytes]] = []
        self.commands: list[Command] = []
        self.output = 0
        self.output_limit_hit = False
        self.pid = 0
        self.pidfd: int | None = None
        self.group = ""
        self.master: int | None = None
        self.slave: int | None = None
        self.notice: int | None = None
        self.running: Process | None = None
        self.stopped = False
        self.monitor_notice = True
        self.argument_breakpoints = False

    def _save(self, name: str, data: bytes) -> None:
        room = _OUTPUT_CAP - self.output
        with (self.invocation.cwd / name).open("ab") as output:
            output.write(data[:room])
        self.output += min(len(data), room)
        if len(data) > room:
            self.output_limit_hit = True
            raise ReplayError("Q39 capture exceeded its total output limit")

    def _child_descriptor(self, pid: int) -> int:
        if sys.platform != "linux" or pid <= 0 or self.debugger is None:
            raise ReplayError("expected a child of the Q39 debugger")
        descriptor = os.pidfd_open(pid)
        try:
            parent = int(self._proc_stat(pid)[1])
        except BaseException:
            os.close(descriptor)
            raise
        if parent != self.debugger.pid:
            os.close(descriptor)
            raise ReplayError("GDB did not create the named inferior")
        return descriptor

    def _own(self, pid: int) -> None:
        if self.pidfd is not None:
            raise ReplayError("expected one owned Q39 inferior")
        descriptor = self._child_descriptor(pid)
        self.pid, self.pidfd = pid, descriptor

    @staticmethod
    def _proc_stat(pid: int) -> list[str]:
        return (Path("/proc") / str(pid) / "stat").read_text().rpartition(")")[2].split()

    def _identity(self) -> Process:
        if sys.platform != "linux":
            raise OSError("Q39 inferior identity requires Linux")
        proc = Path("/proc") / str(self.pid)
        start = int(self._proc_stat(self.pid)[19])
        expected = Path(self.invocation.checker[0])
        exe = proc / "exe"
        info = exe.stat()
        original = expected.stat()
        argv = (proc / "cmdline").read_bytes().split(b"\0")
        env = (proc / "environ").read_bytes().split(b"\0")
        if (exe.resolve(strict=True) != expected
                or (info.st_dev, info.st_ino) != (original.st_dev, original.st_ino)
                or argv != [*(os.fsencode(arg) for arg in self.invocation.checker), b""]
                or sorted(env) != [b"", *(f"{key}={value}".encode()
                                           for key, value in self.invocation.inferior_environment)]
                or int(self._proc_stat(self.pid)[19]) != start):
            raise ReplayError("Q39 inferior executable, invocation or start identity changed")
        return Process(self.pid, start, expected.as_posix(), (os.major(info.st_dev), os.minor(info.st_dev)),
                       info.st_ino)

    def _pump(self, seconds: float) -> bool:
        ready = self.selector.select(seconds)
        for key, _ in ready:
            name = key.data
            try:
                data = os.read(key.fd, min(65536, _OUTPUT_CAP - self.output + 1))
            except BlockingIOError:
                continue
            except OSError as error:
                if name != "console" or error.errno != errno.EIO:
                    raise
                data = b""
            if not data:
                self.selector.unregister(key.fd)
                continue
            self._save(f"{name}.log", data)
            if name == "stderr":
                continue
            lines = (self.pending[name] + data).split(b"\n")
            self.pending[name] = lines.pop()
            if name == "mi":
                self.mi.extend(lines)
                for line in lines:
                    if line.startswith(b"*stopped,"):
                        self.stops.append((time.monotonic_ns(), line))
                    if line.startswith(b"=thread-group-started,"):
                        record = _fields(line.split(b",", 1)[1].decode())
                        self._own(int(str(record["pid"])))
                        self.group = str(record["id"])
            for line in lines if name == "console" and self.monitor_notice else ():
                if line.strip() == _NOTICE:
                    if self.notice is not None or self.pidfd is None:
                        raise ReplayError("Q39 target notice is duplicated or has no owned inferior")
                    self.notice = time.monotonic_ns()
                    self.running = self._identity()
        return bool(ready)

    def _send(self, text: str) -> Command:
        process = self.debugger
        if process is None or process.stdin is None:
            raise ReplayError("Q39 debugger is unavailable")
        item = Command(time.monotonic_ns(), len(self.commands) + 1, text)
        self._save("commands.jsonl", (json.dumps(asdict(item)) + "\n").encode())
        process.stdin.write(f"{item.token}{text}\n".encode())
        process.stdin.flush()
        self.commands.append(item)
        return item

    def _wait(self, deadline: float, prefix: bytes) -> bytes:
        while True:
            match = next((line for line in self.mi if line.startswith(prefix)), None)
            if match is not None:
                return match
            if self.debugger is None or self.debugger.poll() is not None:
                raise ReplayError("Q39 debugger exited before the requested record")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ReplayError("Q39 debugger or inferior exceeded its wall window")
            self._pump(remaining)

    def _answer(self, deadline: float, item: Command, kind: bytes = b"done") -> bytes:
        result = self._wait(deadline, f"{item.token}^".encode())
        if result.split(b"^", 1)[1].split(b",", 1)[0] != kind:
            raise ReplayError(f"Q39 debugger refused {item.text}: {result!r}")
        return result

    def _launch_at_notice(self, seconds: float, *, timed: bool = False) -> tuple[Command, Command, bytes]:
        if sys.platform != "linux" or platform.machine() != "aarch64":
            raise ReplayError("Q39 capture requires the qualified native AArch64 debugger tuple")
        import tty

        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        self.debugger = subprocess.Popen(self.invocation.debugger, cwd=self.invocation.cwd,
                                         env=dict(self.invocation.debugger_environment),
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, start_new_session=True,
                                         preexec_fn=_limit_child)  # noqa: PLW1509 (single-threaded controller)
        if self.debugger.stdout is None or self.debugger.stderr is None:
            raise ReplayError("Q39 debugger pipes are unavailable")
        for name, fd in (("mi", self.debugger.stdout.fileno()), ("stderr", self.debugger.stderr.fileno()),
                         ("console", self.master)):
            os.set_blocking(fd, False)
            self.selector.register(fd, selectors.EVENT_READ, name)
        setup = time.monotonic() + 5
        checker, *args = self.invocation.checker
        for option in ("-gdb-set mi-async on", "-gdb-set confirm off",
                       '-interpreter-exec console "handle SIGTERM nostop noprint pass"',
                       f"-inferior-tty-set {json.dumps(os.ttyname(self.slave))}",
                       f"-file-exec-and-symbols {json.dumps(checker)}",
                       "-exec-arguments " + " ".join(json.dumps(arg) for arg in args)):
            self._answer(setup, self._send(option))
        asynchronous = self._answer(setup, self._send("-gdb-show mi-async"))
        if _fields(asynchronous.split(b",", 1)[1].decode()).get("value") != "on":
            raise ReplayError("Q39 debugger does not report asynchronous execution")
        launch = self._send("-exec-run")
        deadline = launch.time / 1e9 + seconds
        self._answer(deadline, launch, b"running")
        while self.notice is None or time.monotonic_ns() < self.notice + _DELAY:
            if any(line.startswith(b"*stopped,") for line in self.mi):
                raise ReplayError("Q39 inferior stopped before the requested interrupt")
            ready = deadline if self.notice is None else min(deadline, (self.notice + _DELAY) / 1e9)
            remaining = ready - time.monotonic()
            if remaining > 0:
                self._pump(remaining)
            if time.monotonic() >= deadline or self.debugger.poll() is not None:
                raise ReplayError("Q39 inferior failed to reach the requested notice in its launch window")
        if self.running is None or self.notice is None:
            raise ReplayError("Q39 notice did not bind the running inferior")
        if any(line.startswith(b"*stopped,") for line in self.mi):
            raise ReplayError("Q39 inferior stopped before the requested interrupt")
        interrupt = self._send("-exec-interrupt --all")
        collect = interrupt.time / 1e9 + 5
        if timed:
            collect = min(collect, deadline)
        self._answer(collect, interrupt)
        stopped = self._wait(collect, b"*stopped,")
        return launch, interrupt, stopped

    def capture(self) -> _Stop:
        launch, interrupt, stopped = self._launch_at_notice(90)
        collect = interrupt.time / 1e9 + 5
        thread, identity, maps, _ = self._stopped_identity(stopped)
        stop = _fields(stopped.split(b",", 1)[1].decode())
        if stop.get("reason") != "signal-received" or stop.get("signal-name") != "SIGINT":
            raise ReplayError("Q39 one-stop observation expected the requested SIGINT")
        self._save("inferior.maps", maps)
        self._answer(collect, self._send(f"-stack-list-frames --thread {thread}"))
        while self._pump(0) and time.monotonic() < collect:
            pass
        collected = time.monotonic_ns()
        if collected > collect * 1e9:
            raise ReplayError("Q39 stack and console collection exceeded its wall window")
        if self.running is None or self.notice is None:
            raise ReplayError("Q39 stop lost its running inferior identity")
        console_bytes = (self.invocation.cwd / "console.log").stat().st_size
        return _Stop(Timing(launch.time, self.notice, interrupt.time, collected), self.running, identity,
                     console_bytes, maps)

    def _stopped_identity(self, stopped: bytes) -> tuple[str, Process, bytes, bytes]:
        if self.debugger is None or self.running is None:
            raise ReplayError("Q39 has no owned inferior for the all-stop")
        stop = _fields(stopped.split(b",", 1)[1].decode())
        thread = stop.get("thread-id")
        created = [_fields(line.split(b",", 1)[1].decode()) for line in self.mi
                   if line.startswith(b"=thread-created,")]
        if (not isinstance(thread, str) or not thread.isdecimal() or stop.get("stopped-threads") != "all"
                or created != [{"id": thread, "group-id": self.group}]):
            raise ReplayError("Q39 stopped event does not bind the sole owned MI thread")
        self.stopped = True
        proc = Path("/proc") / str(self.pid)
        tracer = f"TracerPid:\t{self.debugger.pid}"
        clock = (proc / "stat").read_bytes()
        if (not clock.rpartition(b") ")[2].startswith(b"t ")
                or tracer not in (proc / "status").read_text().splitlines()
                or [task.name for task in (proc / "task").iterdir()] != [str(self.pid)]):
            raise ReplayError("Q39 procfs does not bind one traced and stopped native task")
        identity = self._identity()
        if identity != self.running:
            raise ReplayError("Q39 process identity changed through the interrupt")
        return thread, identity, (proc / "maps").read_bytes(), clock

    def read_argument_stop(self, stopped: bytes, *, request: StopRequest, stop_time_ns: int,
                           deadline: float, argument: ArgumentStaticEvidence,
                           static: StaticEvidence) -> RawArgumentStop:
        """Collect a timed argument observation from an already-owned all-stop."""
        _, identity, maps, clock = self._stopped_identity(stopped)
        inferior = StoppedInferior(request, stop_time_ns, None, stopped, maps, clock)

        def read(command: str) -> Reply:
            if time.monotonic() >= deadline:
                raise ReplayError("Q39 argument reads exceeded the stopped collection window")
            issued = self._send(command)
            return Reply(issued, self._answer(deadline, issued))

        return collect_stop(inferior, read, layout=argument.layout, sites=argument.sites,
                            process=identity, phase=static.sites)

    def _arm_arguments(self, raw: RawArgumentStop, *, argument: ArgumentStaticEvidence, static: StaticEvidence,
                       process: Process, checker: FileBinding, deadline: float) -> None:
        mappings = raw.inferior.mappings
        thread = _fields(raw.inferior.event.removeprefix(b"*stopped,").decode())["thread-id"]
        elf = checker.path.read_bytes()
        checker.verify(elf)
        for address in (argument.sites.application_entry, argument.sites.comparison_call,
                        argument.sites.comparison_return):
            mapped = mapped_address(address, mappings, process, static.sites)
            (segment,) = (item for item in static.sites.segments if
                          item.virtual_address <= address <= item.virtual_address + item.file_size - 4)
            offset = segment.file_offset + address - segment.virtual_address
            expected = str(int.from_bytes(elf[offset:offset + 4], "little"))
            command = (f'-data-evaluate-expression --thread {thread} --frame 0 '
                       f'"*(unsigned int *) {mapped:#x}"')
            value = self._answer(deadline, self._send(command))
            if _fields(value.split(b",", 1)[1].decode()).get("value") != expected:
                raise ReplayError("Q39 mapped instruction bytes disagree with the selected ELF")
            self.argument_breakpoints = True
            result = self._answer(deadline, self._send(f"-break-insert *{mapped:#x}"))
            _bound_breakpoint(result, mapped, self.group)

    def _next_timed_stop(self, index: int, end: int, due: int | None) -> tuple[StopRequest, int, bytes] | None:
        request: StopRequest = "breakpoint"
        while index == len(self.stops):
            now = time.monotonic_ns()
            if now >= end:
                return None
            if self.debugger is None or self.debugger.poll() is not None:
                raise ReplayError("Q39 debugger exited during the armed window")
            if due is not None and now >= due:
                interrupt = self._send("-exec-interrupt --all")
                self._answer(end / 1e9, interrupt)
                request = "timer"
                due = None
                continue
            self._pump((min(end, due) - now if due is not None else end - now) / 1e9)
        if len(self.stops) != index + 1:
            raise ReplayError("Q39 expected one all-stop after resuming")
        instant, event = self.stops[index]
        return (request, instant, event) if instant <= end else None

    def capture_arguments(self, argument: ArgumentStaticEvidence, static: StaticEvidence, checker: FileBinding,
                          *, launch_seconds: float = 90) -> ArgumentTiming:
        """Collect one bounded armed interval using live stops from the owned inferior."""
        if sys.platform != "linux" or not 0 < launch_seconds <= 90:
            raise ReplayError("Q39 argument capture requires Linux and a bounded launch window")
        launch, _, event = self._launch_at_notice(launch_seconds, timed=True)
        process = self.running
        if process is None or len(self.stops) != 1:
            raise ReplayError("Q39 arming needs the one owned initial stop")
        arming, _ = self.stops[0]
        end = arming + _ARMED_NS
        if launch_seconds < 90:
            end = min(end, launch.time + int(launch_seconds * 1e9))
        hertz = os.sysconf("SC_CLK_TCK")
        self._save("argument-clock.json", _json({"hertz": hertz, "launched_at_ns": launch.time,
                                               "armed_until_ns": end, "process": asdict(process)}))
        records: list[RawArgumentStop] = []
        timer = _ArgumentTimer()
        request: StopRequest = "arm"
        instant = arming

        def encode_bytes(value: object) -> str:
            if not isinstance(value, bytes):
                raise TypeError("expected raw bytes in Q39 argument readings")
            return base64.b64encode(value).decode("ascii")

        def verdict() -> ArgumentTiming:
            console = (self.invocation.cwd / "console.log").read_bytes()
            return replay_stops(tuple(records), console=console, layout=argument.layout, sites=argument.sites,
                                process=process, phase=static.sites, hertz=hertz, launched_at_ns=launch.time)

        while True:
            if request != "arm" and _fields(event.removeprefix(b"*stopped,").decode()).get("reason") == "exited-normally":
                return verdict()
            raw = self.read_argument_stop(event, request=request, stop_time_ns=instant, deadline=end / 1e9,
                                          argument=argument, static=static)
            records.append(raw)
            try:
                result = verdict()
                if result.outcome != "unresolved" or len(records) == _MAX_ARMED_STOPS:
                    return result
                if request == "arm":
                    self._arm_arguments(raw, argument=argument, static=static, process=process,
                                        checker=checker, deadline=end / 1e9)
                if time.monotonic_ns() >= end:
                    return result
                resume = self._send("-exec-continue")
                records[-1] = replace(raw, inferior=replace(raw.inferior, resumed_at_ns=resume.time))
                timer.update(read_stop(records[-1], layout=argument.layout, sites=argument.sites,
                                       process=process, phase=static.sites))
                self.stopped = False
                self._answer(end / 1e9, resume, b"running")
            finally:
                self._save("argument-stops.jsonl", (json.dumps(asdict(records[-1]), default=encode_bytes) + "\n").encode())
            stopped = self._next_timed_stop(len(records), end, timer.due)
            if stopped is None:
                return verdict()
            request, instant, event = stopped

    def cleanup(self) -> dict[str, object]:
        if sys.platform != "linux" or self.debugger is None:
            return {"debugger_exit": None, "inferior_pid": None, "terminal": []}
        self.monitor_notice = False
        process = self.debugger
        start = time.monotonic()
        grace, deadline = start + 1, start + 2
        forced: list[int] = []
        recovered: dict[int, int] = {}
        issues: list[str] = []
        try:
            if process.poll() is None:
                children = Path(f"/proc/{process.pid}/task/{process.pid}/children")
                try:
                    for raw_pid in children.read_text().split():
                        pid = int(raw_pid)
                        if pid != self.pid:
                            recovered[pid] = self._child_descriptor(pid)
                except (OSError, ValueError) as error:
                    issues.append(f"could not recover debugger child ownership: {error}")
            owned = {**recovered, **({self.pid: self.pidfd} if self.pidfd is not None else {})}
            try:
                if process.poll() is None and owned:
                    if self.stopped:
                        if self.argument_breakpoints:
                            self._answer(grace, self._send("-break-delete"))
                        self._answer(grace, self._send("-exec-continue"), b"running")
                    for descriptor in owned.values():
                        with suppress(ProcessLookupError):
                            signal.pidfd_send_signal(descriptor, signal.SIGTERM)
                    while (not self._terminal() and process.poll() is None
                           and (remaining := grace - time.monotonic()) > 0):
                        self._pump(remaining)
                if process.poll() is None and time.monotonic() < grace:
                    self._answer(grace, self._send("-gdb-exit"), b"exit")
                    process.wait(timeout=max(0, grace - time.monotonic()))
            except (OSError, ReplayError, subprocess.TimeoutExpired) as error:
                issues.append(f"graceful debugger cleanup: {error}")
            for pid, descriptor in owned.items():
                if not select.select([descriptor], [], [], 0)[0]:
                    with suppress(ProcessLookupError):
                        signal.pidfd_send_signal(descriptor, signal.SIGKILL)
                        forced.append(pid)
            if process.poll() is None:
                with suppress(ProcessLookupError):
                    process.kill()
                    forced.append(process.pid)
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=max(0, deadline - time.monotonic()))
            try:
                while time.monotonic() < deadline and self._pump(0):
                    pass
            except (OSError, ReplayError) as error:
                issues.append(f"trailing debugger output: {error}")
            remaining_pids = [pid for pid in owned if (Path("/proc") / str(pid)).exists()]
            while remaining_pids and time.monotonic() < deadline:
                time.sleep(min(0.005, max(0, deadline - time.monotonic())))
                remaining_pids = [pid for pid in remaining_pids if (Path("/proc") / str(pid)).exists()]
            return {"debugger_exit": process.returncode, "inferior_pid": self.pid or None,
                    "terminal": self._terminal(), "reaped": self.pid in owned and self.pid not in remaining_pids,
                    "recovered_children": sorted(recovered), "remaining_children": remaining_pids,
                    "forced": forced, "issues": issues, "within_deadline": time.monotonic() <= deadline,
                    "output_limit_hit": self.output_limit_hit}
        finally:
            for descriptor in recovered.values():
                os.close(descriptor)

    def _terminal(self) -> list[dict[str, str | None]]:
        observations: list[dict[str, str | None]] = []
        for line in self.mi:
            if line.startswith(b"*stopped,") and b'reason="exited' in line:
                try:
                    record = _fields(line.split(b",", 1)[1].decode())
                except (UnicodeDecodeError, ReplayError):
                    observations.append({"reason": "unreadable", "signal": None})
                    continue
                reason, sig = record.get("reason"), record.get("signal-name")
                if isinstance(reason, str) and reason in ("exited", "exited-normally", "exited-signalled"):
                    observations.append({"reason": reason, "signal": sig if isinstance(sig, str) else None})
        return observations

    def close(self) -> None:
        self.selector.close()
        for fd in (self.master, self.slave, self.pidfd):
            if fd is not None:
                os.close(fd)
        if self.debugger is not None:
            for stream in (self.debugger.stdin, self.debugger.stdout, self.debugger.stderr):
                if stream is not None:
                    stream.close()


def observe(prepared: PreparedObservation, *, checkout: Path, revision: str, owner: str,
            lane_root: Path, cwd: Path, driver: tuple[FileBinding, ...]) -> CaptureResult:
    """Run one committed continuation and preserve its independent replay inputs."""
    ledger: ContinuationLedger = prepared.continuation(checkout=checkout, revision=revision, owner=owner,
                                                       lane_root=lane_root, cwd=cwd, driver=driver)
    this_file = checkout / "tools/vos/q39_parser_capture.py"
    if this_file not in {binding.path for binding in driver}:
        raise ReplayError("Q39 capture controller must be included among the committed inputs")
    prepared.recheck()
    cwd.mkdir(parents=True)
    (cwd / "continuation.json").write_bytes(_json(asdict(ledger)))
    for name in ("mi.log", "console.log", "stderr.log", "commands.jsonl"):
        (cwd / name).touch(exist_ok=False)
    for name, data in (("disassembly.log", prepared.static.disassembly), ("symbols.log", prepared.static.symbols),
                       ("source-lines.log", prepared.static.source_lines)):
        (cwd / name).write_bytes(data)
    session = _Session(ledger.invocation)
    collected = None
    failure = None
    observation = None
    cleanup: dict[str, object] = {}
    try:
        collected = session.capture()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        failure = str(error)
    finally:
        try:
            cleanup = session.cleanup()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failure = f"{failure or 'capture'}. Cleanup failed: {error}"
        finally:
            session.close()
            (cwd / "cleanup.json").write_bytes(_json(cleanup))
    try:
        after = prepared.recheck()
        (cwd / "post-inputs.json").write_bytes(_json({"unchanged": True, "count": len(after)}))
        if collected is not None and failure is None:
            timing, running, stopped = collected.timing, collected.running, collected.stopped
            (cwd / "stop.json").write_bytes(_json({"timing": asdict(timing), "running": asdict(running),
                                                   "stopped": asdict(stopped),
                                                   "console_bytes": collected.console_bytes}))
            if (cleanup.get("debugger_exit") != 0 or cleanup.get("inferior_pid") != stopped.pid
                    or cleanup.get("terminal") != [{"reason": "exited-signalled", "signal": "SIGTERM"}]
                    or cleanup.get("reaped") is not True or cleanup.get("within_deadline") is not True
                    or cleanup.get("output_limit_hit") is not False
                    or any(cleanup.get(name) != [] for name in ("recovered_children", "remaining_children",
                                                               "forced", "issues"))):
                raise ReplayError("Q39 owned-process cleanup did not preserve a normal debugger exit")
            start = time.monotonic()
            with (cwd / "console.log").open("rb") as console:
                capture = Capture(console.read(collected.console_bytes), (cwd / "mi.log").read_bytes(),
                                  collected.mappings, running, stopped, timing, tuple(session.commands),
                                  ledger.expected, prepared.before, after)
            candidate = prepared.classify_verified(capture, after)
            if time.monotonic() - start > 10:
                raise ReplayError("Q39 replay exceeded its ten-second window")
            observation = candidate
    except (OSError, ValueError) as error:
        failure = f"{failure}. {error}" if failure is not None else str(error)
    result = CaptureResult(observation, failure)
    (cwd / "verdict.json").write_bytes(_json({**asdict(result), "supports_hypothesis": (
        observation.supports_hypothesis if observation is not None else None)}))
    return result

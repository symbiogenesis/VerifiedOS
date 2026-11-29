# SPDX-License-Identifier: Apache-2.0
"""Capture the bounded Q39 Parser stop using the qualified parent debugger.

The [observation predicate](../../docs/implementation/contracts/contained-checker-observation.md#one-stopped-parser-observation)
defines the launch, stop, collection and cleanup bounds.
"""

import errno
import json
import os
import platform
import selectors
import signal
import subprocess
import sys
import time
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path

from vos.q39_parser_inputs import ContinuationLedger, ParserInvocation, PreparedObservation
from vos.q39_parser_observation import (
    TARGET,
    Capture,
    Command,
    Observation,
    Process,
    ReplayError,
    Timing,
    _fields,
)
from vos.q39_parser_static import FileBinding

_NOTICE = f"checking cst: {TARGET}".encode()
_DELAY = 100_000_000
_OUTPUT_CAP = 16 * 1024 * 1024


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


class _Session:
    def __init__(self, invocation: ParserInvocation) -> None:
        self.invocation = invocation
        self.debugger: subprocess.Popen[bytes] | None = None
        self.selector = selectors.DefaultSelector()
        self.pending = dict.fromkeys(("mi", "console", "stderr"), b"")
        self.mi: list[bytes] = []
        self.commands: list[Command] = []
        self.output = 0
        self.pid = 0
        self.pidfd: int | None = None
        self.group = ""
        self.master: int | None = None
        self.slave: int | None = None
        self.notice: int | None = None
        self.running: Process | None = None
        self.stopped = False
        self.monitor_notice = True

    def _save(self, name: str, data: bytes) -> None:
        room = _OUTPUT_CAP - self.output
        with (self.invocation.cwd / name).open("ab") as output:
            output.write(data[:room])
        self.output += min(len(data), room)
        if len(data) > room:
            raise ReplayError("Q39 capture exceeded its total output limit")

    def _own(self, pid: int) -> None:
        if sys.platform != "linux" or pid <= 0 or self.pidfd is not None or self.debugger is None:
            raise ReplayError("expected one owned Q39 inferior")
        descriptor = os.pidfd_open(pid)
        try:
            parent = int(self._proc_stat(pid)[1])
        except BaseException:
            os.close(descriptor)
            raise
        if parent != self.debugger.pid:
            os.close(descriptor)
            raise ReplayError("GDB did not create the named inferior")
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

    def capture(self) -> _Stop:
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
        deadline = launch.time / 1e9 + 90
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
        self._answer(collect, interrupt)
        stopped = self._wait(collect, b"*stopped,")
        stop = _fields(stopped.split(b",", 1)[1].decode())
        thread = str(stop.get("thread-id"))
        created = [_fields(line.split(b",", 1)[1].decode()) for line in self.mi
                   if line.startswith(b"=thread-created,")]
        if (not thread.isdecimal() or stop.get("reason") != "signal-received"
                or stop.get("signal-name") != "SIGINT" or stop.get("stopped-threads") != "all"
                or created != [{"id": thread, "group-id": self.group}]):
            raise ReplayError("Q39 stopped event does not bind the sole owned MI thread")
        self.stopped = True
        proc = Path("/proc") / str(self.pid)
        tracer = f"TracerPid:\t{self.debugger.pid}"
        if (self._proc_stat(self.pid)[0] != "t" or tracer not in (proc / "status").read_text().splitlines()
                or [task.name for task in (proc / "task").iterdir()] != [str(self.pid)]):
            raise ReplayError("Q39 procfs does not bind one traced and stopped native task")
        identity = self._identity()
        if identity != self.running:
            raise ReplayError("Q39 process identity changed through the interrupt")
        maps = (proc / "maps").read_bytes()
        self._save("inferior.maps", maps)
        self._answer(collect, self._send(f"-stack-list-frames --thread {thread} 0 127"))
        while self._pump(0) and time.monotonic() < collect:
            pass
        collected = time.monotonic_ns()
        if collected > collect * 1e9:
            raise ReplayError("Q39 stack and console collection exceeded its wall window")
        console_bytes = (self.invocation.cwd / "console.log").stat().st_size
        return _Stop(Timing(launch.time, self.notice, interrupt.time, collected), self.running, identity,
                     console_bytes, maps)

    def cleanup(self) -> dict[str, object]:
        if sys.platform != "linux" or self.debugger is None:
            return {"debugger_exit": None, "reaped": False, "forced": []}
        self.monitor_notice = False
        process = self.debugger
        start = time.monotonic()
        forced: list[int] = []
        if self.pidfd is None and process.poll() is None:
            children = Path(f"/proc/{process.pid}/task/{process.pid}/children")
            with suppress(FileNotFoundError, ProcessLookupError):
                child_ids = children.read_text().split()
                if len(child_ids) == 1:
                    self._own(int(child_ids[0]))
        with suppress(OSError, ReplayError):
            if process.poll() is None and self.pidfd is not None:
                if self.stopped:
                    self._answer(start + 1, self._send("-exec-continue"), b"running")
                signal.pidfd_send_signal(self.pidfd, signal.SIGTERM)
                while not any(line.startswith(b"*stopped,") and b'reason="exited' in line for line in self.mi):
                    remaining = start + 1 - time.monotonic()
                    if remaining <= 0 or process.poll() is not None:
                        break
                    self._pump(remaining)
            if process.poll() is None:
                self._answer(start + 1, self._send("-gdb-exit"), b"exit")
                process.wait(timeout=max(0, start + 1 - time.monotonic()))
        if process.poll() is None:
            process.kill()
            forced.append(process.pid)
        if self.pidfd is not None and (Path("/proc") / str(self.pid)).exists():
            with suppress(ProcessLookupError):
                signal.pidfd_send_signal(self.pidfd, signal.SIGKILL)
                forced.append(self.pid)
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=max(0, start + 2 - time.monotonic()))
        proc = Path("/proc") / str(self.pid)
        while self.pid and proc.exists() and time.monotonic() < start + 2:
            time.sleep(0.005)
        return {"debugger_exit": process.returncode, "reaped": bool(self.pid) and not proc.exists(),
                "forced": forced}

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
            if cleanup != {"debugger_exit": 0, "reaped": True, "forced": []}:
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
    (cwd / "verdict.json").write_bytes(_json(asdict(result)))
    return result

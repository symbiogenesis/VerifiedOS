# SPDX-License-Identifier: Apache-2.0
"""Focused controls for the sealed Parser observation input boundary."""

import gzip
import hashlib
import io
import json
import subprocess
import tarfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.harness import Case, ensure
from vos import q39_parser_inputs as inputs
from vos.q39_parser_observation import Capture, Process, ReplayError, SiteMap, Timing
from vos.q39_parser_static import FileBinding, StaticEvidence


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _write(path: Path, raw: bytes) -> FileBinding:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return FileBinding(path, _hash(raw))


def _json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True).encode()


@contextmanager
def _fixture() -> Generator[tuple[inputs.InputSources, Path]]:
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        basis = root / "basis"
        parser = _write(basis / "compiler/Parser.vo", b"Parser")
        extra = _write(basis / "config", b"sealed only")
        lock = _write(basis / "switch.lock", b"locked")
        history = {parser.path.as_posix(): parser.sha256, inputs._HISTORICAL_LOCK: lock.sha256}
        for name in inputs._HELPERS:
            history[inputs._HISTORICAL_HELPER_DIR + name] = _hash(name.encode())
        seal = _write(basis / "compile-seal.json", _json({
            "schema": "verifiedos-clean-compile-seal/2",
            "kernel_options": ["-bytecode-compiler", "yes"],
            "lock": inputs._HISTORICAL_LOCK,
            "lock_sha256": lock.sha256,
            "population": {"compiler/Parser.vo": parser.sha256, "config": extra.sha256},
        }))
        history[seal.path.as_posix()] = seal.sha256
        historical_raw = _json(history)
        h_bind = _write(root / "history.gz", gzip.compress(historical_raw))
        operation = _write(root / "operation.json", _json({
            "binding_manifest_sha256": _hash(historical_raw), "source_revision": "1" * 40,
        }))
        git = _write(root / "git", b"git")
        phase_tool = _write(root / "gdb", b"debugger")
        phase = {phase_tool.path.as_posix(): phase_tool.sha256}
        members = {}
        for name, member in inputs._RETAINED_ROWS.items():
            members[member] = member.encode()
            phase[name] = _hash(members[member])
        phase.update({name: _hash(name.encode()) for name in inputs._UNEXPORTED_CONTROLS})
        members[inputs._PHASE_ROWS] = _json(phase)
        output = io.BytesIO()
        with tarfile.open(fileobj=output, mode="w:gz") as bundle:
            for name, raw in members.items():
                info = tarfile.TarInfo(name)
                info.size = len(raw)
                bundle.addfile(info, io.BytesIO(raw))
        archive = _write(root / "phase.tar.gz", output.getvalue())

        def read_helper(argv: list[str], **_options: object) -> subprocess.CompletedProcess[bytes]:
            ensure(argv[-1].startswith("1" * 40 + ":test/verifiedos-q39/"), "wrong Git blob source")
            return subprocess.CompletedProcess(argv, 0, argv[-1].split("/")[-1].encode())

        with patch.object(inputs, "_BASIS", basis), patch.object(inputs.subprocess, "run", side_effect=read_helper):
            yield inputs.InputSources(operation, h_bind, archive, root, git, ()), root


def _refused(action: Callable[[], object], message: str) -> None:
    try:
        action()
    except ReplayError as error:
        ensure(message in str(error), f"expected {message!r}, got {error}")
    else:
        raise AssertionError(f"bound input reader accepted {message!r}")


def _rehashes_the_union() -> None:
    with _fixture() as (sources, root):
        first = dict(sources.measure())
        ensure(first[(root / "basis/config").as_posix()] == _hash(b"sealed only"), str(first))
        ensure(first[(root / "gdb").as_posix()] == _hash(b"debugger"), str(first))
        for name in inputs._HELPERS:
            ensure(first[inputs._HISTORICAL_HELPER_DIR + name] == _hash(name.encode()), str(first))
        ensure(first == dict(sources.measure()), "re-reading identical bytes changed the ledger")


def _refuses_changed_native_inputs() -> None:
    for filename in ("basis/config", "basis/switch.lock", "basis/compiler/Parser.vo", "gdb"):
        with _fixture() as (sources, root):
            sources.measure()
            (root / filename).write_bytes(b"substituted")
            _refused(sources.measure, "input bytes changed")


def _refuses_substitute_archive_and_blobs() -> None:
    with _fixture() as (sources, root):
        wrong = replace(sources, phase_archive=replace(sources.phase_archive, sha256="0" * 64))
        _refused(wrong.measure, "input changed")
        with patch.object(inputs.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"forged")):
            _refused(sources.measure, "Git blob changed")
        conflicting = replace(sources, additional=(FileBinding(root / "gdb", "0" * 64),))
        _refused(conflicting.measure, "conflicting Q39 bindings")


def _refuses_stale_capture_readings() -> None:
    with _fixture() as (sources, _):
        ledger = sources.measure()
    checker = sources.git
    sites = SiteMap(0, 1, (), (), ())
    prepared = inputs.PreparedObservation(sources, ledger, checker, checker, checker,
                                          StaticEvidence(sites, b"", b"", b""))
    process = Process(1, 1, "/fixture/bin/checker", (1, 1), 1)
    capture = Capture(b"", b"", b"", process, process, Timing(0, 0, 0, 0), (),
                      ledger, ledger, ledger)
    with patch.object(inputs.PreparedObservation, "recheck", return_value=ledger):
        _refused(lambda: prepared.classify(replace(capture, expected=())), "recorded input readings")
        _refused(lambda: prepared.classify(replace(capture, before=())), "recorded input readings")
        _refused(lambda: prepared.classify(replace(capture, after=())), "recorded input readings")


def cases() -> list[Case]:
    return [
        Case("refuse any stale digest reading in the recorded capture", _refuses_stale_capture_readings),
        Case("rehash the retained manifests, seal and current native bindings", _rehashes_the_union),
        Case("refuse drift after initial validation", _refuses_changed_native_inputs),
        Case("refuse substituted archive, helper blob and conflicting identities", _refuses_substitute_archive_and_blobs),
    ]

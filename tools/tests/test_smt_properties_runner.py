# SPDX-License-Identifier: Apache-2.0
"""SMT property runner reuses verified emissions fail-closed and runs Z3 across all files."""

from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast
from unittest.mock import patch

from tests.harness import TOOLS, Case, ensure


class _RunnerModule(Protocol):
    subprocess: ModuleType
    shutil: ModuleType

    def main(self, argv: list[str] | None = None) -> int: ...


def _load_runner() -> _RunnerModule:
    path = TOOLS.parent / "model" / "model" / "run_smt_properties.py"
    spec = importlib.util.spec_from_file_location("run_smt_properties_under_test", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("_RunnerModule", module)


class _RunnerFixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.opam = root / "opam"
        self.bin_dir = self.opam / "bin"
        self.sail_share = self.opam / "share" / "sail"
        self.lib_dir = self.sail_share / "lib"
        self.plugin_dir = self.opam / "share" / "libsail" / "plugins"
        self.work_dir = root / "model"
        self.out_dir = root / "build"
        for directory in (self.bin_dir, self.lib_dir, self.plugin_dir, self.work_dir, self.out_dir):
            directory.mkdir(parents=True)

        self.sail_bin = self.bin_dir / "sail"
        self.z3_bin = self.bin_dir / "z3"
        self.sail_bin.write_bytes(b"fake sail binary")
        self.z3_bin.write_bytes(b"fake z3 binary")
        (self.lib_dir / "prelude.sail").write_text("val id : int -> int\n", encoding="utf-8")
        (self.plugin_dir / "c.cmxs").write_bytes(b"plugin")

        self.project = self.work_dir / "riscv.sail_project"
        self.config = self.work_dir / "config.json"
        self.source = self.work_dir / "prop.sail"
        self.project.write_text("prop.sail\n", encoding="utf-8")
        self.config.write_text("{}\n", encoding="utf-8")
        self.source.write_text("function p() -> bool = true\n", encoding="utf-8")

        self.stamp = self.out_dir / "smt_properties_rv64d.emit.json"
        self.out_prefix = self.out_dir / "model"
        self.memo = self.out_dir / "sail_smt_cache_properties"

        self.sail_calls = 0
        self.z3_calls: list[str] = []
        self.z3_answers: dict[str, tuple[int, str, str]] = {}
        self.lock = threading.Lock()
        self.in_flight = 0
        self.max_in_flight = 0
        self.on_sail: Callable[[], None] | None = None

    def argv(self) -> list[str]:
        return [
            "--sail", str(self.sail_bin),
            "--z3", str(self.z3_bin),
            "--stamp", str(self.stamp),
            "--out-prefix", str(self.out_prefix),
            "--work-dir", str(self.work_dir),
            "--project-file", str(self.project),
            "--config", str(self.config),
            "--",
            "--strict-var",
            "--memo-z3-path", str(self.memo),
            "--smt",
            "-o", str(self.out_prefix),
            "--config", str(self.config),
            "prop.sail",
        ]

    def run_subprocess(self, argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        exe = Path(argv[0])
        if exe == self.sail_bin:
            if argv[1:] == ["--dir"]:
                return subprocess.CompletedProcess(argv, 0, f"{self.sail_share}\n", "")
            with self.lock:
                self.sail_calls += 1
            for name in ("model_a.smt2", "model_b.smt2"):
                (self.out_dir / name).write_text(f"(check-sat) ; {name}\n", encoding="utf-8")
            if self.on_sail is not None:
                self.on_sail()
            return subprocess.CompletedProcess(argv, 0, "", "")
        if exe == self.z3_bin:
            smt_name = Path(argv[1]).name
            with self.lock:
                self.in_flight += 1
                self.max_in_flight = max(self.max_in_flight, self.in_flight)
                self.z3_calls.append(smt_name)
                rc, stdout, stderr = self.z3_answers.get(smt_name, (0, "unsat\n", ""))
            try:
                # Yield briefly so a two-file run actually overlaps worker threads.
                time.sleep(0.03)
            finally:
                with self.lock:
                    self.in_flight -= 1
            return subprocess.CompletedProcess(argv, rc, stdout, stderr)
        raise AssertionError(f"unexpected subprocess command: {argv}")


@contextmanager
def _clean_runner() -> Generator[tuple[_RunnerModule, _RunnerFixture]]:
    runner = _load_runner()
    env_clean = {
        k: v for k, v in os.environ.items()
        if k not in {"SAIL_NO_PLUGINS", "SAIL_PLUGIN_DIR", "SAIL_DIR", "DUNE_DIR_LOCATIONS"}
    }
    with tempfile.TemporaryDirectory(prefix="vos-smt-runner-") as tmp:
        fx = _RunnerFixture(Path(tmp))
        with (
            patch.dict(os.environ, env_clean, clear=True),
            patch.object(runner.subprocess, "run", side_effect=fx.run_subprocess),
            patch.object(runner.shutil, "which", return_value=None),
        ):
            yield runner, fx


def _run_quiet(runner: _RunnerModule, argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = runner.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _reuse_and_parallel_z3() -> None:
    with _clean_runner() as (runner, fx):
        rc, _, err = _run_quiet(runner, fx.argv())
        ensure(rc == 0 and err == "", f"first run should pass cleanly: rc={rc} err={err!r}")
        ensure(fx.sail_calls == 1, f"expected 1 Sail emit on cold run, got {fx.sail_calls}")
        ensure(sorted(fx.z3_calls) == ["model_a.smt2", "model_b.smt2"],
               f"expected Z3 on all emitted files, got {fx.z3_calls}")
        ensure(fx.stamp.is_file(), "successful emission should write stamp")

        fx.z3_calls.clear()
        rc, out, err = _run_quiet(runner, fx.argv())
        ensure(rc == 0 and err == "", f"cached run should pass: rc={rc} err={err!r}")
        ensure(fx.sail_calls == 1, f"second run should reuse .smt2 without calling Sail: {fx.sail_calls}")
        ensure("reusing 2 verified .smt2 file(s)" in out, f"expected reuse message, got {out!r}")
        ensure(sorted(fx.z3_calls) == ["model_a.smt2", "model_b.smt2"],
               f"Z3 must still run fresh on every cached invocation, got {fx.z3_calls}")


def _reemit_on_input_and_output_drift() -> None:
    with _clean_runner() as (runner, fx):
        rc, _, _ = _run_quiet(runner, fx.argv())
        ensure(rc == 0 and fx.sail_calls == 1, "initial run failed")

        # 1. Source edit with preserved mtime forces re-emission.
        st = fx.source.stat()
        fx.source.write_text("function p() -> bool = false\n", encoding="utf-8")
        os.utime(fx.source, ns=(st.st_atime_ns, st.st_mtime_ns))
        rc, _, _ = _run_quiet(runner, fx.argv())
        ensure(rc == 0 and fx.sail_calls == 2,
               "preserved-mtime source change must invalidate emission stamp")

        # 2. Tampering an emitted .smt2 file forces re-emission.
        smt_a = fx.out_dir / "model_a.smt2"
        smt_a.write_text("(assert false)\n", encoding="utf-8")
        rc, _, _ = _run_quiet(runner, fx.argv())
        ensure(rc == 0 and fx.sail_calls == 3, "tampered .smt2 file must force re-emission")

        # 3. Deleting an emitted .smt2 file forces re-emission.
        smt_a.unlink()
        rc, _, _ = _run_quiet(runner, fx.argv())
        ensure(rc == 0 and fx.sail_calls == 4, "missing .smt2 file must force re-emission")

        # 4. Unexpected extra .smt2 file forces re-emission and cleans up the stale file.
        extra = fx.out_dir / "model_stale.smt2"
        extra.write_text("(check-sat)\n", encoding="utf-8")
        rc, _, _ = _run_quiet(runner, fx.argv())
        ensure(rc == 0 and fx.sail_calls == 5 and not extra.exists(),
               "stale extra .smt2 file must trigger clean re-emission")


def _refuses_mid_emission_change_and_solver_failures() -> None:
    with _clean_runner() as (runner, fx):
        def mutate_source() -> None:
            fx.source.write_text("function p() -> bool = 1 == 2\n", encoding="utf-8")

        fx.on_sail = mutate_source
        rc, _, err = _run_quiet(runner, fx.argv())
        ensure(rc == 1 and "changed while emitting" in err and not fx.stamp.exists(),
               f"mid-emission input mutation must fail closed without a stamp: rc={rc} err={err!r}")

    for bad_name, answer in (
        ("sat", (0, "sat\n(model ...)\n", "")),
        ("unknown", (0, "unknown\n", "")),
        ("nonzero", (2, "unsat\n", "")),
        ("stderr", (0, "unsat\n", "warning: something went wrong\n")),
    ):
        with _clean_runner() as (runner, fx):
            fx.z3_answers["model_b.smt2"] = answer
            rc, _, err = _run_quiet(runner, fx.argv())
            ensure(rc == 1 and "FAIL model_b.smt2" in err,
                   f"Z3 failure case {bad_name} must exit 1: rc={rc} err={err!r}")


def cases() -> list[Case]:
    return [
        Case("reuses verified .smt2 emission and still runs Z3 across every file", _reuse_and_parallel_z3),
        Case("re-emits when inputs change with preserved mtime or .smt2 population drifts",
             _reemit_on_input_and_output_drift),
        Case("refuses mid-emission input drift and non-unsat/stderr Z3 results",
             _refuses_mid_emission_change_and_solver_failures),
    ]

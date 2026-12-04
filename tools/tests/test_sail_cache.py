# SPDX-License-Identifier: Apache-2.0
"""Content-addressed caching for Sail C++ and .smt2 emission stays fail-closed across trees."""

from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast
from unittest.mock import patch

from tests.harness import TOOLS, Case, ensure


class _CppRunner(Protocol):
    subprocess: ModuleType
    shutil: ModuleType

    def main(self, argv: list[str] | None = None) -> int: ...


class _SmtRunner(Protocol):
    subprocess: ModuleType
    shutil: ModuleType

    def main(self, argv: list[str] | None = None) -> int: ...


def _load_module(name: str, rel: str) -> object:
    path = TOOLS.parent / rel
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_quiet(mod: _CppRunner | _SmtRunner, argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = mod.main(argv)
    return rc, out.getvalue(), err.getvalue()


class _LaneTree:
    def __init__(self, root: Path, name: str, sail_bin: Path, sail_share: Path, z3_bin: Path) -> None:
        self.work_dir = root / "worktrees" / name / "model" / "model"
        self.build_dir = root / "builds" / name
        self.work_dir.mkdir(parents=True)
        self.build_dir.mkdir(parents=True)
        self.sail_bin = sail_bin
        self.sail_share = sail_share
        self.z3_bin = z3_bin
        self.project = self.work_dir / "riscv.sail_project"
        self.source = self.work_dir / "main.sail"
        self.config = self.build_dir / "config.json"
        self.project.write_text("main.sail\n", encoding="utf-8")
        self.source.write_text("function f() -> int = 1\n", encoding="utf-8")
        self.config.write_text('{"x": 1}\n', encoding="utf-8")
        self.out_prefix = self.build_dir / "sail_riscv_model"
        self.schema = self.build_dir / "sail_riscv_config_schema.json"
        self.memo = self.build_dir / "sail_smt_cache"
        self.stamp = self.build_dir / "smt.emit.json"
        self.smt_prefix = self.build_dir / "model"

    def cpp_argv(self, cache_dir: Path, *, loader: str = "loader-1") -> list[str]:
        return [
            "--sail", str(self.sail_bin),
            "--work-dir", str(self.work_dir),
            "--project-file", str(self.project),
            "--loader-identity", loader,
            "--out-prefix", str(self.out_prefix),
            "--schema", str(self.schema),
            "--cache-dir", str(cache_dir),
            "--",
            "--strict-var",
            "--memo-z3-path", str(self.memo),
            "-o", str(self.out_prefix),
            "--output-schema", str(self.schema),
            str(self.work_dir / "main.sail"),
        ]

    def smt_argv(self, cache_dir: Path) -> list[str]:
        return [
            "--sail", str(self.sail_bin),
            "--z3", str(self.z3_bin),
            "--stamp", str(self.stamp),
            "--out-prefix", str(self.smt_prefix),
            "--work-dir", str(self.work_dir),
            "--project-file", str(self.project),
            "--config", str(self.config),
            "--cache-dir", str(cache_dir),
            "--",
            "--strict-var",
            "--memo-z3-path", str(self.memo),
            "--smt",
            "-o", str(self.smt_prefix),
            "--config", str(self.config),
            "main.sail",
        ]


@contextmanager
def _fixture_pair() -> Generator[
    tuple[Path, Path, _LaneTree, _LaneTree, dict[str, int], list[Path], _CppRunner, _SmtRunner]
]:
    with tempfile.TemporaryDirectory(prefix="vos-sail-cache-") as td:
        root = Path(td)
        opam = root / "opam"
        bin_dir = opam / "bin"
        sail_share = opam / "share" / "sail"
        lib_dir = sail_share / "lib"
        plugin_dir = opam / "share" / "libsail" / "plugins"
        for d in (bin_dir, lib_dir, plugin_dir):
            d.mkdir(parents=True)
        sail_bin = bin_dir / "sail"
        z3_bin = bin_dir / "z3"
        sail_bin.write_bytes(b"sail")
        z3_bin.write_bytes(b"z3")
        (lib_dir / "core.sail").write_text("val id : int -> int\n", encoding="utf-8")
        (plugin_dir / "c.cmxs").write_bytes(b"plugin")
        cache_dir = root / "shared-cache"
        lane_a = _LaneTree(root, "lane-a", sail_bin, sail_share, z3_bin)
        lane_b = _LaneTree(root, "lane-b", sail_bin, sail_share, z3_bin)
        calls = {"cpp": 0, "smt": 0, "z3": 0}
        mutate_during_emit: list[Path] = []

        def fake_run(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
            exe = Path(argv[0])
            if exe == sail_bin:
                if argv[1:] == ["--dir"]:
                    return subprocess.CompletedProcess(argv, 0, f"{sail_share}\n", "")
                if "--smt" in argv:
                    calls["smt"] += 1
                    out = Path(argv[argv.index("-o") + 1])
                    Path(f"{out}_prop.smt2").write_text("(check-sat)\n", encoding="utf-8")
                else:
                    calls["cpp"] += 1
                    out = Path(argv[argv.index("-o") + 1])
                    schema = Path(argv[argv.index("--output-schema") + 1])
                    Path(f"{out}.cpp").write_text("// generated cpp\n", encoding="utf-8")
                    Path(f"{out}.h").write_text("// generated h\n", encoding="utf-8")
                    schema.write_text('{"type": "object"}\n', encoding="utf-8")
                if mutate_during_emit:
                    target = mutate_during_emit.pop()
                    target.write_text("// drifted during emit\n", encoding="utf-8")
                return subprocess.CompletedProcess(argv, 0, "", "")
            if exe == z3_bin:
                calls["z3"] += 1
                return subprocess.CompletedProcess(argv, 0, "unsat\n", "")
            raise AssertionError(f"unexpected argv: {argv}")

        cpp_mod = cast("_CppRunner", _load_module("run_sail_cached_under_test", "model/model/run_sail_cached.py"))
        smt_mod = cast("_SmtRunner", _load_module("run_smt_properties_under_test", "model/model/run_smt_properties.py"))
        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in {"SAIL_NO_PLUGINS", "SAIL_PLUGIN_DIR", "SAIL_DIR", "DUNE_DIR_LOCATIONS", "VOS_SAIL_CACHE_DIR"}
        }
        with (
            patch.dict(os.environ, clean_env, clear=True),
            patch.object(cpp_mod.subprocess, "run", side_effect=fake_run),
            patch.object(cpp_mod.shutil, "which", return_value=None),
            patch.object(smt_mod.subprocess, "run", side_effect=fake_run),
            patch.object(smt_mod.shutil, "which", return_value=None),
        ):
            yield root, cache_dir, lane_a, lane_b, calls, mutate_during_emit, cpp_mod, smt_mod


def _cross_worktree_cpp_cache() -> None:
    with _fixture_pair() as (_, cache_dir, lane_a, lane_b, calls, mutate_during_emit, cpp_mod, _):
        rc, out, err = _run_quiet(cpp_mod, lane_a.cpp_argv(cache_dir))
        ensure(rc == 0 and err == "" and calls["cpp"] == 1 and "emitted and cached" in out,
               f"lane-a cold cpp emit failed: rc={rc} out={out!r} err={err!r}")
        rc, out, err = _run_quiet(cpp_mod, lane_b.cpp_argv(cache_dir))
        ensure(rc == 0 and err == "" and calls["cpp"] == 1 and "cache hit" in out,
               f"lane-b must hit shared cpp cache despite distinct worktree paths: rc={rc} calls={calls} out={out!r}")
        ensure(Path(f"{lane_b.out_prefix}.cpp").read_text(encoding="utf-8") == "// generated cpp\n",
               "restored C++ file mismatch")

        # Tampering the cached entry invalidates the hit and rebuilds cleanly.
        cached_cpp = next((cache_dir / "cpp").rglob("sail_riscv_model.cpp"))
        cached_cpp.write_text("// tampered\n", encoding="utf-8")
        rc, _, err = _run_quiet(cpp_mod, lane_b.cpp_argv(cache_dir))
        ensure(rc == 0 and err == "" and calls["cpp"] == 2,
               "tampered shared cache entry must rebuild rather than restore")

        # Loader identity change or source edit (even with preserved mtime) misses cleanly.
        rc, _, _ = _run_quiet(cpp_mod, lane_b.cpp_argv(cache_dir, loader="loader-2"))
        ensure(rc == 0 and calls["cpp"] == 3, "loader identity change must invalidate cache key")

        st = lane_b.source.stat()
        lane_b.source.write_text("function f() -> int = 2\n", encoding="utf-8")
        os.utime(lane_b.source, ns=(st.st_atime_ns, st.st_mtime_ns))
        rc, _, _ = _run_quiet(cpp_mod, lane_b.cpp_argv(cache_dir))
        ensure(rc == 0 and calls["cpp"] == 4, "preserved-mtime source change must miss cache")

        # Mid-emission input change refuses and writes no poisoned entry.
        entries_before = {p.name for p in (cache_dir / "cpp").iterdir()}
        lane_b.source.write_text("function f() -> int = 3\n", encoding="utf-8")
        mutate_during_emit.append(lane_b.source)
        rc, _, err = _run_quiet(cpp_mod, lane_b.cpp_argv(cache_dir))
        entries_after = {p.name for p in (cache_dir / "cpp").iterdir()}
        ensure(rc == 1 and "changed during C++ emission" in err and entries_before == entries_after,
               f"mid-emission drift must fail closed without caching: rc={rc} err={err!r}")


def _cross_worktree_smt2_cache_runs_z3_live() -> None:
    with _fixture_pair() as (_, cache_dir, lane_a, lane_b, calls, _, _, smt_mod):
        rc, _, err = _run_quiet(smt_mod, lane_a.smt_argv(cache_dir))
        ensure(rc == 0 and err == "" and calls["smt"] == 1 and calls["z3"] == 1,
               f"lane-a cold smt emit failed: rc={rc} calls={calls} err={err!r}")
        rc, out, err = _run_quiet(smt_mod, lane_b.smt_argv(cache_dir))
        ensure(rc == 0 and err == "" and calls["smt"] == 1 and calls["z3"] == 2
               and "from shared cache" in out,
               f"lane-b must reuse shared .smt2 while running Z3 live: calls={calls} out={out!r}")

        # Changing config content in lane-b must invalidate .smt2 emission.
        lane_b.config.write_text('{"x": 2}\n', encoding="utf-8")
        rc, _, _ = _run_quiet(smt_mod, lane_b.smt_argv(cache_dir))
        ensure(rc == 0 and calls["smt"] == 2 and calls["z3"] == 3,
               "config change must re-emit .smt2 and solve live")


def cases() -> list[Case]:
    return [
        Case("shared Sail C++ emission cache hits across worktrees and fails closed", _cross_worktree_cpp_cache),
        Case("shared .smt2 emission cache hits across worktrees while solving live with Z3",
             _cross_worktree_smt2_cache_runs_z3_live),
    ]

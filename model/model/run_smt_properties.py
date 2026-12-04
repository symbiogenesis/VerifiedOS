# SPDX-License-Identifier: Apache-2.0
"""Run Sail SMT property checks with fail-closed .smt2 emission reuse and parallel Z3."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time


def _sha256(path: Path) -> str:
    st = path.stat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"expected regular file, got non-regular path: {path}")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _sail_dir(sail_bin: str) -> Path:
    done = subprocess.run([sail_bin, "--dir"], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"{sail_bin} --dir failed: {done.stderr.strip()}")
    raw = done.stdout.strip()
    if not raw or not os.path.isabs(raw):
        raise ValueError(f"sail --dir must return an absolute path, got {raw!r}")
    return Path(raw).resolve(strict=True)


def _plugin_files(library_dir: Path) -> dict[str, str]:
    if "SAIL_NO_PLUGINS" in os.environ:
        raise ValueError("SAIL_NO_PLUGINS disables the generator backends")
    if "SAIL_PLUGIN_DIR" in os.environ:
        if os.name == "nt":
            raise ValueError("native Sail plugin overrides require the Linux toolchain")
        raw_dirs = os.environ["SAIL_PLUGIN_DIR"]
        if not raw_dirs:
            raise ValueError("SAIL_PLUGIN_DIR must name absolute plugin directories")
        directories = raw_dirs.split(":")
    else:
        if "SAIL_DIR" in os.environ or "DUNE_DIR_LOCATIONS" in os.environ:
            raise ValueError("SAIL_DIR or DUNE_DIR_LOCATIONS requires an explicit SAIL_PLUGIN_DIR")
        directories = [str(library_dir.parent / "libsail" / "plugins")]

    plugins: dict[str, str] = {}
    for raw_dir in directories:
        path = Path(raw_dir)
        if not path.is_absolute() or not path.is_dir():
            raise ValueError(f"missing or non-absolute Sail plugin directory: {raw_dir}")
        resolved_dir = path.resolve(strict=True)
        for item in sorted(resolved_dir.glob("*.cmxs")):
            resolved = item.resolve(strict=True)
            plugins[resolved.name] = _sha256(resolved)
    return dict(sorted(plugins.items()))


def _library_files(library_dir: Path) -> dict[str, str]:
    lib_root = library_dir / "lib"
    if not lib_root.is_dir():
        raise ValueError(f"Sail library directory lacks lib/: {library_dir}")
    files: dict[str, str] = {}
    has_sail = False
    for dirpath, _, filenames in os.walk(lib_root, followlinks=True):
        for name in filenames:
            full = Path(dirpath) / name
            if not full.is_file():
                continue
            rel = full.relative_to(lib_root).as_posix()
            if rel.endswith(".sail"):
                has_sail = True
            files[rel] = _sha256(full)
    if not has_sail:
        raise ValueError(f"the selected Sail library has no .sail source files: {lib_root}")
    return dict(sorted(files.items()))


_PATH_FLAGS = ("-o", "--memo-z3-path", "--config")


def _portable_path(path: Path, base: Path) -> str:
    resolved = path.resolve(strict=True)
    if resolved.is_relative_to(base):
        return resolved.relative_to(base).as_posix()
    return resolved.as_posix()


def _source_files(
    work_dir: Path,
    project_file: Path,
    sail_args: list[str],
) -> dict[str, str]:
    base = work_dir.resolve(strict=True)
    candidates: list[Path] = [project_file]
    for dirpath, _, filenames in os.walk(base, followlinks=True):
        for name in filenames:
            if name.endswith((".sail", ".sail_project")):
                candidates.append(Path(dirpath) / name)
    for token in sail_args:
        if token.endswith((".sail", ".sail_project")):
            path = Path(token)
            candidates.append(path if path.is_absolute() else work_dir / path)
    sources: dict[str, str] = {}
    for candidate in candidates:
        resolved = candidate.resolve(strict=True)
        sources[_portable_path(resolved, base)] = _sha256(resolved)
    return dict(sorted(sources.items()))


def _normalized_args(work_dir: Path, sail_args: list[str]) -> list[str]:
    base = work_dir.resolve(strict=True)
    normalized: list[str] = []
    skip_next = False
    for token in sail_args:
        if skip_next:
            normalized.append("<PATH>")
            skip_next = False
            continue
        if token in _PATH_FLAGS:
            normalized.append(token)
            skip_next = True
            continue
        matched_eq = next((flag for flag in _PATH_FLAGS if token.startswith(f"{flag}=")), None)
        if matched_eq is not None:
            normalized.append(f"{matched_eq}=<PATH>")
            continue
        if token.endswith((".sail", ".sail_project")):
            candidate = Path(token) if Path(token).is_absolute() else work_dir / token
            normalized.append(_portable_path(candidate, base))
            continue
        normalized.append(token)
    return normalized


def _collect_inputs(
    *,
    sail_bin: str,
    work_dir: Path,
    project_file: Path,
    config_file: Path,
    sail_args: list[str],
) -> dict[str, object]:
    resolved_sail = Path(shutil.which(sail_bin) or sail_bin).resolve(strict=True)
    lib_dir = _sail_dir(str(resolved_sail))
    runner = Path(__file__).resolve(strict=True)
    return {
        "schema": 2,
        "sail_sha256": _sha256(resolved_sail),
        "library": _library_files(lib_dir),
        "plugins": _plugin_files(lib_dir),
        "config_sha256": _sha256(config_file.resolve(strict=True)),
        "sources": _source_files(work_dir, project_file, sail_args),
        "sail_args": _normalized_args(work_dir, sail_args),
        "runner_sha256": _sha256(runner),
    }


def _discover_smt2(out_prefix: Path) -> dict[str, Path]:
    out_dir = out_prefix.parent
    if not out_dir.is_dir():
        return {}
    prefix = f"{out_prefix.name}_"
    found: dict[str, Path] = {}
    for entry in sorted(out_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(prefix) and entry.name.endswith(".smt2"):
            if entry.is_symlink() or not entry.is_file():
                raise ValueError(f"unexpected non-regular SMT property file: {entry}")
            found[entry.name] = entry
    return found


def _valid_stamp(stamp: Path, inputs: dict[str, object], actual: dict[str, Path]) -> bool:
    if not actual or stamp.is_symlink() or not stamp.is_file():
        return False
    try:
        data = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or data.get("schema") != 1:
        return False
    if data.get("inputs") != inputs:
        return False
    outputs = data.get("outputs")
    if not isinstance(outputs, dict) or not outputs:
        return False
    if set(outputs.keys()) != set(actual.keys()):
        return False
    for name, path in actual.items():
        expected = outputs.get(name)
        if not isinstance(expected, str):
            return False
        try:
            if _sha256(path) != expected:
                return False
        except OSError:
            return False
    return True


def _write_stamp(stamp: Path, payload: dict[str, object]) -> None:
    stamp.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{stamp.name}.", dir=stamp.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(tmp_path, stamp)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _solve_one(z3_bin: str, smt2: Path) -> tuple[str, bool, float, str]:
    start = time.perf_counter()
    proc = subprocess.run([z3_bin, str(smt2)], capture_output=True, text=True, check=False)
    elapsed = time.perf_counter() - start
    stdout = proc.stdout.strip()
    stderr = proc.stderr.strip()
    ok = proc.returncode == 0 and stderr == "" and stdout == "unsat"
    if ok:
        return smt2.name, True, elapsed, "unsat"
    details: list[str] = [f"rc={proc.returncode}"]
    if stdout:
        details.append(f"stdout={stdout}")
    if stderr:
        details.append(f"stderr={stderr}")
    return smt2.name, False, elapsed, "; ".join(details)


def _resolve_z3(candidate: str) -> str:
    if candidate and not candidate.endswith("-NOTFOUND"):
        resolved = shutil.which(candidate) or candidate
        if Path(resolved).is_file():
            return str(Path(resolved).resolve(strict=True))
    found = shutil.which("z3")
    if not found:
        raise FileNotFoundError("no z3 executable is available in PATH")
    return str(Path(found).resolve(strict=True))


def _cache_key(inputs: dict[str, object]) -> str:
    payload = json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _resolve_cache_dir(cli_cache_dir: Path | None) -> Path | None:
    if cli_cache_dir is not None:
        return cli_cache_dir
    raw = os.environ.get("VOS_SAIL_CACHE_DIR", "").strip()
    return Path(raw) if raw else None


def _atomic_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.name}.", dir=dst.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out_stream, src.open("rb") as in_stream:
            shutil.copyfileobj(in_stream, out_stream, 1024 * 1024)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _try_restore_shared(
    entry_dir: Path,
    inputs: dict[str, object],
    out_dir: Path,
    prefix: str,
) -> dict[str, Path] | None:
    manifest = entry_dir / "manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("inputs") != inputs:
        return None
    outputs = data.get("outputs")
    if not isinstance(outputs, dict) or not outputs:
        return None
    verified: list[tuple[str, Path, str]] = []
    for name, digest in sorted(outputs.items()):
        if not isinstance(name, str) or not isinstance(digest, str):
            return None
        if not (name.startswith(prefix) and name.endswith(".smt2")):
            return None
        cached = entry_dir / name
        if cached.is_symlink() or not cached.is_file():
            return None
        try:
            if _sha256(cached) != digest:
                return None
        except OSError:
            return None
        verified.append((name, cached, digest))
    restored: dict[str, Path] = {}
    for name, cached, digest in verified:
        dest = out_dir / name
        _atomic_copy(cached, dest)
        if _sha256(dest) != digest:
            return None
        restored[name] = dest
    return restored


def _publish_shared(
    entry_dir: Path,
    inputs: dict[str, object],
    emitted: dict[str, Path],
    digests: dict[str, str],
) -> None:
    entry_dir.mkdir(parents=True, exist_ok=True)
    for name, path in emitted.items():
        _atomic_copy(path, entry_dir / name)
    _write_stamp(entry_dir / "manifest.json", {"schema": 1, "inputs": inputs, "outputs": digests})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sail", required=True)
    parser.add_argument("--z3", default="")
    parser.add_argument("--stamp", type=Path, required=True)
    parser.add_argument("--out-prefix", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--project-file", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=None)
    args, remainder = parser.parse_known_args(argv)
    sail_args = remainder[1:] if remainder and remainder[0] == "--" else remainder
    if not sail_args:
        print("smt_properties runner requires Sail arguments after --", file=sys.stderr)
        return 2

    z3_bin = _resolve_z3(args.z3)
    inputs_before = _collect_inputs(
        sail_bin=args.sail,
        work_dir=args.work_dir,
        project_file=args.project_file,
        config_file=args.config,
        sail_args=sail_args,
    )
    cache_root = _resolve_cache_dir(args.cache_dir)
    shared_entry = (cache_root / "smt" / _cache_key(inputs_before)) if cache_root is not None else None

    try:
        existing = _discover_smt2(args.out_prefix)
    except ValueError:
        existing = {}
    reused = _valid_stamp(args.stamp, inputs_before, existing)

    if reused:
        smt2_files = list(existing.values())
        print(f"[smt_properties] reusing {len(smt2_files)} verified .smt2 file(s)", flush=True)
    else:
        args.stamp.unlink(missing_ok=True)
        for old_path in existing.values():
            old_path.unlink(missing_ok=True)
        restored: dict[str, Path] | None = None
        if shared_entry is not None:
            restored = _try_restore_shared(
                shared_entry,
                inputs_before,
                args.out_prefix.parent,
                f"{args.out_prefix.name}_",
            )
        if restored is not None:
            outputs = {name: _sha256(path) for name, path in restored.items()}
            _write_stamp(args.stamp, {"schema": 1, "inputs": inputs_before, "outputs": outputs})
            smt2_files = list(restored.values())
            print(
                f"[smt_properties] reusing {len(smt2_files)} verified .smt2 file(s) from shared cache",
                flush=True,
            )
        else:
            emit_start = time.perf_counter()
            emit = subprocess.run([args.sail, *sail_args], cwd=args.work_dir, check=False)
            if emit.returncode != 0:
                return emit.returncode
            inputs_after = _collect_inputs(
                sail_bin=args.sail,
                work_dir=args.work_dir,
                project_file=args.project_file,
                config_file=args.config,
                sail_args=sail_args,
            )
            if inputs_after != inputs_before:
                print("smt_properties inputs changed while emitting .smt2 files", file=sys.stderr)
                return 1
            emitted = _discover_smt2(args.out_prefix)
            if not emitted:
                print(f"Sail emitted no {args.out_prefix.name}_*.smt2 files", file=sys.stderr)
                return 1
            outputs = {name: _sha256(path) for name, path in emitted.items()}
            _write_stamp(args.stamp, {"schema": 1, "inputs": inputs_before, "outputs": outputs})
            if shared_entry is not None:
                _publish_shared(shared_entry, inputs_before, emitted, outputs)
            smt2_files = list(emitted.values())
            print(
                f"[smt_properties] emitted {len(smt2_files)} .smt2 file(s) in "
                f"{time.perf_counter() - emit_start:.2f}s",
                flush=True,
            )

    workers = min(len(smt2_files), max(1, os.cpu_count() or 1))
    solve_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda p: _solve_one(z3_bin, p), smt2_files))

    failed = False
    for name, ok, elapsed, detail in results:
        if ok:
            print(f"PASS {name} ({elapsed:.2f}s)")
        else:
            failed = True
            print(f"FAIL {name} ({elapsed:.2f}s): {detail}", file=sys.stderr)
    print(
        f"[smt_properties] checked {len(results)} file(s) with {z3_bin} "
        f"({workers} worker(s), {time.perf_counter() - solve_start:.2f}s)",
        flush=True,
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

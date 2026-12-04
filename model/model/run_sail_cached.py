# SPDX-License-Identifier: Apache-2.0
"""Run Sail C++ emission with a fail-closed, content-addressed shared cache."""

from __future__ import annotations

import argparse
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


_PATH_FLAGS = frozenset({"-o", "--output-schema", "--memo-z3-path", "--c-coverage"})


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


def _portable_path(path: Path, base: Path) -> str:
    resolved = path.resolve(strict=True)
    if resolved.is_relative_to(base):
        return resolved.relative_to(base).as_posix()
    return resolved.as_posix()


def _source_files(work_dir: Path, project_file: Path, sail_args: list[str]) -> dict[str, str]:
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
    loader_identity: str,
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
        "loader_identity": loader_identity,
        "sources": _source_files(work_dir, project_file, sail_args),
        "sail_args": _normalized_args(work_dir, sail_args),
        "runner_sha256": _sha256(runner),
    }


def _cache_key(inputs: dict[str, object]) -> str:
    payload = json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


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


def _atomic_write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _try_restore(
    entry_dir: Path,
    inputs: dict[str, object],
    expected_outputs: dict[str, Path],
) -> bool:
    manifest = entry_dir / "manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        return False
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("inputs") != inputs:
        return False
    outputs = data.get("outputs")
    if not isinstance(outputs, dict) or set(outputs.keys()) != set(expected_outputs.keys()):
        return False
    verified: list[tuple[Path, Path, str]] = []
    for name, dest in expected_outputs.items():
        cached_file = entry_dir / name
        digest = outputs.get(name)
        if not isinstance(digest, str) or cached_file.is_symlink() or not cached_file.is_file():
            return False
        try:
            if _sha256(cached_file) != digest:
                return False
        except OSError:
            return False
        verified.append((cached_file, dest, digest))
    for cached_file, dest, digest in verified:
        _atomic_copy(cached_file, dest)
        if _sha256(dest) != digest:
            return False
    return True


def _publish(
    entry_dir: Path,
    inputs: dict[str, object],
    expected_outputs: dict[str, Path],
    digests: dict[str, str],
) -> None:
    entry_dir.mkdir(parents=True, exist_ok=True)
    for name, dest in expected_outputs.items():
        _atomic_copy(dest, entry_dir / name)
    _atomic_write_json(
        entry_dir / "manifest.json",
        {"schema": 1, "inputs": inputs, "outputs": digests},
    )


def _resolve_cache_dir(cli_cache_dir: Path | None) -> Path | None:
    if cli_cache_dir is not None:
        return cli_cache_dir
    raw = os.environ.get("VOS_SAIL_CACHE_DIR", "").strip()
    return Path(raw) if raw else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sail", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--project-file", type=Path, required=True)
    parser.add_argument("--loader-identity", default="")
    parser.add_argument("--out-prefix", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--branch-info", type=Path, default=None)
    parser.add_argument("--cache-dir", type=Path, default=None)
    args, remainder = parser.parse_known_args(argv)
    sail_args = remainder[1:] if remainder and remainder[0] == "--" else remainder
    if not sail_args:
        print("run_sail_cached requires Sail arguments after --", file=sys.stderr)
        return 2

    expected_outputs: dict[str, Path] = {
        f"{args.out_prefix.name}.cpp": Path(f"{args.out_prefix}.cpp"),
        f"{args.out_prefix.name}.h": Path(f"{args.out_prefix}.h"),
        args.schema.name: args.schema,
    }
    if args.branch_info is not None:
        expected_outputs[args.branch_info.name] = args.branch_info

    inputs_before = _collect_inputs(
        sail_bin=args.sail,
        work_dir=args.work_dir,
        project_file=args.project_file,
        loader_identity=args.loader_identity,
        sail_args=sail_args,
    )
    cache_root = _resolve_cache_dir(args.cache_dir)
    key = _cache_key(inputs_before)
    entry_dir = (cache_root / "cpp" / key) if cache_root is not None else None

    started = time.perf_counter()
    if entry_dir is not None and _try_restore(entry_dir, inputs_before, expected_outputs):
        print(
            f"[run_sail_cached] cache hit ({key[:12]}), restored "
            f"{len(expected_outputs)} file(s) in {time.perf_counter() - started:.2f}s",
            flush=True,
        )
        return 0

    for dest in expected_outputs.values():
        dest.unlink(missing_ok=True)
        dest.parent.mkdir(parents=True, exist_ok=True)

    proc = subprocess.run([args.sail, *sail_args], cwd=args.work_dir, check=False)
    if proc.returncode != 0:
        return proc.returncode

    inputs_after = _collect_inputs(
        sail_bin=args.sail,
        work_dir=args.work_dir,
        project_file=args.project_file,
        loader_identity=args.loader_identity,
        sail_args=sail_args,
    )
    if inputs_after != inputs_before:
        print("Sail model inputs changed during C++ emission", file=sys.stderr)
        return 1

    digests: dict[str, str] = {}
    for name, dest in expected_outputs.items():
        if dest.is_symlink() or not dest.is_file():
            print(f"Sail did not write expected output: {dest}", file=sys.stderr)
            return 1
        digests[name] = _sha256(dest)

    if entry_dir is not None:
        _publish(entry_dir, inputs_before, expected_outputs, digests)
        print(
            f"[run_sail_cached] emitted and cached ({key[:12]}) in "
            f"{time.perf_counter() - started:.2f}s",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

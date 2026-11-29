#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the pinned ShellCheck for workflow blocks and indexed shell scripts."""

import argparse
import os
import platform
import subprocess
import sys
import tarfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from vos import proofenv, receipts  # noqa: E402 (standalone verified tool)
from vos.pyversion import require_supported  # noqa: E402

SHELLCHECK_VERSION = "0.11.0"
ASSETS = {
    "aarch64": (
        "12b331c1d2db6b9eb13cfca64306b1b157a86eb69db83023e261eaa7e7c14588",
        "127f13925eadd52c341bca0ebaf9ab0dbd78c6468f30a8f262a528bf8de47546",
    ),
    "x86_64": (
        "8c3be12b05d5c177a04c29e3c78ce89ac86f1595681cab149b65b97c4e227198",
        "4da528ddb3a4d1b7b24a59d4e16eb2f5fd960f4bd9a3708a15baddbdf1d5a55b",
    ),
}


def install(root: Path) -> Path:
    architecture = platform.machine()
    if sys.platform != "linux" or architecture not in ASSETS:
        raise ValueError(f"no reviewed ShellCheck executable for {sys.platform}/{architecture}")
    archive_hash, executable_hash = ASSETS[architecture]
    name = f"shellcheck-v{SHELLCHECK_VERSION}"
    target = root.resolve() / name / architecture / "shellcheck"
    if target.is_symlink():
        raise ValueError(f"{target}: refusing an indirect ShellCheck executable")
    if target.exists():
        if not target.is_file() or receipts.digest(target) != executable_hash:
            raise ValueError(f"{target}: installed ShellCheck differs from the reviewed executable")
        return target

    archive_name = f"{name}.linux.{architecture}.tar.xz"
    archive = root / "shellcheck-archives" / archive_name
    receipts.download(f"https://github.com/koalaman/shellcheck/releases/download/"
                      f"v{SHELLCHECK_VERSION}/{archive_name}", archive, archive_hash)
    with tarfile.open(archive, "r:xz") as bundle:
        entry = bundle.getmember(f"{name}/shellcheck")
        stream = bundle.extractfile(entry) if entry.isfile() else None
        if stream is None:
            raise ValueError(f"{archive}: pinned ShellCheck is not an ordinary file")
        with stream, receipts.atomic_path(target) as pending:
            pending.write_bytes(stream.read())
            if receipts.digest(pending) != executable_hash:
                raise ValueError(f"{archive}: extracted ShellCheck differs from the reviewed executable")
            pending.chmod(0o755)
    return target


def scripts(root: Path) -> list[str]:
    """Read the maintained source population from Git's index."""
    names = subprocess.check_output(
        ("git", "-C", str(root), "ls-files", "-z", "--", "*.sh",
         ":(exclude)docs/implementation/retained-evidence/**",
         ":(exclude)model/dependencies/**"), timeout=60,
        env=os.environ | proofenv.git_env(root))
    return [os.fsdecode(name) for name in names.split(b"\0") if name]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="directory for the pinned executable")
    run = parser.add_mutually_exclusive_group(required=True)
    run.add_argument("--executable", action="store_true", help="print the verified executable path")
    run.add_argument("--tracked", action="store_true", help="check indexed maintained shell scripts")
    options = parser.parse_args(argv)
    try:
        require_supported(TOOLS.parent)
        executable = install(options.root)
        if options.executable:
            print(executable)
            return 0
        checkout = TOOLS.parent
        files = scripts(checkout)
        if not files:
            print("ShellCheck: no indexed maintained shell scripts", file=sys.stderr)
            return 1
        return subprocess.run((str(executable), "--severity=warning", "--", *files),
                              cwd=checkout, check=False, timeout=120).returncode
    except (KeyError, OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        print(f"ShellCheck: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

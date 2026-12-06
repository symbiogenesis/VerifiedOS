# SPDX-License-Identifier: Apache-2.0
"""Run the typed storage device layout and recovery controls."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from tests.harness import Case, ensure

INDEPENDENT_CASES = True
STORAGE = Path(__file__).resolve().parents[2] / "components/storage"
SOURCES = (
    "node_image.c", "tree_image.c", "tree_update.c", "typed_entry.c", "typed_tree.c",
    "resident_reads.c", "crypto_core.c", "storage_publish.c", "storage_typed_device.c",
    "storage_pio.c", "storage_typed_pio.c",
)


def _native() -> None:
    cc = shutil.which("cc")
    ensure(cc is not None, "native C compiler unavailable")
    with tempfile.TemporaryDirectory() as tmp:
        results: list[tuple[str, bytes, bytes]] = []
        for mode, flags in (("callback", []), ("fixed", ["-DVOS_STORAGE_FIXED_TYPED_PIO"])):
            directory = Path(tmp) / mode
            directory.mkdir()
            binary = directory / "typed-storage-device"
            built = subprocess.run(
                [str(cc), "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror",
                 "-Wstrict-prototypes", "-pedantic", *flags, f"-I{STORAGE / 'include'}",
                 *(str(STORAGE / "src" / source) for source in SOURCES),
                 str(STORAGE / "host" / "typed_device.c"), "-o", str(binary)],
                capture_output=True, text=True, check=False, timeout=60,
            )
            ensure(built.returncode == 0, f"{mode} typed-device build failed: {built.stderr}")
            ran = subprocess.run(
                [str(binary)], cwd=directory, capture_output=True, text=True,
                check=False, timeout=20,
            )
            ensure(ran.returncode == 0, f"{mode} typed-device campaign failed: {ran.stderr}")
            produced = subprocess.run(
                [str(binary), "publish"], cwd=directory, capture_output=True,
                text=True, check=False, timeout=20,
            )
            ensure(produced.returncode == 0,
                   f"{mode} typed-device publication failed: {produced.stderr}")
            results.append((ran.stdout, (directory / "initial.bin").read_bytes(),
                            (directory / "publication.bin").read_bytes()))
            print(f"{mode}: {ran.stdout.rstrip()}")
        ensure(results[0] == results[1], "fixed PIO dispatch changed ordered publication or wire bytes")


def cases() -> list[Case]:
    return [Case("storage_typed_device_crash_prefixes", _native, lane="guest")]

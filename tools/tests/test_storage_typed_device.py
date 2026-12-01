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
        binary = Path(tmp) / "typed-storage-device"
        built = subprocess.run(
            [str(cc), "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror",
             "-Wstrict-prototypes", "-pedantic", f"-I{STORAGE / 'include'}",
             *(str(STORAGE / "src" / source) for source in SOURCES),
             str(STORAGE / "host" / "typed_device.c"), "-o", str(binary)],
            capture_output=True, text=True, check=False, timeout=60,
        )
        ensure(built.returncode == 0, f"native typed-device build failed: {built.stderr}")
        ran = subprocess.run(
            [str(binary)], capture_output=True, text=True, check=False, timeout=20,
        )
        ensure(ran.returncode == 0, f"typed-device campaign failed: {ran.stderr}")
        print(ran.stdout.rstrip())


def cases() -> list[Case]:
    return [Case("storage_typed_device_crash_prefixes", _native, lane="guest")]

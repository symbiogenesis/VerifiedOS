# SPDX-License-Identifier: Apache-2.0
"""Exercise the storage PIO client against independent register transcripts."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from tests.harness import Case, ensure

INDEPENDENT_CASES = True
STORAGE = Path(__file__).resolve().parents[2] / "storage"


def _native() -> None:
    cc = shutil.which("cc")
    ensure(cc is not None, "native C compiler unavailable")
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "storage-pio"
        built = subprocess.run(
            [str(cc), "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror",
             "-Wstrict-prototypes", "-pedantic", f"-I{STORAGE / 'include'}",
             str(STORAGE / "host" / "storage_pio.c"), str(STORAGE / "src" / "storage_pio.c"),
             "-o", str(binary)],
            capture_output=True, text=True, check=False, timeout=60,
        )
        ensure(built.returncode == 0, f"native PIO client build failed: {built.stderr}")
        ran = subprocess.run(
            [str(binary)], capture_output=True, text=True, check=False, timeout=10,
        )
        ensure(ran.returncode == 0, f"PIO client register transcript failed: {ran.stderr}")


def cases() -> list[Case]:
    return [Case("storage_pio_register_transcripts", _native, lane="guest")]

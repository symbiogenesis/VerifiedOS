# SPDX-License-Identifier: Apache-2.0
"""Compiler and mutation-test mechanics shared by the native C17 suites."""

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from tests.harness import ensure

_C17_FLAGS = (
    "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-Wstrict-prototypes", "-pedantic",
)
SANITIZER_FLAGS = (*_C17_FLAGS, "-fsanitize=address,undefined", "-fno-omit-frame-pointer")


def _run(argv: list[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)


def supports_flags(compiler: str, flags: Sequence[str], scratch: Path, *,
                   name: str = "_probe", run: bool = True) -> bool:
    """Compile a smoke probe and, when required, check that its runtime works."""
    binary = scratch / name
    source = scratch / f"{name}.c"
    source.write_text("int main(void) { return 0; }\n", encoding="utf-8", newline="\n")
    built = _run([compiler, *flags, str(source), "-o", str(binary)], timeout=30)
    return built.returncode == 0 and (not run or _run([str(binary)], timeout=30).returncode == 0)


def check_c17_controls(
    scratch: Path, clang: str, gcc: str, *,
    source: Path, include_dirs: Sequence[Path], supporting_sources: Sequence[Path],
    binaries: tuple[str, str], success: str,
    mutants: Callable[[str], list[tuple[str, str, str]]], minimum_mutants: int,
) -> None:
    """Run the two baseline builds, then require compiled mutants to fail as specified."""
    include_args = [f"-I{path}" for path in include_dirs]
    clang_binary, gcc_binary = binaries
    binary = scratch / clang_binary
    built = _run([clang, *_C17_FLAGS, *include_args, str(source),
                  *map(str, supporting_sources), "-o", str(binary)])
    ensure(built.returncode == 0, f"clang strict C17 build failed: {built.stderr}")
    ran = _run([str(binary)])
    ensure(ran.returncode == 0 and success in ran.stdout,
           f"clang test run failed: {ran.stderr or ran.stdout}")

    gcc_args = [gcc, *SANITIZER_FLAGS, *include_args]
    support_objects: list[str] = []
    # Each mutant replaces only the primary translation unit. Compile the unchanged
    # units with the same sanitizer flags once and keep their original link order.
    for index, support in enumerate(supporting_sources):
        obj = str(scratch / f"support_{index}.o")
        built = _run([*gcc_args, "-c", str(support), "-o", obj])
        ensure(built.returncode == 0, f"gcc ASan/UBSan build failed: {built.stderr}")
        support_objects.append(obj)

    binary = scratch / gcc_binary
    built = _run([*gcc_args, str(source), *support_objects, "-o", str(binary)])
    ensure(built.returncode == 0, f"gcc ASan/UBSan build failed: {built.stderr}")
    ran = _run([str(binary)])
    ensure(ran.returncode == 0 and success in ran.stdout,
           f"gcc ASan/UBSan test run failed: {ran.stderr or ran.stdout}")

    controls = mutants(source.read_text(encoding="utf-8"))
    ensure(len(controls) >= minimum_mutants, f"expected >= {minimum_mutants} mutants, got {len(controls)}")
    for label, mutated_source, expected_diag in controls:
        mutant_c = scratch / f"mutant_{label}.c"
        mutant_c.write_text(mutated_source, encoding="utf-8", newline="\n")
        mutant_bin = scratch / f"mutant_{label}"
        built = _run([*gcc_args, str(mutant_c), *support_objects, "-o", str(mutant_bin)])
        ensure(built.returncode == 0, f"stillborn mutant {label}: {built.stderr}")
        ran = _run([str(mutant_bin)])
        ensure(ran.returncode != 0 and expected_diag in ran.stderr,
               f"mutant survived or missed expected diagnostic ({label}): {ran.stderr or ran.stdout}")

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
    other_sources = [str(path) for path in supporting_sources]
    clang_binary, gcc_binary = binaries
    for compiler, flags, name, build_label, run_label in (
        (clang, _C17_FLAGS, clang_binary, "clang strict C17", "clang"),
        (gcc, SANITIZER_FLAGS, gcc_binary, "gcc ASan/UBSan", "gcc ASan/UBSan"),
    ):
        binary = scratch / name
        built = _run([compiler, *flags, *include_args, str(source), *other_sources, "-o", str(binary)])
        ensure(built.returncode == 0, f"{build_label} build failed: {built.stderr}")
        ran = _run([str(binary)])
        ensure(ran.returncode == 0 and success in ran.stdout,
               f"{run_label} test run failed: {ran.stderr or ran.stdout}")

    controls = mutants(source.read_text(encoding="utf-8"))
    ensure(len(controls) >= minimum_mutants, f"expected >= {minimum_mutants} mutants, got {len(controls)}")
    for label, mutated_source, expected_diag in controls:
        mutant_c = scratch / f"mutant_{label}.c"
        mutant_c.write_text(mutated_source, encoding="utf-8", newline="\n")
        mutant_bin = scratch / f"mutant_{label}"
        built = _run([gcc, *SANITIZER_FLAGS, *include_args, str(mutant_c), *other_sources, "-o", str(mutant_bin)])
        ensure(built.returncode == 0, f"stillborn mutant {label}: {built.stderr}")
        ran = _run([str(mutant_bin)])
        ensure(ran.returncode != 0 and expected_diag in ran.stderr,
               f"mutant survived or missed expected diagnostic ({label}): {ran.stderr or ran.stdout}")

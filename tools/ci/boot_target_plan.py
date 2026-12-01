#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate boot campaign readiness and the decimal case timeout."""

import argparse
import re
import sys
from collections.abc import Callable
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))


def case_timeout(value: str, maximum: int) -> int:
    """Normalize decimal seconds within the campaign's fixed execution budget."""
    if (len(value) > len(str(maximum)) or re.fullmatch(r"[0-9]+", value) is None
            or not 1 <= int(value) <= maximum):
        raise ValueError(f"case_timeout must be a whole number of seconds from 1 to {maximum}")
    return int(value)


def _campaign(name: str) -> tuple[int, Callable[[Path], str]]:
    if name == "boot-chain":
        from vos import boot_chain_target  # noqa: PLC0415

        def chain(root: Path) -> str:
            staged = boot_chain_target.verify(root)
            return f"{len(staged.streams)} streams and {len(staged.images)} images"

        return boot_chain_target.TIMEOUTS["boot"], chain

    from vos import boot_crypto_target  # noqa: PLC0415

    def crypto(root: Path) -> str:
        _, streams = boot_crypto_target.staged(root)
        return f"{len(streams)} streams"

    # Two phases of at most one case timeout each fit the 320-minute step.
    return 9600, crypto


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(suggest_on_error=True, description=__doc__)
    parser.add_argument("campaign", choices=("boot-chain", "boot-crypto"))
    parser.add_argument("--timeout", required=True)
    parser.add_argument("--github-output", type=Path,
                        help="append the validated decimal timeout for dependent jobs")
    parser.add_argument("--timeout-only", action="store_true",
                        help="validate in the dispatching checkout before switching revision")
    args = parser.parse_args(argv)
    try:
        maximum, verify = _campaign(args.campaign)
        seconds = case_timeout(args.timeout, maximum)
        staged = None if args.timeout_only else verify(TOOLS.parent)
        if args.github_output is not None:
            with args.github_output.open("a", encoding="utf-8", newline="\n") as output:
                output.write(f"case_timeout={seconds}\n")
    except (OSError, ValueError, TypeError, KeyError, ImportError, RuntimeError) as error:
        print(f"FAIL {args.campaign} plan: {error}")
        return 1
    if staged is None:
        print(f"ok {args.campaign} timeout: {seconds} seconds; staging readiness remains unchecked")
    else:
        print(f"ok {args.campaign} plan: {staged} are ready; case timeout {seconds} seconds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

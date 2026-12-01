# SPDX-License-Identifier: Apache-2.0
"""Revision guards loaded from the workflow's dispatch checkout."""

import os
import re
import subprocess


def _requested(kind: str) -> str:
    revision = os.environ["REQUESTED_REVISION"]
    if os.environ["DISPATCH_REF"] != "refs/heads/main" or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise SystemExit(f"{kind} must use main and a full lowercase commit SHA")
    return revision


def _require_main_ancestor(revision: str) -> None:
    subprocess.run(["git", "merge-base", "--is-ancestor", revision,
                    os.environ["DISPATCH_MAIN_SHA"]], check=True)


def verify_checkout() -> None:
    """Guard a checkout before executing code from its requested revision."""
    revision = _requested("Dispatch")
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if actual != revision:
        raise SystemExit("Checkout does not match the requested revision")
    _require_main_ancestor(revision)


def verify_candidate() -> None:
    """Guard a campaign input before checking out the requested revision."""
    revision = _requested("Campaign")
    actual = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                      f"{revision}^{{commit}}"], text=True).strip()
    if actual != revision:
        raise SystemExit("Requested revision names no exact commit")
    _require_main_ancestor(revision)

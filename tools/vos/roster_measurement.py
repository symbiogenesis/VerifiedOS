# SPDX-License-Identifier: Apache-2.0
"""Shared input snapshots for the composed-roster measurement commands."""

from collections.abc import Callable, Iterable
from hashlib import sha256
from pathlib import Path


def read_inputs(paths: Iterable[tuple[str, Path]],
                record_digest: Callable[[str, str], None]) -> dict[str, bytes]:
    """Bind every readable input, then refuse on the first ordered read error."""
    inputs: dict[str, bytes] = {}
    errors: list[OSError] = []
    for name, path in paths:
        try:
            inputs[name] = path.read_bytes()
        except OSError as error:
            errors.append(error)
        else:
            record_digest(f"{name}_sha256", sha256(inputs[name]).hexdigest())
    if errors:
        raise errors[0]
    return inputs

# SPDX-License-Identifier: Apache-2.0
"""The release archive identity shared by the independent Sail tool builds."""

import json
import re
from pathlib import Path
from typing import TypedDict, cast

from vos.jsonutil import unique_object

PATH = "tools/sail-source.json"
INPUTS = (PATH, "tools/vos/sail_source.py", "tools/vos/jsonutil.py")


class Pin(TypedDict):
    version: str
    revision: str
    url: str
    sha256: str
    directory: str


def load(root: Path) -> Pin:
    """Read the plain Sail release and its archive identity from the common owner."""
    pin = json.loads((root / PATH).read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if (not isinstance(pin, dict) or set(pin) != Pin.__required_keys__
            or any(not isinstance(value, str) for value in pin.values())):
        raise ValueError(f"{PATH} must name precisely one Sail release archive")
    version = pin["version"]
    directory = f"sail-{version}"
    url = f"https://github.com/rems-project/sail/releases/download/{version}/{directory}.tbz"
    if (not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or pin["directory"] != directory
            or pin["url"] != url or not re.fullmatch(r"[0-9a-f]{40}", pin["revision"])
            or not re.fullmatch(r"[0-9a-f]{64}", pin["sha256"])):
        raise ValueError(f"{PATH} has an invalid Sail release archive identity")
    return cast(Pin, pin)

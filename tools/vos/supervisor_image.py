# SPDX-License-Identifier: Apache-2.0
"""Bind a composed image's manifest reservation to the checked projection.

The caller supplies the image identity and reservation from the checked
composition, not from a search for matching bytes in the image. This accounts
for physical ELF loads only; runtime authority and authenticated entry remain
separate acceptance obligations.
"""

import hashlib
import json
import struct
from pathlib import Path
from typing import Any

from vos import image, package_artifacts, supervisor


def manifest_bytes(payload: dict[str, Any]) -> bytes:
    """Independent RV64 C layout account for the three-unit component join."""
    if (payload["units"] != ["crypto-core", "storage", "copy-service"] or
            payload["order"] != [0, 1, 2] or payload["edges"] != [0, 1, 0] or
            payload["policy"]["restart_members"] != 7):
        raise ValueError("generated manifest does not match the three-unit target component")
    policy = payload["policy"]
    words = [3, *payload["order"], *([0] * 13), *payload["edges"], *([0] * 13),
             *policy["threshold"], *policy["clear_threshold"], *policy["respond"],
             policy["min_dwell"], policy["max_interventions"], policy["escalation"],
             len(policy["backoff"]), *policy["backoff"], *([0] * (16 - len(policy["backoff"]))),
             policy["ceiling"], policy["boot_bound"], policy["restart_members"]]
    if len(words) != 80:
        raise ValueError("generated manifest exceeds the checked target C layout")
    return struct.pack("<80I", *words)


def _placed_manifest(blob: bytes, *, address: int, size: int, expected: bytes) -> bytes:
    if (type(address) is not int or type(size) is not int or
            address < 0 or size < len(expected) or not expected or
            address + size > package_artifacts.ADDRESS_LIMIT):
        raise ValueError("invalid supervisor manifest physical reservation")
    loads = image.read_fixed_loads(blob, allow_empty_loads=True)
    for segment in loads.segments:
        offset = address - segment.address
        if offset >= 0 and offset + size <= len(segment.data):
            if segment.flags != image.PF_R:
                raise ValueError("supervisor manifest reservation is not read-only and non-executable")
            data = segment.data[offset:offset + size]
            if not data.startswith(expected) or any(data[len(expected):]):
                raise ValueError("supervisor manifest reservation differs from the checked layout or padding")
            return data
    raise ValueError("supervisor manifest reservation has no complete physical load")


def verify(root: Path, blob: bytes, *, image_sha256: str, address: int, size: int,
           checked_snapshot: dict[str, bytes] | None = None,
           section_name: str | None = None) -> dict[str, object]:
    """Check the exact image identity, M8a manifest policy, extent and zero padding."""
    digest = hashlib.sha256(blob).hexdigest()
    if digest != image_sha256:
        raise ValueError("supervisor manifest image differs from the declared image identity")
    snapshot = supervisor.checked_manifest(root)
    if checked_snapshot is not None and snapshot != checked_snapshot:
        raise ValueError("supervisor manifest projection changed since target preparation")
    expected = manifest_bytes(json.loads(snapshot["manifest.json"])["payload"])
    data = _placed_manifest(blob, address=address, size=size, expected=expected)
    if section_name is not None:
        section = image.read_only_section(blob, section_name)
        if section.addr != address or bytes(section.data) != data:
            raise ValueError("supervisor manifest section differs from the declared reservation")
    return {
        "image_sha256": digest,
        "production_manifest": {name: hashlib.sha256(raw).hexdigest() for name, raw in snapshot.items()},
        "expected_manifest_sha256": hashlib.sha256(expected).hexdigest(),
        "manifest_load": {"base": address, "bytes": size, "permissions": "r",
                          "sha256": hashlib.sha256(data).hexdigest()},
        "authenticated_boot": False,
        "production_admission": False,
    }

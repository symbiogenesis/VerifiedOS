# SPDX-License-Identifier: Apache-2.0
"""Check installation of the immutable M8a supervisor manifest before target entry."""

import hashlib
import json
from unittest.mock import patch

from tests.harness import TOOLS, Case, ensure
from vos import image, lifecycle_target, package_artifacts, supervisor, supervisor_image


def _elf(address: int, data: bytes, *, writable: bool = False, executable: bool = False) -> bytes:
    return image.elf_bytes([image.FixedSection(".policy", address, data, writable, executable)], {}, 0)


def checked_binding() -> None:
    root = TOOLS.parent
    snapshot = supervisor.checked_manifest(root)
    layout = lifecycle_target.manifest_bytes(json.loads(snapshot["manifest.json"])["payload"])
    size = lifecycle_target.MANIFEST_SLOT
    data = layout.ljust(size, b"\0")
    base = lifecycle_target.IMAGE_MANIFEST_BASE + size
    # The composition may place the object inside a larger read-only load.
    blob = _elf(base - size, bytes(size) + data + bytes(size))
    digest = hashlib.sha256(blob).hexdigest()
    report = supervisor_image.verify(root, blob, image_sha256=digest, address=base, size=size)
    ensure(report == {
        "image_sha256": digest,
        "production_manifest": {name: hashlib.sha256(raw).hexdigest() for name, raw in snapshot.items()},
        "expected_manifest_sha256": hashlib.sha256(layout).hexdigest(),
        "manifest_load": {"base": base, "bytes": size, "permissions": "r",
                          "sha256": hashlib.sha256(data).hexdigest()},
        "authenticated_boot": False,
        "production_admission": False,
    }, "binding did not retain the projected policy, image and physical reservation identities")


def physical_reservation() -> None:
    base = 0x80008000
    expected = b"policy"
    size = 16
    data = expected.ljust(size, b"\0")
    verify = supervisor_image._placed_manifest
    blob = _elf(base, data)
    ensure(verify(blob, address=base, size=size, expected=expected) == data,
           "a complete read-only reservation was rejected")
    controls = (
        (blob, base + 1, size),
        (blob, base, len(expected) - 1),
        (blob, base, size + 1),
        (blob, -1, size),
        (blob, True, size),
        (blob, base, True),
        (blob, package_artifacts.ADDRESS_LIMIT - size + 1, size),
        (_elf(base, b"POLICY".ljust(size, b"\0")), base, size),
        (_elf(base, data[:-1] + b"\x01"), base, size),
        (_elf(base, data[:-1]), base, size),
        (_elf(base, data, writable=True), base, size),
        (_elf(base, data, executable=True), base, size),
    )
    for number, (candidate, address, reserved) in enumerate(controls):
        try:
            verify(candidate, address=address, size=reserved, expected=expected)
        except ValueError:
            continue
        raise AssertionError(f"invalid reservation control {number} did not refuse")


def wrong_image_identity() -> None:
    blob = _elf(0x80008000, b"policy")
    with patch.object(supervisor, "checked_manifest") as reader:
        try:
            supervisor_image.verify(TOOLS.parent, blob, image_sha256="0" * 64,
                                    address=0x80008000, size=16)
        except ValueError as error:
            ensure("declared image identity" in str(error), "wrong image received an unrelated refusal")
        else:
            raise AssertionError("wrong image identity did not refuse")
        ensure(reader.call_count == 0, "image substitution reached the checked-layout reader")


def cases() -> list[Case]:
    return [
        Case("checked M8a projections bind the full placed manifest", checked_binding),
        Case("manifest physical reservation requires exact extent, padding and read-only load", physical_reservation),
        Case("manifest binding refuses a different image identity", wrong_image_identity),
    ]

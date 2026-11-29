# SPDX-License-Identifier: Apache-2.0
"""Controls for exporting the complete standalone copy-service byte map."""

from collections.abc import Callable
from hashlib import sha256
from typing import Any

from tests.harness import Case, ensure
from vos import composition_copy, copy_envelope

BASE = 0x80000000
NOP = bytes.fromhex("13000000")


def _fixture() -> tuple[str, copy_envelope.ElfImage, dict[str, Any]]:
    # The recorded development image has a caller prefix and suffix outside the member population.
    harness = copy_envelope.ElfImage(BASE, BASE, NOP * 11, BASE + 0x1000, bytes(8), ())
    groups = (
        ("compiled C", ("vos_copy_internal",)),
        ("src/atomic_target.s", ("vos_copy_init", "vos_copy_init_generation", "vos_copy_submit",
                                 "vos_copy_submit_batch", "vos_copy_take", "vos_copy_prepare_sleep")),
        ("src/notification_target.s", ("vos_copy_notify", "vos_copy_poll")),
    )
    source: list[str] = []
    ranges: dict[str, Any] = {}
    address = BASE + 4
    for group, names in groups:
        start = address
        symbols: dict[str, int] = {}
        for name in names:
            source.append(f"{name}: nop")
            symbols[name] = address
            address += 4
        ranges[group] = {"start": start, "end_exclusive": address, "bytes": address - start,
                         "sha256": sha256(NOP * len(names)).hexdigest(), "vos_copy_symbols": symbols}
    return "\n".join(source), harness, ranges


def _refused(action: Callable[[], object], phrase: str) -> None:
    try:
        action()
    except ValueError as error:
        ensure(phrase in str(error), str(error))
    else:
        raise AssertionError(f"expected copy development export refusal: {phrase}")


def _complete_population() -> None:
    stream, harness, ranges = _fixture()
    result = composition_copy._assemble(stream, harness, ranges)
    code = NOP * 9
    ensure(result["regions"] == [{"offset": 0, "length": len(code), "permissions": "rx",
                                  "sha256": sha256(code).hexdigest(), "hex": code.hex()}],
           "only the compiled member and its two adapters enter the byte map")
    ensure(result["public_entry_offsets"] == {
        "vos_copy_init": 4, "vos_copy_init_generation": 8, "vos_copy_submit": 12,
        "vos_copy_submit_batch": 16, "vos_copy_take": 20, "vos_copy_prepare_sleep": 24,
        "vos_copy_notify": 28, "vos_copy_poll": 32,
    }, "the member-relative offsets match the eight retained ABI symbols")


def _refuses_stream_changes() -> None:
    stream, harness, ranges = _fixture()
    for different in (stream.replace("nop", "ret", 1), stream.rsplit("\n", 1)[0],
                      stream + "\n.data\n.word 0"):
        _refused(lambda different=different: composition_copy._assemble(different, harness, ranges),
                 "differs from retained RX bytes or adds data")
    _refused(lambda: composition_copy._assemble(stream + "\nvos_copy_extra:", harness, ranges),
             "symbol population differs")


def _contiguous_population() -> None:
    stream, harness, ranges = _fixture()
    item = ranges["src/notification_target.s"]
    item["start"] += 4
    item["end_exclusive"] += 4
    item["vos_copy_symbols"] = {name: address + 4 for name, address in item["vos_copy_symbols"].items()}
    _refused(lambda: composition_copy._assemble(stream, harness, ranges), "must be contiguous")


def cases() -> list[Case]:
    return [Case("complete-development-member-without-caller", _complete_population),
            Case("changed-omitted-data-and-symbol-refusals", _refuses_stream_changes),
            Case("noncontiguous-retained-population-refusal", _contiguous_population)]

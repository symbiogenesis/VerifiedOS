# SPDX-License-Identifier: Apache-2.0
"""Controls for exporting the complete standalone copy-service byte map."""

import tempfile
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tests.harness import Case, ensure
from vos import composer, composition_copy, copy_envelope, image, package_artifacts
from vos.copy_package_sources import ADAPTERS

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


def _translated_placements() -> None:
    stream, harness, ranges = _fixture()
    bases = [BASE + 0x10000, BASE + 0x20000]
    original = composition_copy._assemble(stream, harness, ranges)
    placed = composition_copy._assemble(stream, harness, ranges, bases)
    ensure(placed == {**original, "checked_code_bases": bases},
           "translated placements preserve every byte and the public member offsets")
    for invalid in ((-4,), (BASE + 1,), (BASE + 4,), (bases[0], bases[0]),
                    (package_artifacts.ADDRESS_LIMIT - 4,)):
        _refused(lambda invalid=invalid: composition_copy._assemble(stream, harness, ranges, invalid),
                 "distinct translated 32-bit instruction boundaries")


def _address_sensitive_emission() -> None:
    stream, harness, ranges = _fixture()
    absolute = (BASE + 4).to_bytes(4, "little")
    changed = replace(harness, text=harness.text[:4] + absolute + harness.text[8:])
    ranges["compiled C"]["sha256"] = sha256(absolute).hexdigest()
    stream = stream.replace("vos_copy_internal: nop", "vos_copy_internal: .word vos_copy_internal")
    composition_copy._assemble(stream, changed, ranges)
    _refused(lambda: composition_copy._assemble(stream, changed, ranges, (BASE + 0x10000,)),
             "changes RX bytes, sections or symbol offsets")


def _archive(root: Path) -> tuple[Path, Path, str]:
    stream, harness, ranges = _fixture()
    archive = root / "native"
    prepared = archive / "prepared"
    lines = stream.splitlines()
    adapter_digests: dict[str, str] = {}
    for name, group in zip(ADAPTERS, (lines[1:7], lines[7:]), strict=True):
        path = prepared / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ("\n".join(group) + "\n").encode()
        path.write_bytes(raw)
        adapter_digests[name] = sha256(raw).hexdigest()
    record = composer.canonical_bytes({"outputs": adapter_digests})
    (prepared / "source-record.json").write_bytes(record)
    for number in (1, 2):
        directory = archive / f"standalone-{number}"
        directory.mkdir()
        image.write_elf(directory / "standalone-notification.elf", [
            image.Section(".text", harness.text_base, bytearray(harness.text), executable=True),
            image.Section(".data", harness.data_base, bytearray(harness.data), writable=True),
        ], {}, harness.entry)
    compiled = archive / "standalone-2" / "direct.s"
    compiled.write_bytes((lines[0] + "\n").encode())
    elf = compiled.with_name("standalone-notification.elf")
    report = composer.canonical_bytes({
        "qualified_producer": False, "installed_entry": None, "production_admission": False,
        "source_record_sha256": sha256(record).hexdigest(), "adapters": adapter_digests,
        "assembled_member_ranges_in_harness": ranges,
        "artifacts": {path.name: sha256(path.read_bytes()).hexdigest() for path in (compiled, elf)},
    })
    receipt = root / composition_copy.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(report)
    manifest = composer.canonical_bytes({
        "files": {receipt.name: {"path": receipt.name, "sha256": sha256(report).hexdigest(), "bytes": len(report)}},
    })
    receipt.with_name("manifest.json").write_bytes(manifest)
    return archive, compiled, sha256(manifest).hexdigest()


def _raw_code_handoff() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-copy-code-") as directory:
        root = Path(directory).resolve()
        archive, _compiled, manifest_digest = _archive(root)
        relative = "out/member.bin"
        output = root / relative
        with patch.object(composition_copy, "MANIFEST_SHA256", manifest_digest):
            inventory = composition_copy.export(root, archive)
            report = composition_copy.export(root, archive, code_object=relative)
            expected = NOP * 9
            ensure(output.read_bytes() == expected, "materialization preserves the whole raw code population")
            ensure(report == {**inventory, "code_object": {
                "path": relative, "bytes": len(expected), "sha256": sha256(expected).hexdigest(),
            }}, "transport reference adds only path, length and digest to the unqualified export")
            ensure(composition_copy.export(root, archive, check_code_object=relative) == report,
                   "read-only replay binds the same object identity")
            bases = [BASE + 0x10000, BASE + 0x20000]
            ensure(composition_copy.export(root, archive, check_code_object=relative,
                                           check_placements=bases) == {**report, "checked_code_bases": bases},
                   "translated checks bind the same raw transport object")
            changed = bytes([expected[0] ^ 1]) + expected[1:]
            output.write_bytes(changed)
            _refused(lambda: composition_copy.export(root, archive, check_code_object=relative),
                     "code object differs from retained RX bytes")
            ensure(output.read_bytes() == changed, "replay refusal preserves existing code object bytes")


def _raw_code_publication_refusals() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-copy-code-refusals-") as directory:
        root = Path(directory).resolve()
        archive, compiled, manifest_digest = _archive(root)
        output = root / "out/member.bin"
        output.parent.mkdir()
        output.write_bytes(b"prior")
        baseline = compiled.read_bytes()
        write_bytes = Path.write_bytes

        def drift(path: Path, data: bytes) -> int:
            if path.name.startswith(f".{output.name}."):
                write_bytes(compiled, baseline + b" ")
            return write_bytes(path, data)

        def substitute(path: Path, data: bytes) -> int:
            if path.name.startswith(f".{output.name}."):
                data = bytes([data[0] ^ 1]) + data[1:]
            return write_bytes(path, data)

        with patch.object(composition_copy, "MANIFEST_SHA256", manifest_digest):
            with patch.object(Path, "write_bytes", substitute):
                _refused(lambda: composition_copy.export(root, archive, code_object="out/member.bin"),
                         "pending copy development code object differs")
            ensure(output.read_bytes() == b"prior", "a substituted staging write preserves the previous code object")
            with patch.object(Path, "write_bytes", drift):
                _refused(lambda: composition_copy.export(root, archive, code_object="out/member.bin"),
                         "input changed during export")
            ensure(output.read_bytes() == b"prior", "drift during staging preserves the previous code object")
            compiled.write_bytes(baseline)
            alias = root / "out/aliased.bin"
            alias.hardlink_to(compiled)
            _refused(lambda: composition_copy.export(root, archive, code_object="out/aliased.bin"),
                     "would overwrite an input")
            _refused(lambda: composition_copy.export(root, archive, code_object="outside.bin"),
                     "unredirected path under out/")
            ensure(alias.samefile(compiled) and compiled.read_bytes() == baseline,
                   "output alias refusal preserves the original input")


def cases() -> list[Case]:
    return [Case("complete-development-member-without-caller", _complete_population),
            Case("changed-omitted-data-and-symbol-refusals", _refuses_stream_changes),
            Case("noncontiguous-retained-population-refusal", _contiguous_population),
            Case("translated-placements-preserve-retained-bytes", _translated_placements),
            Case("translated-placement-refuses-address-sensitive-bytes", _address_sensitive_emission),
            Case("publish-and-replay-development-code-object", _raw_code_handoff),
            Case("refuse-code-publication-drift-and-alias", _raw_code_publication_refusals)]

# SPDX-License-Identifier: Apache-2.0
"""Controls for exporting the complete standalone copy-service byte map."""

import contextlib
import io
import json
import struct
import tempfile
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tests.harness import Case, ensure
from tests.test_package_artifacts import fixture_request
from vos import (
    composer,
    composition_copy,
    copy_envelope,
    fixed_composition,
    image,
    package_artifacts,
)
from vos.cli import composer as composer_cli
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


def _composed_fixture(root: Path, base: int, code: bytes, offsets: dict[str, int],
                      *, name: str = "copy-service", entry: int | None = None,
                      extra_region: str | None = None,
                      caller_initializer_class: int = 0) -> composition_copy.ComposedImage:
    request, _ = fixture_request(root, name)
    manifest = request["manifest"]
    old_code = manifest["regions"][0]["object"]["sha256"]
    reference = {"sha256": sha256(code).hexdigest(), "bytes": len(code)}
    code_path = f"inputs/{reference['sha256']}.bin"
    (root / code_path).write_bytes(code)
    request["objects"] = [item for item in request["objects"] if item["sha256"] != old_code]
    request["objects"].append({**reference, "path": code_path})
    manifest["regions"][0]["object"] = reference
    manifest["entry"] = offsets["vos_copy_notify"] if entry is None else entry
    if extra_region is None:
        removed = manifest["regions"].pop()
        request["objects"] = [item for item in request["objects"] if item["sha256"] != removed["object"]["sha256"]]
    else:
        manifest["regions"][1]["kind"] = extra_region
    manifest["exports"] = [{"name": key, "offset": value} for key, value in offsets.items()]
    (root / "member.json").write_bytes(package_artifacts.canonical(request))
    artifact = package_artifacts.read_request(root, "member.json")
    caller_request, _ = fixture_request(root, "development-caller")
    caller_request["manifest"]["regions"][1]["memory_class"] = caller_initializer_class
    (root / "development-caller.json").write_bytes(package_artifacts.canonical(caller_request))
    caller = package_artifacts.read_request(root, "development-caller.json")
    composed = composition_copy.ComposedImage("composition.json", "out/store", "out/image.elf")
    package_artifacts.store(root / composed.store, caller)
    package_artifacts.store(root / composed.store, artifact)
    memory = [{"base": BASE, "size": 0x40000, "memory_class": 0, "writable": True, "executable": True}]
    if caller_initializer_class == 1:
        memory = [{"base": BASE, "size": 0x100, "memory_class": 0, "writable": False, "executable": True},
                  {"base": BASE + 0x100, "size": 8, "memory_class": 1, "writable": True, "executable": False},
                  {"base": base, "size": 0x10000, "memory_class": 0, "writable": False, "executable": True}]
    recipe = {"schema_version": 1, "context": manifest["context"],
              "packages": [{"artifact": caller.identity, "base": BASE},
                           {"artifact": artifact.identity, "base": base}],
              "memory": memory, "entry": caller.identity}
    (root / composed.recipe).write_bytes(package_artifacts.canonical(recipe))
    fixed_composition.compose(root, composed.recipe, composed.store, composed.path)
    return composed


def _composed_image_binding() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-copy-composed-") as directory:
        root = Path(directory).resolve()
        archive, _compiled, manifest_digest = _archive(root)
        code = NOP * 9
        offsets = {name: index * 4 for index, name in enumerate(copy_envelope.PUBLIC_ENTRIES, start=1)}
        with patch.object(composition_copy, "MANIFEST_SHA256", manifest_digest):
            for base, entry in ((BASE + 0x10000, "vos_copy_notify"), (BASE + 0x20000, "vos_copy_take")):
                composed = _composed_fixture(root, base, code, offsets, entry=offsets[entry])
                elf = (root / composed.path).read_bytes()
                report = composition_copy.export(root, archive, check_placements=(base,), composed_image=composed)
                binding = report["composed_image"]
                ensure(isinstance(binding, dict) and binding["image"]["sha256"] == sha256(elf).hexdigest()
                       and binding["copy_service"]["code_base"] == base
                       and binding["copy_service"]["code_bytes"] == len(code)
                       and binding["copy_service"]["code_sha256"] == sha256(code).hexdigest()
                       and binding["copy_service"]["declared_entry"] == {
                           "name": entry, "address": base + offsets[entry]}
                       and binding["copy_service"]["public_abi_addresses"] == {
                           key: base + offset for key, offset in offsets.items()},
                       "complete loaded bytes, public ABI and the declared entry bind to the checked composed ELF")
                ensure(report["installed_entry"] is None and report["qualified_producer"] is False
                       and report["production_admission"] is False and (root / composed.path).read_bytes() == elf,
                       "read-only checking preserves the candidate and unresolved acceptance flags")
                ensure(isinstance(binding, dict) and "static_storage" not in binding,
                       "class attribution requires a checked configuration")
                _refused(lambda composed=composed: composition_copy.export(root, archive, composed_image=composed),
                         "lacks a retained placement replay")


def _composed_image_refusals() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-copy-composed-refusals-") as directory:
        root = Path(directory).resolve()
        archive, _compiled, manifest_digest = _archive(root)
        code, base = NOP * 9, BASE + 0x10000
        offsets = {name: index * 4 for index, name in enumerate(copy_envelope.PUBLIC_ENTRIES, start=1)}
        examples = (
            (b"\0" + code[1:], offsets, "copy-service", "differs from retained development bytes"),
            (code, {**offsets, "vos_copy_take": 0}, "copy-service", "differ from retained public ABI"),
            (code, {**offsets, "private-stage": 0}, "copy-service", "differ from retained public ABI"),
            (code, offsets, "different-service", "requires one named copy-service package"),
        )
        with patch.object(composition_copy, "MANIFEST_SHA256", manifest_digest):
            for changed_code, changed_offsets, name, diagnostic in examples:
                candidate = _composed_fixture(root, base, changed_code, changed_offsets, name=name)
                _refused(lambda candidate=candidate: composition_copy.export(
                    root, archive, check_placements=(base,), composed_image=candidate), diagnostic)
            for region in ("initializer", "rodata"):
                extended = _composed_fixture(root, base, code, offsets, extra_region=region)
                _refused(lambda extended=extended: composition_copy.export(
                    root, archive, check_placements=(base,), composed_image=extended),
                    "load population must be the single retained RX region")
            internal_entry = _composed_fixture(root, base, code, offsets, entry=0)
            _refused(lambda: composition_copy.export(root, archive, check_placements=(base,),
                                                     composed_image=internal_entry),
                     "entry must be a retained public ABI entry")
            candidate = _composed_fixture(root, base, code, offsets)
            elf_path = root / candidate.path
            changed_elf = bytearray(elf_path.read_bytes())
            first_phdr = struct.unpack_from("<Q", changed_elf, 32)[0]
            member_phdr = first_phdr + 2 * image.PHDR_SIZE
            struct.pack_into("<I", changed_elf, member_phdr + 4, image.PF_R | image.PF_W | image.PF_X)
            elf_path.write_bytes(changed_elf)
            _refused(lambda: composition_copy.export(root, archive, check_placements=(base,),
                                                     composed_image=candidate), "bytes or permissions differ")
            ensure(elf_path.read_bytes() == changed_elf, "read-only refusal preserves candidate bytes")


def _target_configuration_binding() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-copy-config-") as directory:
        root = Path(directory).resolve()
        archive, _compiled, manifest_digest = _archive(root)
        code, base = NOP * 9, BASE + 0x10000
        offsets = {name: index * 4 for index, name in enumerate(copy_envelope.PUBLIC_ENTRIES, start=1)}
        candidate = _composed_fixture(root, base, code, offsets, caller_initializer_class=1)
        configuration = "model-config.json"
        path = root / configuration
        composed = replace(candidate, configuration=configuration)

        def region(address: int, size: int, memory_class: str, *, writable: bool) -> dict[str, object]:
            return {"base": {"value": hex(address)}, "size": {"value": hex(size)}, "attributes": {
                "mem_type": "MainMemory", "memory_class": {"Some": memory_class},
                "writable": writable, "executable": not writable}}

        def config(initializer_class: str) -> bytes:
            return composer.canonical_bytes({"memory": {"regions": [
                region(BASE, 0x100, "FirstClass", writable=False),
                region(BASE + 0x100, 8, initializer_class, writable=True),
                region(base, 0x10000, "FirstClass", writable=False)]}})

        original = config("SecondClass")
        path.write_bytes(original)
        with patch.object(composition_copy, "MANIFEST_SHA256", manifest_digest):
            args = ["export-staged-copy", str(archive), "--configuration", configuration]
            with patch.object(composer_cli.corpus, "find_root", return_value=root):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    ensure(composer_cli.main(args) == 1, "a configuration needs a composed image")
                ensure("--configuration requires --check-composed" in output.getvalue(), "named CLI refusal")
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    status = composer_cli.main([*args, "--check-placement", hex(base), "--check-composed",
                                                candidate.recipe, candidate.store, candidate.path])
                ensure(status == 0, output.getvalue())
                binding = json.loads(output.getvalue())["composed_image"]
                ensure(binding["configuration"] == {"path": configuration, "sha256": sha256(original).hexdigest()},
                       "the CLI binds the exact target configuration")
                member = binding["copy_service"]
                ensure(member["code_memory_class"] == 0 and member["reservation"] == {"base": base, "bytes": 272},
                       "the checked RX class and full package reservation supply distinct operands")
                storage = binding["static_storage"]
                header = struct.unpack_from("<IIQQQQQQ", (root / candidate.path).read_bytes(), image.EHDR_SIZE)
                ensure(storage["loaded_bytes_by_memory_class"] == {
                    "FirstClass": {"code": header[5] + len(code), "rodata": 0, "initializer": 0},
                    "SecondClass": {"code": 0, "rodata": 0, "initializer": 8},
                }, "code and initializer use their own physical classes and exclude unloaded reservation gaps")
                caller = json.loads((root / candidate.recipe).read_bytes())["entry"]
                ensure(storage["package_reservations"] == {
                    "copy-service": {"artifact": member["artifact"], "base": base, "bytes": 272},
                    "development-caller": {"artifact": caller, "base": BASE, "bytes": 272},
                }, "each checked package keeps its untranslated size and concrete reservation address")

            def export() -> dict[str, object]:
                return composition_copy.export(root, archive, check_placements=(base,), composed_image=composed)

            path.write_bytes(config("FirstClass"))
            _refused(export, "incompatible physical memory class")
            path.write_bytes(original)
            validate = fixed_composition.validate

            def drift(
                checkout: Path, recipe: str, store: str, image_path: str, *,
                check_members: Callable[[tuple[package_artifacts.Placement, ...]], None] | None = None,
            ) -> dict[str, object]:
                report = validate(checkout, recipe, store, image_path, check_members=check_members)
                path.write_bytes(config("FirstClass"))
                return report

            with patch.object(fixed_composition, "validate", drift):
                _refused(export, "input changed during export")


def cases() -> list[Case]:
    return [Case("complete-development-member-without-caller", _complete_population),
            Case("changed-omitted-data-and-symbol-refusals", _refuses_stream_changes),
            Case("noncontiguous-retained-population-refusal", _contiguous_population),
            Case("translated-placements-preserve-retained-bytes", _translated_placements),
            Case("translated-placement-refuses-address-sensitive-bytes", _address_sensitive_emission),
            Case("publish-and-replay-development-code-object", _raw_code_handoff),
            Case("refuse-code-publication-drift-and-alias", _raw_code_publication_refusals),
            Case("bind-complete-copy-code-and-abi-to-two-composed-images", _composed_image_binding),
            Case("refuse-composed-copy-load-entry-exports-permissions-and-member-substitution",
                 _composed_image_refusals),
            Case("bind-composed-copy-layout-to-the-target-configuration", _target_configuration_binding)]

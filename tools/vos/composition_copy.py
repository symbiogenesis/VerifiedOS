# SPDX-License-Identifier: Apache-2.0
"""Reassemble the complete retained copy-service development product without its caller."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any, Final, NotRequired, TypedDict

from vos import asm, compiler_diff, copy_envelope, fixed_boot, fixed_composition, package_artifacts
from vos import composition as production
from vos.atomic import atomic_path
from vos.copy_package_sources import ADAPTERS

RECEIPT: Final = (
    "docs/implementation/retained-evidence/holdfast-q25bb-standalone-assembly-20261125/report.json"
)
MANIFEST_SHA256: Final = "566158ee04d4b70fbd5a54928357a98d1f0945c16da5ffa1f3ba94b5b294d34b"


@dataclass(frozen=True)
class ComposedImage:
    recipe: str
    store: str
    path: str
    configuration: str | None = None


def _object(path: Path, raw: bytes) -> dict[str, Any]:
    value = production._decode_json(path, raw)
    if not isinstance(value, dict):
        raise production.CompositionError(f"copy development evidence must be an object: {path}")
    return value


def _capture(inputs: dict[Path, bytes], path: Path, expected: str | None = None) -> bytes:
    if path.resolve() != path or not path.is_file():
        raise production.CompositionError(f"copy development input must be an unredirected file: {path}")
    data = path.read_bytes()
    if expected is not None and production.digest(data) != expected:
        raise production.CompositionError(f"copy development input differs from its retained digest: {path}")
    inputs[path] = data
    return data


class _CodeRegion(TypedDict):
    offset: int
    length: int
    permissions: str
    sha256: str
    hex: str


class _Layout(TypedDict):
    comparison_base: int
    regions: list[_CodeRegion]
    members: dict[str, dict[str, int | str]]
    public_entry_offsets: dict[str, int]
    checked_code_bases: NotRequired[list[int]]


def _assemble(stream: str, harness: copy_envelope.ElfImage,
              ranges: dict[str, Any], check_placements: Sequence[int] = ()) -> _Layout:
    extents, entries = copy_envelope.validate_member_ranges(harness, ranges)
    ordered = [extents[name] for name in copy_envelope.MEMBER_GROUPS]
    if any(left.end_exclusive != right.start for left, right in pairwise(ordered)):
        raise production.CompositionError("copy development member extents must be contiguous in recipe order")
    start, end = ordered[0].start, ordered[-1].end_exclusive
    assembler = asm.Assembler(stream, "copy-service development export", text_base=start,
                              data_base=harness.data_base)
    (text, data), symbols, _ = assembler.assemble()
    executable = bytes(text.data)
    expected = harness.text[start - harness.text_base:end - harness.text_base]
    if executable != expected or data.data or any(section != ".text" for section, _ in symbols.values()):
        raise production.CompositionError("complete copy development emission differs from retained RX bytes or adds data")
    expected_symbols = {name: (".text", address)
                        for member in ordered for name, address in member.symbols.items()}
    if {name: symbol for name, symbol in symbols.items() if name.startswith("vos_copy_")} != expected_symbols:
        raise production.CompositionError("copy development symbol population differs from the retained emission")
    layout: _Layout = {
        "comparison_base": start,
        "regions": [{"offset": 0, "length": len(executable), "permissions": "rx",
                     "sha256": production.digest(executable), "hex": executable.hex()}],
        "members": {member.label: {"offset": member.start - start, "length": member.size,
                                  "sha256": member.sha256} for member in ordered},
        "public_entry_offsets": {name: address - start for address, name in entries.items()},
    }
    if check_placements:
        bases = list(check_placements)
        if (any(type(base) is not int or base < 0 or base % 4
                or base + len(executable) > package_artifacts.ADDRESS_LIMIT for base in bases)
                or len(set(bases)) != len(bases) or start in bases):
            raise production.CompositionError(
                "copy development placements must be distinct translated 32-bit instruction boundaries "
                "inside the physical address range")
        for base in bases:
            translated = asm.Assembler(stream, "copy-service development placement", text_base=base,
                                       data_base=harness.data_base)
            (placed_text, placed_data), placed_symbols, _ = translated.assemble()
            expected_placement = {name: (section, base + address - start)
                                  for name, (section, address) in symbols.items()}
            if (placed_text.data != executable or placed_data.data
                    or placed_symbols != expected_placement):
                raise production.CompositionError(
                    f"copy development placement at {base:#x} changes RX bytes, sections or symbol offsets")
        layout["checked_code_bases"] = bases
    return layout


def _stable(inputs: dict[Path, bytes]) -> None:
    for path, raw in inputs.items():
        if path.resolve() != path or path.read_bytes() != raw:
            raise production.CompositionError(f"copy development input changed during export: {path}")


def _code_path(root: Path, relative: str, inputs: dict[Path, bytes]) -> Path:
    path = production._path(root, relative)
    if (path == root / "out" or not path.is_relative_to(root / "out")
            or path != (root / relative).absolute()):
        raise production.CompositionError("copy development code object must be an unredirected path under out/")
    if path in inputs or (path.exists() and any(path.samefile(source) for source in inputs)):
        raise production.CompositionError("copy development code object would overwrite an input")
    return path


def _matches_code(path: Path, code: bytes) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return stream.read(len(code) + 1) == code


def _publish_code(root: Path, output: str, code: bytes, inputs: dict[Path, bytes]) -> None:
    path = _code_path(root, output, inputs)
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_path(path) as pending:
        pending.write_bytes(code)
        if not _matches_code(pending, code):
            raise production.CompositionError("pending copy development code object differs from the retained bytes")
        _stable(inputs)
        _code_path(root, output, inputs)


def _static_storage(placements: tuple[package_artifacts.Placement, ...]) -> dict[str, object]:
    loaded = [{"code": 0, "rodata": 0, "initializer": 0} for _ in range(2)]
    reservations = {}
    for placement in placements:
        reservations[placement.artifact.package_id] = {
            "artifact": placement.artifact.identity, "base": placement.base, "bytes": placement.span,
        }
        for section, declared in zip(placement.sections, placement.artifact.document()["regions"], strict=True):
            loaded[declared["memory_class"]][declared["kind"]] += len(section.data)
    return {"loaded_bytes_by_memory_class": dict(zip(("FirstClass", "SecondClass"), loaded, strict=True)),
            "package_reservations": reservations}


def _bind_composed(root: Path, composed: ComposedImage, layout: _Layout,
                   inputs: dict[Path, bytes]) -> dict[str, object]:
    region = layout["regions"][0]
    executable = bytes.fromhex(region["hex"])
    permitted = {layout["comparison_base"], *layout.get("checked_code_bases", [])}
    member: dict[str, object] = {}
    static_storage: dict[str, object] = {}
    configuration = None
    memory = None
    if composed.configuration is not None:
        path = fixed_composition._path(root, composed.configuration)
        snapshot = _capture(inputs, path)
        memory = fixed_boot._memory(snapshot)
        configuration = {"path": composed.configuration, "sha256": production.digest(snapshot)}

    def check_members(placements: tuple[package_artifacts.Placement, ...]) -> None:
        matches = [placement for placement in placements if placement.artifact.package_id == "copy-service"]
        if len(matches) != 1:
            raise production.CompositionError("copy development image requires one named copy-service package")
        placement = matches[0]
        if len(placement.sections) != 1 or not placement.sections[0].executable:
            raise production.CompositionError("composed copy-service load population must be the single retained RX region")
        code, = placement.sections
        if code.data != executable:
            raise production.CompositionError("composed copy-service RX region differs from retained development bytes")
        if code.addr not in permitted:
            raise production.CompositionError("composed copy-service code base lacks a retained placement replay")
        expected = {name: code.addr + offset for name, offset in layout["public_entry_offsets"].items()}
        if dict(placement.exports) != expected:
            raise production.CompositionError("composed copy-service code exports differ from retained public ABI")
        entry = next((name for name, address in expected.items() if address == placement.entry), None)
        if entry is None:
            raise production.CompositionError("composed copy-service entry must be a retained public ABI entry")
        member.update(artifact=placement.artifact.identity, code_base=code.addr, code_bytes=region["length"],
                      code_sha256=region["sha256"], public_abi_addresses=expected,
                      declared_entry={"name": entry, "address": placement.entry})
        if memory is not None:
            package_artifacts.validate_memory(placements, memory)
            declared, = placement.artifact.document()["regions"]
            member.update(code_memory_class=declared["memory_class"],
                          reservation={"base": placement.base, "bytes": placement.span})
            static_storage.update(_static_storage(placements))

    binding = fixed_composition.validate(root, composed.recipe, composed.store, composed.path,
                                         check_members=check_members)
    result = {"recipe": composed.recipe, "recipe_sha256": binding["recipe_sha256"], "image": binding["image"],
              "copy_service": member}
    if configuration is not None:
        result["configuration"] = configuration
        result["static_storage"] = static_storage
    return result


def export(root: Path, archive: Path, *, code_object: str | None = None,
           check_code_object: str | None = None,
           check_placements: Sequence[int] = (),
           composed_image: ComposedImage | None = None) -> dict[str, object]:
    """Bind retained bytes, including translated bases, raw objects or a composed image when selected."""
    if code_object is not None and check_code_object is not None:
        raise production.CompositionError("choose whether to write or check the copy development code object")
    if composed_image is not None and (code_object is not None or check_code_object is not None):
        raise production.CompositionError("choose between a raw copy development code object and a composed image")
    root = root.resolve()
    archive = archive.absolute()
    inputs: dict[Path, bytes] = {}
    report_path = root / RECEIPT
    manifest_path = report_path.with_name("manifest.json")
    manifest = _object(manifest_path, _capture(inputs, manifest_path, MANIFEST_SHA256))
    report_ref = manifest["files"]["report.json"]
    report_raw = _capture(inputs, report_path, report_ref["sha256"])
    if report_ref["path"] != report_path.name or report_ref["bytes"] != len(report_raw):
        raise production.CompositionError("copy development report differs from the retained manifest")
    report = _object(report_path, report_raw)
    if (report["qualified_producer"] is not False or report["installed_entry"] is not None
            or report["production_admission"] is not False):
        raise production.CompositionError("copy development receipt has an unexpected acceptance claim")

    prepared = archive / "prepared"
    record_path = prepared / "source-record.json"
    record = _object(record_path, _capture(inputs, record_path, report["source_record_sha256"]))
    for name, sha in record["outputs"].items():
        if Path(name).is_absolute() or ".." in Path(name).parts or "\\" in name:
            raise production.CompositionError(f"copy development prepared output escapes its directory: {name}")
        _capture(inputs, prepared / name, sha)
    if {name: record["outputs"][name] for name in ADAPTERS} != report["adapters"]:
        raise production.CompositionError("copy development adapter inputs differ from the assembly report")

    artifacts = {Path(path).name: sha for path, sha in report["artifacts"].items()}
    compiled = archive / "standalone-2" / "direct.s"
    compiled_raw = _capture(inputs, compiled, artifacts[compiled.name])
    streams = [compiled_raw, *(inputs[prepared / adapter] for adapter in ADAPTERS)]
    stream = "\n".join(compiler_diff.normalize(raw.decode("utf-8")) for raw in streams)
    replica_paths = [archive / f"standalone-{number}" / "standalone-notification.elf" for number in (1, 2)]
    first, second = [_capture(inputs, path, artifacts[path.name]) for path in replica_paths]
    if first != second:
        raise production.CompositionError("retained copy development harness replicas differ")
    layout = _assemble(stream, copy_envelope.read_elf(first), report["assembled_member_ranges_in_harness"],
                       check_placements)
    result: dict[str, object] = {
        "schema_version": 1,
        "kind": "retained-copy-development-export",
        "member": "copy-service",
        "assembly_receipt": {"path": RECEIPT, "sha256": production.digest(report_raw)},
        "source_record_sha256": report["source_record_sha256"],
        "compiler_stream_sha256": production.digest(compiled_raw),
        "adapter_sha256": report["adapters"],
        "comparison_harness_sha256": production.digest(first),
        **layout,
        "installed_entry": None,
        "qualified_producer": False,
        "production_admission": False,
    }
    if composed_image is not None:
        result["composed_image"] = _bind_composed(root, composed_image, layout, inputs)
    relative = code_object if code_object is not None else check_code_object
    if relative is None:
        _stable(inputs)
        return result
    region = layout["regions"][0]
    code = bytes.fromhex(region["hex"])
    if code_object is not None:
        _publish_code(root, code_object, code, inputs)
    else:
        _stable(inputs)
        if not _matches_code(_code_path(root, relative, inputs), code):
            raise production.CompositionError("copy development code object differs from retained RX bytes")
    result["code_object"] = {"path": relative, "bytes": region["length"], "sha256": region["sha256"]}
    return result

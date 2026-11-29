# SPDX-License-Identifier: Apache-2.0
"""Reassemble the complete retained copy-service development product without its caller."""

from itertools import pairwise
from pathlib import Path
from typing import Any, Final

from vos import asm, compiler_diff, copy_envelope
from vos import composition as production
from vos.copy_package_sources import ADAPTERS

RECEIPT: Final = (
    "docs/implementation/retained-evidence/holdfast-q25bb-standalone-assembly-20261125/report.json"
)
MANIFEST_SHA256: Final = "566158ee04d4b70fbd5a54928357a98d1f0945c16da5ffa1f3ba94b5b294d34b"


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


def _assemble(stream: str, harness: copy_envelope.ElfImage,
              ranges: dict[str, Any]) -> dict[str, object]:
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
    return {
        "comparison_base": start,
        "regions": [{"offset": 0, "length": len(executable), "permissions": "rx",
                     "sha256": production.digest(executable), "hex": executable.hex()}],
        "members": {member.label: {"offset": member.start - start, "length": member.size,
                                  "sha256": member.sha256} for member in ordered},
        "public_entry_offsets": {name: address - start for address, name in entries.items()},
    }


def export(root: Path, archive: Path) -> dict[str, object]:
    """Bind native retained bytes and return a composer-facing development byte map."""
    archive = archive.absolute()
    inputs: dict[Path, bytes] = {}
    report_path = root.resolve() / RECEIPT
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
    layout = _assemble(stream, copy_envelope.read_elf(first), report["assembled_member_ranges_in_harness"])
    for path, raw in inputs.items():
        if path.resolve() != path or path.read_bytes() != raw:
            raise production.CompositionError(f"copy development input changed during export: {path}")
    return {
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

# SPDX-License-Identifier: Apache-2.0
"""Immutable native package objects, translated placement and physical image joins.

[The fixed-package contract](../../docs/implementation/contracts/fixed-packages.md)
owns this host construction boundary. Object hashes bind bytes, not their source
correspondence or proof validity. Proof objects never become loadable regions.
"""

import hashlib
import json
import re
import stat
import struct
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from filelock import FileLock

from vos import image, schema
from vos.atomic import atomic_path
from vos.jsonutil import unique_object

SCHEMA = Path(__file__).resolve().parents[1] / "composer/fixed-package.schema.json"
ADDRESS_LIMIT = 1 << 36
MANIFEST_LIMIT = 1 << 20
COMPARE_CHUNK = 64 << 10
HASH = re.compile(r"[0-9a-f]{64}\Z")
NAME = re.compile(r"[a-z][a-z0-9-]{0,95}\Z")
EXPORT_NAME = re.compile(r"[a-z][a-z0-9_-]{0,95}\Z")


class PackageError(ValueError):
    """A fixed package cannot be read, reused, placed or joined to an image."""


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                       allow_nan=False) + "\n").encode("utf-8")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decode(data: bytes) -> dict[str, Any]:
    if len(data) > MANIFEST_LIMIT:
        raise PackageError("fixed package manifest exceeds its byte limit")
    try:
        raw = json.loads(data, object_pairs_hook=unique_object)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise PackageError(f"unreadable fixed package JSON: {error}") from error
    if not isinstance(raw, dict):
        raise PackageError("fixed package JSON must be an object")
    return cast("dict[str, Any]", raw)


def _hash(value: object) -> str:
    if not isinstance(value, str) or HASH.fullmatch(value) is None:
        raise PackageError("fixed package requires a lowercase SHA-256 identity")
    return value


def _reference(raw: object) -> tuple[str, int]:
    if (not isinstance(raw, dict) or set(raw) != {"sha256", "bytes"}
            or type(raw["bytes"]) is not int or not 0 < raw["bytes"] <= ADDRESS_LIMIT):
        raise PackageError("malformed fixed package object reference")
    return _hash(raw["sha256"]), raw["bytes"]


def _references(document: Mapping[str, Any]) -> dict[str, int]:
    values = [document["source_closure"], document["contract"],
              *(region["object"] for region in document["regions"]),
              document["proofs"]["derivation_template"], document["proofs"]["correspondence"],
              *document["proofs"]["hyperproperties"]]
    result: dict[str, int] = {}
    for raw in values:
        identity, size = _reference(raw)
        if identity in result and result[identity] != size:
            raise PackageError("one fixed object identity has inconsistent declared lengths")
        result[identity] = size
    return result


def _power_of_two(value: int) -> bool:
    return value > 0 and value & (value - 1) == 0


def _manifest(document: dict[str, Any]) -> dict[str, int]:
    try:
        schema.validate(SCHEMA, document)
    except ValueError as error:
        raise PackageError(f"fixed package schema: {error}") from error
    if type(document["schema_version"]) is not int:
        raise PackageError("fixed package schema version must be an integer")
    for value in document["context"].values():
        _hash(value)
    if NAME.fullmatch(document["package_id"]) is None:
        raise PackageError("invalid fixed package name")
    if not _power_of_two(document["alignment"]):
        raise PackageError("fixed package alignment must be a power of two")
    names: set[str] = set()
    extents: list[tuple[int, int]] = []
    code: list[tuple[int, int]] = []
    for region in document["regions"]:
        if NAME.fullmatch(region["name"]) is None:
            raise PackageError("invalid fixed package region name")
        if region["name"] in names:
            raise PackageError("duplicate fixed package region name")
        names.add(region["name"])
        _, size = _reference(region["object"])
        offset, alignment = region["offset"], region["alignment"]
        if (not _power_of_two(alignment) or document["alignment"] % alignment
                or offset % alignment or offset + size > document["span"]):
            raise PackageError("fixed package region alignment or extent differs from its span")
        if any(offset < end and start < offset + size for start, end in extents):
            raise PackageError("fixed package regions overlap")
        extents.append((offset, offset + size))
        if region["kind"] == "code":
            if offset % 4 or size % 4 or alignment < 4:
                raise PackageError("canonical fixed package code must contain aligned whole instructions")
            code.append((offset, offset + size))
    if document["entry"] % 4 or not any(start <= document["entry"] < end for start, end in code):
        raise PackageError("fixed package entry is outside aligned code")
    exported: set[str] = set()
    for item in document["exports"]:
        if EXPORT_NAME.fullmatch(item["name"]) is None:
            raise PackageError("invalid fixed package export name")
        if item["name"] in exported:
            raise PackageError("duplicate fixed package export name")
        exported.add(item["name"])
        if not any(start <= item["offset"] < end for start, end in extents):
            raise PackageError("fixed package export is outside its regions")
        if item["offset"] % 4 and any(start <= item["offset"] < end for start, end in code):
            raise PackageError("fixed package code export is not instruction aligned")
    proof_objects = {ref["sha256"] for ref in (
        document["proofs"]["derivation_template"], document["proofs"]["correspondence"],
        *document["proofs"]["hyperproperties"])}
    if any(region["object"]["sha256"] in proof_objects for region in document["regions"]):
        raise PackageError("fixed package proof objects cannot be loadable regions")
    return _references(document)


def _manifest_objects(identity: str, content: bytes, document: dict[str, Any]) -> dict[str, int]:
    wanted = _manifest(document)
    if content != canonical(document) or digest(content) != _hash(identity):
        raise PackageError("fixed package manifest content identity differs")
    return wanted


@dataclass(frozen=True)
class Artifact:
    identity: str
    manifest: bytes
    objects: tuple[tuple[str, bytes], ...]

    def document(self) -> dict[str, Any]:
        return _decode(self.manifest)

    @property
    def package_id(self) -> str:
        return str(self.document()["package_id"])

    def validate(self) -> dict[str, Any]:
        if not isinstance(self.manifest, bytes) or type(self.objects) is not tuple:
            raise PackageError("fixed artifact storage must be immutable bytes and tuples")
        document = self.document()
        self._validate_objects(_manifest_objects(self.identity, self.manifest, document))
        return document

    def _validate_objects(self, wanted: dict[str, int]) -> None:
        found: set[str] = set()
        for item in self.objects:
            if (type(item) is not tuple or len(item) != 2 or not isinstance(item[1], bytes)
                    or not isinstance(item[0], str) or item[0] in found):
                raise PackageError("malformed or duplicate fixed package object population")
            identity, data = item
            found.add(identity)
            if (identity not in wanted or len(data) != wanted[identity] or digest(data) != identity):
                raise PackageError("fixed package object digest or byte length differs")
        if found != wanted.keys():
            raise PackageError("fixed package object population is incomplete")


def _file_limit(path: Path, size: int | None) -> int:
    info = path.stat()
    if path.resolve() != path or not stat.S_ISREG(info.st_mode):
        raise PackageError(f"fixed package input must be an ordinary non-redirected file: {path}")
    limit = MANIFEST_LIMIT if size is None else size
    if info.st_size > limit or (size is not None and info.st_size != size):
        raise PackageError("fixed package object digest or byte length differs")
    return limit


def _ordinary_file(path: Path, *, size: int | None = None) -> bytes:
    limit = _file_limit(path, size)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or (size is not None and len(data) != size):
        raise PackageError("fixed package object digest or byte length differs")
    return data


def _same_file(path: Path, data: bytes) -> bool:
    """Compare exact bytes from a fresh file open with bounded readback storage."""
    _file_limit(path, len(data))
    chunk = memoryview(bytearray(min(COMPARE_CHUNK, len(data))))
    with path.open("rb") as stream:
        offset = 0
        while offset < len(data):
            part = chunk[:len(data) - offset]
            if stream.readinto(part) != len(part):
                raise PackageError("fixed package object digest or byte length differs")
            if not data.startswith(part, offset):
                return False
            offset += len(part)
        if stream.read(1):
            raise PackageError("fixed package object digest or byte length differs")
    return True


def _input(root: Path, relative: object) -> Path:
    if (not isinstance(relative, str) or not relative or "\\" in relative
            or Path(relative).is_absolute() or ".." in Path(relative).parts):
        raise PackageError("fixed package transport path must be checkout-relative")
    base = root.resolve()
    path = base / relative
    if not path.is_relative_to(base) or path.resolve() != path:
        raise PackageError("fixed package transport path escapes or redirects")
    return path


@dataclass(frozen=True)
class RequestSnapshot:
    artifact: Artifact
    files: tuple[tuple[Path, bytes], ...]

    def recheck(self) -> None:
        """Refuse changed request or transport bytes before import publication."""
        for path, contents in self.files:
            try:
                unchanged = _same_file(path, contents)
            except (OSError, PackageError) as error:
                raise PackageError("fixed package import input changed before publication") from error
            if not unchanged:
                raise PackageError("fixed package import input changed before publication")


def snapshot_request(root: Path, source: str) -> RequestSnapshot:
    """Keep exact request and transport snapshots beside the immutable artifact."""
    source_path = _input(root, source)
    source_bytes = _ordinary_file(source_path)
    request = _decode(source_bytes)
    if set(request) != {"manifest", "objects"} or not isinstance(request["manifest"], dict):
        raise PackageError("fixed package request requires manifest and object transports")
    document = request["manifest"]
    wanted = _manifest(document)
    transports = request["objects"]
    if not isinstance(transports, list) or len(transports) != len(wanted):
        raise PackageError("fixed package transport population differs from manifest")
    objects: dict[str, bytes] = {}
    files = {source_path: source_bytes}
    for transport in transports:
        if not isinstance(transport, dict) or set(transport) != {"path", "sha256", "bytes"}:
            raise PackageError("malformed fixed package object transport")
        identity, size = _reference({key: value for key, value in transport.items() if key != "path"})
        if identity not in wanted or wanted[identity] != size or identity in objects:
            raise PackageError("fixed package object transport identity differs or repeats")
        path = _input(root, transport["path"])
        if path.stat().st_size != size:
            raise PackageError("fixed package transport byte length differs")
        objects[identity] = _ordinary_file(path, size=size)
        files[path] = objects[identity]
    content = canonical(document)
    artifact = Artifact(digest(content), content, tuple(sorted(objects.items())))
    artifact._validate_objects(wanted)
    return RequestSnapshot(artifact, tuple(files.items()))


def read_request(root: Path, source: str) -> Artifact:
    """Read a transport request, excluding transport paths from content identity."""
    return snapshot_request(root, source).artifact


def _directory(path: Path, *, create: bool) -> None:
    for ancestor in reversed((path, *path.parents)):
        try:
            mode = ancestor.lstat().st_mode
        except FileNotFoundError:
            if not create:
                raise
            ancestor.mkdir()
            continue
        if not stat.S_ISDIR(mode) or ancestor.resolve() != ancestor:
            raise PackageError("fixed package store directories must not redirect")


def _publish(path: Path, data: bytes) -> None:
    if path.exists() or path.is_symlink():
        if not _same_file(path, data):
            raise PackageError("corrupt fixed package store object refuses publication")
        return
    with atomic_path(path) as pending:
        pending.write_bytes(data)


def store(directory: Path, artifact: Artifact, *, before_publish: Callable[[], None] | None = None) -> str:
    """Publish immutable content objects; corrupt retained bytes are never repaired."""
    artifact.validate()
    home = directory.absolute()
    _directory(home, create=True)
    lock = home / ".publish.lock"
    if lock.is_symlink() or lock.resolve() != lock:
        raise PackageError("fixed package store lock must not redirect")
    with FileLock(lock, timeout=30):
        if before_publish is not None:
            before_publish()
        _directory(home / "objects", create=True)
        _directory(home / "manifests", create=True)
        retained = home / "manifests" / f"{artifact.identity}.json"
        if retained.exists() or retained.is_symlink():
            # An existing root must still be complete; publishing the same
            # artifact cannot silently restore a missing retained object.
            load(home, artifact.identity)
            if before_publish is not None:
                before_publish()
            return artifact.identity
        # Preflight every existing destination before publishing any new object.
        outputs = [(home / "objects" / f"{identity}.bin", data) for identity, data in artifact.objects]
        outputs.append((home / "manifests" / f"{artifact.identity}.json", artifact.manifest))
        for path, data in outputs:
            if (path.exists() or path.is_symlink()) and not _same_file(path, data):
                raise PackageError("corrupt fixed package store object refuses publication")
        for path, data in outputs[:-1]:
            _publish(path, data)
        if before_publish is not None:
            before_publish()
        _publish(*outputs[-1])
    return artifact.identity


def load(directory: Path, identity: str) -> Artifact:
    return _load(directory, identity)[0]


def _load(directory: Path, identity: str, objects: dict[str, bytes] | None = None
          ) -> tuple[Artifact, dict[str, Any]]:
    """Load a manifest and share object bytes only within its store's current snapshot."""
    home = directory.absolute()
    _directory(home, create=False)
    _hash(identity)
    content = _ordinary_file(home / "manifests" / f"{identity}.json")
    document = _decode(content)
    wanted = _manifest_objects(identity, content, document)
    cached = {} if objects is None else objects
    for sha, size in wanted.items():
        if sha not in cached:
            data = _ordinary_file(home / "objects" / f"{sha}.bin", size=size)
            if digest(data) != sha:
                raise PackageError("fixed package object digest or byte length differs")
            cached[sha] = data
        elif len(cached[sha]) != size:
            raise PackageError("fixed package object digest or byte length differs")
    return Artifact(identity, content, tuple((sha, cached[sha]) for sha in sorted(wanted))), document


@dataclass(frozen=True)
class Placement:
    artifact: Artifact
    base: int
    sections: tuple[image.FixedSection, ...]
    entry: int
    exports: tuple[tuple[str, int], ...]

    @property
    def span(self) -> int:
        return int(self.artifact.document()["span"])

    def binding(self) -> dict[str, object]:
        return {"package_id": self.artifact.package_id, "artifact": self.artifact.identity,
                "base": self.base, "span": self.span, "entry": self.entry,
                "exports": dict(self.exports)}


def place(artifact: Artifact, base: int) -> Placement:
    return _place(artifact, base, artifact.validate())


def _place(artifact: Artifact, base: int, document: dict[str, Any]) -> Placement:
    if (type(base) is not int or base < 0 or base % document["alignment"]
            or base + document["span"] > ADDRESS_LIMIT):
        raise PackageError("fixed package placement alignment or address overflow")
    objects = dict(artifact.objects)
    sections = tuple(image.FixedSection(f".{document['package_id']}.{region['name']}",
        base + region["offset"], objects[region["object"]["sha256"]],
        writable=region["kind"] == "initializer", executable=region["kind"] == "code")
        for region in document["regions"])
    return Placement(artifact, base, sections, base + document["entry"],
                     tuple((item["name"], base + item["offset"]) for item in document["exports"]))


def _check_roster(placements: Sequence[Placement]) -> None:
    if not placements or len({item.artifact.package_id for item in placements}) != len(placements):
        raise PackageError("fixed package roster is empty or repeats a package identity")
    spans = [(item.base, item.base + item.span) for item in placements]
    for index, (start, end) in enumerate(spans):
        for other_start, other_end in spans[:index]:
            if start < other_end and other_start < end:
                raise PackageError("fixed package reserved spans overlap")


def _placements(placements: Sequence[Placement]) -> tuple[Placement, ...]:
    fresh = tuple(place(item.artifact, item.base) for item in placements)
    _check_roster(fresh)
    return fresh


@dataclass(frozen=True)
class MemoryRegion:
    base: int
    size: int
    memory_class: int
    writable: bool
    executable: bool


def validate_memory(placements: Sequence[Placement], regions: Sequence[MemoryRegion]) -> None:
    _validate_memory(_placements(placements), regions)


def _validate_memory(placements: Sequence[Placement], regions: Sequence[MemoryRegion]) -> None:
    for index, region in enumerate(regions):
        if (type(region.base) is not int or type(region.size) is not int
                or region.base < 0 or region.size <= 0 or region.base + region.size > ADDRESS_LIMIT
                or type(region.memory_class) is not int or region.memory_class not in (0, 1)
                or type(region.writable) is not bool or type(region.executable) is not bool):
            raise PackageError("invalid physical memory class region")
        if any(region.base < other.base + other.size and other.base < region.base + region.size
               for other in regions[:index]):
            raise PackageError("physical memory class regions overlap")
    for item in placements:
        for section, declared in zip(item.sections, item.artifact.document()["regions"], strict=True):
            homes = [region for region in regions if region.base <= section.addr
                     and section.addr + len(section.data) <= region.base + region.size]
            if (len(homes) != 1 or homes[0].memory_class != declared["memory_class"]
                    or (section.writable and not homes[0].writable)
                    or (section.executable and not homes[0].executable)):
                raise PackageError("fixed package region has incompatible physical memory class or permissions")


def verify_image(blob: bytes, placements: Sequence[Placement], *, expected_entry: int | None = None) -> None:
    """Check physical PT_LOAD effects and an optional caller-selected package entry."""
    _verify_image(blob, _placements(placements), expected_entry=expected_entry)


def _verify_image(blob: bytes, placements: Sequence[Placement], *, expected_entry: int | None) -> None:
    if len(blob) < image.EHDR_SIZE:
        raise PackageError("fixed package image is not an ELF64 RISC-V executable")
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", blob)
    if (header[0][:7] != b"\x7fELF\x02\x01\x01" or header[1] != image.ET_EXEC
            or header[2] != image.EM_RISCV or header[3] != 1 or header[8] != image.EHDR_SIZE
            or header[9] != image.PHDR_SIZE or not 0 < header[10] < 0xffff):
        raise PackageError("fixed package image is not a supported ELF64 RISC-V executable")
    if header[5] + header[10] * image.PHDR_SIZE > len(blob):
        raise PackageError("fixed package image program table is truncated")
    entries = {item.entry for item in placements}
    if header[4] not in entries:
        raise PackageError("fixed package image entry differs from declared package entries")
    if expected_entry is not None and (type(expected_entry) is not int or expected_entry not in entries
                                       or header[4] != expected_entry):
        raise PackageError("fixed package image entry differs from the selected package entry")
    expected = {section.addr: section for item in placements for section in item.sections}
    matched: set[int] = set()
    extents: list[tuple[int, int]] = []
    for index in range(header[10]):
        kind, flags, offset, virtual, physical, file_size, memory_size, alignment = struct.unpack_from(
            "<IIQQQQQQ", blob, header[5] + index * image.PHDR_SIZE)
        if kind != image.PT_LOAD:
            continue
        if (file_size > memory_size or offset + file_size > len(blob)
                or physical + memory_size > ADDRESS_LIMIT or virtual != physical
                or not _power_of_two(alignment) or offset % alignment != physical % alignment):
            raise PackageError("fixed package image load extent is invalid or truncated")
        if memory_size and any(physical < end and start < physical + memory_size for start, end in extents):
            raise PackageError("fixed package image load segments overlap")
        extents.append((physical, physical + memory_size))
        section = expected.get(physical)
        if section is None or len(section.data) != file_size or file_size != memory_size or physical in matched:
            raise PackageError("fixed package image load extent differs from declared regions")
        if flags != section.p_flags or not blob.startswith(section.data, offset):
            raise PackageError("fixed package image bytes or permissions differ from immutable artifact")
        matched.add(physical)
    if matched != expected.keys():
        raise PackageError("fixed package image omits a declared loadable region")


def observation_symbol(placements: Sequence[Placement]) -> tuple[str, int] | None:
    """Select one complete writable HTIF word from the immutable package exports."""
    selected = [(item, value) for item in placements for name, value in item.exports if name == "tohost"]
    if not selected:
        return None
    if len(selected) != 1:
        raise PackageError("fixed package observation requires one unambiguous tohost export")
    item, value = selected[0]
    homes = [section for section in item.sections if section.writable and not section.executable
             and section.addr <= value and value + 8 <= section.addr + len(section.data)]
    if value % 8 or len(homes) != 1:
        raise PackageError("fixed package tohost must cover an aligned writable initializer word")
    return homes[0].name, value


def _elf_symbols(blob: bytes) -> tuple[list[tuple[int, ...]], bytes, list[tuple[bytes, int, int, int]]]:
    def extent(offset: int, size: int) -> bytes:
        if offset + size > len(blob):
            raise PackageError("fixed package ELF symbol extent exceeds the image")
        return blob[offset:offset + size]

    def name(strings: bytes, offset: int) -> bytes:
        end = strings.find(b"\0", offset)
        if offset >= len(strings) or end < 0:
            raise PackageError("fixed package ELF symbol name is outside its string table")
        return strings[offset:end]

    if len(blob) < image.EHDR_SIZE:
        raise PackageError("fixed package ELF symbol binding requires an ELF header")
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", blob)
    shoff, shnum, shstrings = header[6], header[12], header[13]
    if header[11] != image.SHDR_SIZE or not 0 < shstrings < shnum:
        raise PackageError("fixed package ELF symbol binding requires an ordinary section table")
    extent(shoff, shnum * image.SHDR_SIZE)
    sections = [cast("tuple[int, ...]", struct.unpack_from("<IIQQQQIIQQ", blob, shoff + index * image.SHDR_SIZE))
                for index in range(shnum)]
    strings = sections[shstrings]
    if strings[1] != image.SHT_STRTAB:
        raise PackageError("fixed package ELF section names require a string table")
    section_names = extent(strings[4], strings[5])
    symtabs = [section for section in sections if name(section_names, section[0]) == b".symtab"]
    if len(symtabs) != 1:
        raise PackageError("fixed package ELF requires exactly one symbol table")
    table = symtabs[0]
    if (table[1] != image.SHT_SYMTAB or table[9] != image.SYM_SIZE
            or table[5] % image.SYM_SIZE or not 0 < table[6] < shnum):
        raise PackageError("fixed package ELF symbol table has invalid shape")
    strings = sections[table[6]]
    if strings[1] != image.SHT_STRTAB:
        raise PackageError("fixed package ELF symbol names require a string table")
    names = extent(strings[4], strings[5])
    entries = extent(table[4], table[5])
    symbols: list[tuple[bytes, int, int, int]] = []
    for at in range(0, len(entries), image.SYM_SIZE):
        offset, info, _other, section, value, _size = struct.unpack_from("<IBBHQQ", entries, at)
        symbols.append((name(names, offset), info, section, value))
    return sections, section_names, symbols


def verify_exports(blob: bytes, placement: Placement) -> None:
    """Bind every declared export to a defined symbol and the actual loaded region."""
    if not placement.exports:
        return
    sections, _section_names, symbols = _elf_symbols(blob)
    for exported, value in placement.exports:
        matches = [(info, section, actual) for name, info, section, actual in symbols
                   if name == exported.encode()]
        if len(matches) != 1:
            raise PackageError("fixed package producer export is missing or ambiguous")
        info, section_index, actual = matches[0]
        if (info & 15 not in (0, 1, 2, 5) or not 0 < section_index < len(sections)
                or actual != value):
            raise PackageError("fixed package producer export differs from its declared symbol")
        section = sections[section_index]
        homes = [region for region in placement.sections if region.addr <= value < region.addr + len(region.data)]
        if len(homes) != 1:
            raise PackageError("fixed package producer export is outside a loaded region")
        region = homes[0]
        if (section[1] != image.SHT_PROGBITS or section[2] != region.flags
                or section[3] != region.addr or section[5] != len(region.data)
                or section[4] + section[5] > len(blob)
                or not blob.startswith(region.data, section[4])):
            raise PackageError("fixed package producer export does not name its loaded region")


def verify_observation_symbol(blob: bytes, expected: tuple[str, int] | None) -> None:
    """Bind the ELF loader's named symbol to the exported initializer window."""
    sections, section_names, symbols = _elf_symbols(blob)
    matches = []
    for exported, info, section, value in symbols:
        if exported != b"tohost":
            continue
        if info & 15 not in (0, 1, 2, 5) or not 0 < section < len(sections):
            raise PackageError("fixed package tohost symbol is not a defined loader symbol")
        matches.append((section, value))
    if expected is None:
        if matches:
            raise PackageError("fixed package ELF has an undeclared tohost symbol")
        return
    if len(matches) != 1 or matches[0][1] != expected[1]:
        raise PackageError("fixed package ELF tohost symbol differs from its initializer export")
    section = sections[matches[0][0]]
    name_end = section_names.find(b"\0", section[0])
    if (section[0] >= len(section_names) or name_end < 0
            or section_names[section[0]:name_end] != expected[0].encode()
            or section[1] != image.SHT_PROGBITS
            or section[2] != image.SHF_ALLOC | image.SHF_WRITE
            or not section[3] <= expected[1] < expected[1] + 8 <= section[3] + section[5]):
        raise PackageError("fixed package ELF tohost symbol does not name its writable initializer window")

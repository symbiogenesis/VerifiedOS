# SPDX-License-Identifier: Apache-2.0
"""Compose stored native package bytes without invoking a package producer.

[The fixed-package contract](../../docs/implementation/contracts/fixed-packages.md)
keeps this host image constructor separate from trusted admission. Actual proof
reuse is coordinated by [package_admission.py](package_admission.py); this command
cannot supply a trusted prior checked-state root or a checker-success flag.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from vos import image, package_artifacts, schema
from vos.atomic import atomic_path
from vos.jsonutil import unique_object

SCHEMA = Path(__file__).resolve().parents[1] / "composer/fixed-composition.schema.json"


def _path(root: Path, relative: str) -> Path:
    base = root.resolve()
    candidate = base / relative
    if (not relative or Path(relative).is_absolute() or "\\" in relative
            or ".." in Path(relative).parts or not candidate.is_relative_to(base)
            or candidate.resolve() != candidate):
        raise package_artifacts.PackageError("fixed composition path must be checkout-relative and not redirect")
    return candidate


def store_path(root: Path, relative: str) -> Path:
    """Keep host CAS outputs under the checkout's declared output directory."""
    path = _path(root, relative)
    if not path.is_relative_to(root.resolve() / "out") or path == root.resolve() / "out":
        raise package_artifacts.PackageError("fixed package host store belongs under out/")
    return path


def publish_package(root: Path, source: str, store: str, *, producer_image: str | None = None,
                    producer_base: int | None = None) -> dict[str, object]:
    if (producer_image is None) != (producer_base is None):
        raise package_artifacts.PackageError("fixed package producer image and base are required together")
    request = package_artifacts.snapshot_request(root, source)
    artifact = request.artifact
    directory = store_path(root, store)
    producer = None
    before_publish: Callable[[], None] | None = None
    if producer_image is not None:
        path = _path(root, producer_image)
        outputs = [directory / ".publish.lock", directory / "manifests" / f"{artifact.identity}.json",
                   *(directory / "objects" / f"{identity}.bin" for identity, _ in artifact.objects)]
        if path.is_relative_to(directory) or any(output.exists() and output.samefile(path) for output in outputs):
            raise package_artifacts.PackageError("fixed package store must not overlap its producer image")
        blob = package_artifacts._ordinary_file(path, size=path.stat().st_size)
        placement = package_artifacts._place(artifact, cast("int", producer_base), artifact.document())
        package_artifacts._verify_image(blob, [placement], expected_entry=placement.entry)
        package_artifacts.verify_exports(blob, placement)

        def recheck() -> None:
            request.recheck()
            try:
                unchanged = package_artifacts._same_file(path, blob)
            except (OSError, package_artifacts.PackageError) as error:
                raise package_artifacts.PackageError("fixed package producer image changed before publication") from error
            if not unchanged:
                raise package_artifacts.PackageError("fixed package producer image changed before publication")

        recheck()
        before_publish = recheck
        producer = {"path": producer_image, "sha256": package_artifacts.digest(blob), "base": producer_base}
    package_artifacts.store(directory, artifact, before_publish=before_publish)
    result: dict[str, object] = {"artifact": artifact.identity, "package_id": artifact.package_id,
                                "store": store, "production_admission": False}
    if producer is not None:
        result["producer_image"] = producer
    return result


def _recipe(path: Path) -> tuple[dict[str, Any], bytes]:
    if path.resolve() != path or not path.is_file():
        raise package_artifacts.PackageError("fixed composition recipe must be an ordinary non-redirected file")
    with path.open("rb") as stream:
        contents = stream.read(package_artifacts.MANIFEST_LIMIT + 1)
    if len(contents) > package_artifacts.MANIFEST_LIMIT:
        raise package_artifacts.PackageError("fixed composition recipe exceeds its byte limit")
    try:
        raw = json.loads(contents, object_pairs_hook=unique_object)
        schema.validate(SCHEMA, raw)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise package_artifacts.PackageError(f"fixed composition recipe: {error}") from error
    result = cast("dict[str, Any]", raw)
    if type(result["schema_version"]) is not int:
        raise package_artifacts.PackageError("fixed composition schema version must be an integer")
    return result, contents


@dataclass(frozen=True)
class _Inputs:
    recipe: Path
    original: bytes
    directory: Path
    store_files: tuple[tuple[Path, bytes], ...]
    placements: tuple[package_artifacts.Placement, ...]
    entry: int
    tohost: tuple[str, int] | None


def _inputs(root: Path, source: str, store: str) -> _Inputs:
    recipe_path = _path(root, source)
    raw, original = _recipe(recipe_path)
    directory = store_path(root, store)
    placements: list[package_artifacts.Placement] = []
    identities: set[str] = set()
    objects: dict[str, bytes] = {}
    store_files: list[tuple[Path, bytes]] = []
    for member in raw["packages"]:
        identity = member["artifact"]
        if identity in identities:
            raise package_artifacts.PackageError("fixed composition repeats an artifact")
        identities.add(identity)
        artifact, document = package_artifacts._load(directory, identity, objects)
        store_files.append((directory / "manifests" / f"{identity}.json", artifact.manifest))
        if document["context"] != raw["context"]:
            raise package_artifacts.PackageError("fixed composition artifact context differs from the selected context")
        placements.append(package_artifacts._place(artifact, member["base"], document))
    if raw["entry"] not in identities:
        raise package_artifacts.PackageError("fixed composition entry must name one placed artifact")
    memory = [package_artifacts.MemoryRegion(**region) for region in raw["memory"]]
    package_artifacts._check_roster(placements)
    package_artifacts._validate_memory(placements, memory)
    entry = next(item.entry for item in placements if item.artifact.identity == raw["entry"])
    tohost = package_artifacts.observation_symbol(placements)
    store_files.extend((directory / "objects" / f"{identity}.bin", data)
                       for identity, data in objects.items())
    return _Inputs(recipe_path, original, directory, tuple(store_files), tuple(placements), entry, tohost)


def _stable(inputs: _Inputs) -> None:
    for path, snapshot in inputs.store_files:
        if not package_artifacts._same_file(path, snapshot):
            raise package_artifacts.PackageError("fixed composition stored object digest or byte length differs during construction")
    try:
        unchanged = package_artifacts._same_file(inputs.recipe, inputs.original)
    except (OSError, package_artifacts.PackageError) as error:
        raise package_artifacts.PackageError("fixed composition recipe changed during construction") from error
    if not unchanged:
        raise package_artifacts.PackageError("fixed composition recipe changed during construction")


def _report(inputs: _Inputs, path: str, blob: bytes) -> dict[str, object]:
    return {"scope": "fixed-package-host-composition", "production_admission": False,
            "recipe_sha256": package_artifacts.digest(inputs.original),
            "image": {"path": path, "sha256": package_artifacts.digest(blob)},
            "packages": [item.binding() for item in inputs.placements],
            "tohost": None if inputs.tohost is None else inputs.tohost[1],
            "open": ["actual TAL/CIC and modular linkage consumers",
                     "authenticated generation commit and native resident qualification"]}


def validate(
    root: Path, source: str, store: str, image: str, *,
    check_members: Callable[[tuple[package_artifacts.Placement, ...]], None] | None = None,
) -> dict[str, object]:
    """Bind an existing image and any member checks to one recipe/CAS snapshot without writing."""
    inputs = _inputs(root, source, store)
    path = _path(root, image)
    blob = package_artifacts._ordinary_file(path, size=path.stat().st_size)
    package_artifacts._verify_image(blob, inputs.placements, expected_entry=inputs.entry)
    package_artifacts.verify_observation_symbol(blob, inputs.tohost)
    if check_members is not None:
        check_members(inputs.placements)
    _stable(inputs)
    if not package_artifacts._same_file(path, blob):
        raise package_artifacts.PackageError("fixed composition image changed during validation")
    return _report(inputs, image, blob)


def _destination(root: Path, output: str, inputs: _Inputs) -> Path:
    destination = _path(root, output)
    output_dir = root.resolve() / "out"
    if (not destination.is_relative_to(output_dir) or destination == output_dir or destination.is_dir()
            or destination.is_relative_to(inputs.directory) or destination == inputs.recipe):
        raise package_artifacts.PackageError("fixed composition output must be under out/ and protect its inputs/store")
    if destination.exists():
        protected = (inputs.recipe, *(path for path, _ in inputs.store_files))
        if any(destination.samefile(path) for path in protected):
            raise package_artifacts.PackageError("fixed composition output aliases a recipe or stored input")
    return destination


def compose(root: Path, source: str, store: str, output: str) -> dict[str, object]:
    """Place exact CAS snapshots; validate the staged image and inputs before replacement."""
    inputs = _inputs(root, source, store)
    destination = _destination(root, output, inputs)
    sections = [section for item in inputs.placements for section in item.sections]
    symbols = {} if inputs.tohost is None else {"tohost": inputs.tohost}
    blob = image.elf_bytes(sections, symbols, inputs.entry)
    package_artifacts._verify_image(blob, inputs.placements, expected_entry=inputs.entry)
    package_artifacts.verify_observation_symbol(blob, inputs.tohost)
    _stable(inputs)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with atomic_path(destination) as pending:
        pending.write_bytes(blob)
        _stable(inputs)
        if _destination(root, output, inputs) != destination:
            raise package_artifacts.PackageError("fixed composition destination changed before publication")
        try:
            unchanged = package_artifacts._same_file(pending, blob)
        except (OSError, package_artifacts.PackageError) as error:
            raise package_artifacts.PackageError("pending fixed composition image differs from the checked ELF") from error
        if not unchanged:
            raise package_artifacts.PackageError("pending fixed composition image differs from the checked ELF")
    return _report(inputs, output, blob)

# SPDX-License-Identifier: Apache-2.0
"""Assembly-to-load observations over independent text and initializer fixtures."""

import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from tests.harness import Case, ensure
from tests.test_composition import IMAGES, _write
from tests.test_composition_build_cli import GRAPH, IMAGE, PROJECT, RECORD, _build, _invoke
from tests.test_composition_layout import BASE, GAP, HTIF, STRIDE, _placed, _write_image
from vos import composition as c
from vos import image

INDEPENDENT_CASES = True


def _product(root: Path, name: str) -> Path:
    return root / "products" / f"{name}.bin"


@contextmanager
def _assembly() -> Generator[tuple[Path, list[image.Section]]]:
    with _placed() as (root, sections):
        raw = c.load(root)
        kernel = next(member for member in raw["members"] if member["id"] == "kernel")
        kernel["imports"] = {"next_entry": "supervisor"}
        for index, name in enumerate(IMAGES):
            # Hand-encode the ordinary ADDI x1,x0,n word, independently of the assembler.
            source = f".text\n_start:\naddi x1, x0, {index + 1}\n"
            text = next(section for section in sections if section.name == f".text.{name}")
            text.data = bytearray(((index + 1) << 20 | 0x93).to_bytes(4, "little"))
            if index % 2:
                initializer = next(section for section in sections if section.name == f".data.{name}")
                if name == "kernel":
                    source += ".data\n.dword next_entry, tohost\n"
                    initializer.data = bytearray((BASE + 2 * STRIDE).to_bytes(8, "little") +
                                                 HTIF.to_bytes(8, "little"))
                else:
                    source += f".data\n.dword {index + 17}\n"
                    initializer.data = bytearray((index + 17).to_bytes(8, "little"))
            _product(root, name).write_bytes(source.encode("utf-8"))
        _write(root, raw)
        c.emit(root, c.EXAMPLE, PROJECT)
        _write_image(root, sections)
        yield root, sections


def _inspect(root: Path) -> tuple[int, str]:
    return _invoke(root, "check-build-record", "--record", RECORD, "--installed-assembly")


def _inventory() -> None:
    with _assembly() as (root, sections):
        code, output = _build(root)
        ensure(code == 0, output)
        before = {path: path.read_bytes() for path in (root / "products").iterdir()}
        before[root / RECORD] = (root / RECORD).read_bytes()
        code, output = _inspect(root)
        ensure(code == 0, output)
        report = json.loads(output)
        ensure(report["kind"] == "installed-assembly-observation"
               and report["production_admission"] is False and report["final_target_acceptance"] is False,
               "fixture correspondence is neither production admission nor final target acceptance")
        ensure([row["member"] for row in report["assembly"]] == IMAGES, "entire image member population")
        by_base = {section.addr: bytes(section.data) for section in sections}
        for index, row in enumerate(report["assembly"]):
            name = IMAGES[index]
            base = BASE + index * STRIDE
            ensure(row["artifact"] == c.reference(root, f"products/{name}.bin") and row["entry"] == base,
                   "exact bound assembly artifact and entry")
            expected_imports = {"tohost": HTIF}
            if name == "kernel":
                expected_imports["next_entry"] = BASE + 2 * STRIDE
            ensure(row["resolved_imports"] == expected_imports, "imports resolved from declared target entries")
            for kind, at in (("text", base), ("data", base + GAP)):
                data = by_base.get(at, b"")
                ensure(row[kind] == {"base": at, "bytes": len(data), "sha256": c.digest(data)},
                       "exact loaded text or initializer, including empty regions")
        ensure(all(path.read_bytes() == data for path, data in before.items()), "read-only observation")


def _refusal(root: Path, phrase: str, *, rebind: bool = True) -> None:
    if rebind:
        code, output = _build(root)
        ensure(code == 0, output)
    before = {path: path.read_bytes() for path in (root / "products").iterdir()}
    before[root / RECORD] = (root / RECORD).read_bytes()
    code, output = _inspect(root)
    ensure(code == 1 and phrase in output, output)
    ensure(all(path.read_bytes() == data for path, data in before.items()), "refusal preserves bound bytes")


def _source() -> None:
    with _assembly() as (root, _sections):
        ensure(_build(root)[0] == 0, "baseline build record")
        product = _product(root, "kernel")
        product.write_bytes(product.read_bytes().replace(b"x0, 2", b"x0, 9"))
        _refusal(root, "stale source binding", rebind=False)
        _refusal(root, "kernel text bytes differ from physical load")
    with _assembly() as (root, _sections):
        _product(root, "kernel").write_bytes(b"\xff")
        _refusal(root, "installed assembly: kernel")


def _physical_bytes() -> None:
    for kind in ("text", "data"):
        with _assembly() as (root, sections):
            section = next(section for section in sections if section.name == f".{kind}.kernel")
            section.data[0] ^= 1
            _write_image(root, sections)
            # A new record and the previous layout-only check accept the new byte identity.
            ensure(_build(root)[0] == 0 and
                   _invoke(root, "check-build-record", "--record", RECORD, "--installed-layout")[0] == 0,
                   "not merely a stale hash or a layout mismatch")
            _refusal(root, f"kernel {kind} bytes differ from physical load", rebind=False)


def _import() -> None:
    with _assembly() as (root, _sections):
        raw = c.load(root)
        kernel = next(member for member in raw["members"] if member["id"] == "kernel")
        kernel["imports"] = {"next_entry": "storage"}
        _write(root, raw)
        c.emit(root, c.EXAMPLE, PROJECT)
        _refusal(root, "kernel data bytes differ from physical load")


def _entry() -> None:
    with _assembly() as (root, _sections):
        product = _product(root, "kernel")
        product.write_bytes(product.read_bytes().replace(b"_start:", b"other:"))
        _refusal(root, "kernel: _start must name the first text byte")


def _regions() -> None:
    for mutation, phrase in (("missing-text", "missing required load for kernel text"),
                             ("missing-data", "kernel data bytes differ from physical load"),
                             ("extra-data", "supervisor data bytes differ from physical load"),
                             ("unreserved", "no reserved load start")):
        with _assembly() as (root, sections):
            if mutation == "missing-text":
                sections.remove(next(section for section in sections if section.name == ".text.kernel"))
            elif mutation == "missing-data":
                sections.remove(next(section for section in sections if section.name == ".data.kernel"))
            elif mutation == "extra-data":
                sections.append(image.Section(".data.supervisor", BASE + 2 * STRIDE + GAP,
                                              bytearray(8), writable=True))
            else:
                sections.append(image.Section(".extra", HTIF + 16, bytearray(8)))
            _write_image(root, sections)
            _refusal(root, phrase)


def _drift() -> None:
    with _assembly() as (root, _sections):
        ensure(_build(root)[0] == 0, "baseline build record")
        product = _product(root, "kernel")
        original = c.asm.Assembler.assemble

        def changed(unit: c.asm.Assembler) -> tuple[list[image.Section], dict[str, tuple[str, int]], int]:
            result = original(unit)
            if unit.name == "products/kernel.bin":
                product.write_bytes(product.read_bytes() + b"\n# changed after assembler consumption\n")
            return result

        record = (root / RECORD).read_bytes()
        with patch.object(c.asm.Assembler, "assemble", changed):
            code, output = _inspect(root)
        ensure(code == 1 and "stale source binding: products/kernel.bin" in output, output)
        ensure((root / RECORD).read_bytes() == record, "late product drift does not change the build record")


def cases() -> list[Case]:
    return [Case("assembly-load-inventory", _inventory),
            Case("changed-source-with-stale-and-fresh-records", _source),
            Case("changed-physical-text-or-initializer", _physical_bytes),
            Case("changed-import-target", _import),
            Case("missing-source-entry", _entry),
            Case("missing-extra-or-unreserved-loads", _regions),
            Case("product-drift-after-assembly", _drift)]

# SPDX-License-Identifier: Apache-2.0
"""Physical layout inventory for the fully placed boot writer's member regions."""

import json
import struct
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from tests.harness import Case, ensure
from tests.test_composition import IMAGES, _write
from tests.test_composition_build_cli import (
    GRAPH,
    IMAGE,
    PROJECT,
    RECORD,
    _build,
    _check,
    _invoke,
    _products,
)
from vos import composer, image
from vos import composition as c

INDEPENDENT_CASES = True
BASE = 0x80004000
STRIDE = 0x100
GAP = 0x80
HTIF = BASE + 0x1000


@contextmanager
def _placed() -> Generator[tuple[Path, list[image.Section]]]:
    with _products() as root:
        raw = c.load(root)
        sections = []
        for index, name in enumerate(IMAGES):
            member = next(m for m in raw["members"] if m["id"] == name)
            base = BASE + index * STRIDE
            member["placement"] = {"text_base": hex(base), "text_bytes": GAP,
                                   "data_base": hex(base + GAP), "data_bytes": GAP}
            member["entry"] = "_start"
            sections.append(image.Section(f".text.{name}", base,
                                          bytearray([index + 1] * 4), executable=True))
            if index % 2:
                sections.append(image.Section(f".data.{name}", base + GAP,
                                              bytearray([index + 2] * 8), writable=True))
        raw["tohost"] = hex(HTIF)
        sections.append(image.Section(".htif", HTIF, bytearray(8), writable=True))
        sections.append(image.Section(".handler_graph", int(raw["graph_placement"]["base"], 16),
                                      bytearray((root / GRAPH).read_bytes())))
        _write(root, raw)
        c.emit(root, c.EXAMPLE, PROJECT)
        yield root, sections


def _inspect(root: Path) -> tuple[int, str]:
    return _invoke(root, "check-build-record", "--record", RECORD, "--installed-layout")


def _symbols(sections: list[image.Section]) -> dict[str, tuple[str, int]]:
    section_names = {section.name for section in sections}
    result = {f"{name}._start": (f".text.{name}", BASE + index * STRIDE)
              for index, name in enumerate(IMAGES) if f".text.{name}" in section_names}
    if ".htif" in section_names:
        result["tohost"] = (".htif", HTIF)
    return result


def _write_image(root: Path, sections: list[image.Section], entry: int = BASE) -> None:
    image.write_elf(root / IMAGE, sections, _symbols(sections), entry)


def _inventory() -> None:
    with _placed() as (root, sections):
        # Reverse header order to exercise physical rather than declaration order.
        _write_image(root, list(reversed(sections)))
        code, output = _build(root)
        ensure(code == 0, output)
        before = (root / RECORD).read_bytes()
        code, output = _inspect(root)
        ensure(code == 0, output)
        result = json.loads(output)
        ensure(result["kind"] == "installed-layout-observation" and
               result["production_admission"] is False and result["final_target_acceptance"] is False,
               "load observation is neither a producer verdict nor admission")
        ensure(result["image"] == c.reference(root, IMAGE) and result["entry"] == BASE,
               "exact image identity and first member entry")
        ensure(result["build_record_sha256"] == c.digest(composer.canonical_bytes(json.loads(before))),
               "observation binds the canonical saved record")
        ensure([m["member"] for m in result["members"]] == IMAGES, "complete image roster")
        artifacts = json.loads(before)["artifacts"]
        ensure([m["artifact"] for m in result["members"]] == [artifacts[name + "-artifact"] for name in IMAGES],
               "each member retains its independent artifact identity")
        ensure([m["entry_symbol"] for m in result["members"]] == [f"{name}._start" for name in IMAGES]
               and [m["declared_entry"] for m in result["members"]] == [BASE + i * STRIDE for i in range(len(IMAGES))]
               and result["tohost"] == HTIF, "every declared entry and the loader's symbol were bound")
        by_base = {region["base"]: region for region in result["reservations"]}
        ensure(len(by_base) == 14, "six text/data reservations and graph/tohost")
        for index, name in enumerate(IMAGES):
            base = BASE + index * STRIDE
            ensure(by_base[base]["name"] == name + " text" and by_base[base]["reserved_bytes"] == GAP,
                   "declaration supplies per-member reservation")
            ensure(by_base[base]["loaded"] == {"bytes": 4, "sha256": c.digest(bytes([index + 1] * 4))},
                   "physical text extent and digest")
            expected_data = {"bytes": 8, "sha256": c.digest(bytes([index + 2] * 8))} if index % 2 else None
            ensure(by_base[base + GAP]["loaded"] == expected_data, "empty data reservations remain visible")
        ensure(by_base[HTIF]["loaded"] == {"bytes": 8, "sha256": c.digest(bytes(8))}, "HTIF load")
        ensure((root / RECORD).read_bytes() == before, "read-only observation preserves the saved record")


def _unplaced() -> None:
    with _products() as root:
        ensure(_build(root)[0] == 0 and _check(root)[0] == 0, "existing partial development record remains supported")
        code, output = _inspect(root)
        ensure(code == 1 and "unresolved mmode-firmware placement or entry" in output, output)


def _incompatible_layout() -> None:
    for kind, phrase in (("missing", "missing required load for kernel text"),
                         ("unreserved", "no reserved load start"),
                         ("permissions", "incompatible load extent or permissions for kernel text"),
                         ("size", "incompatible load extent or permissions for kernel text"),
                         ("htif", "tohost does not cover its doubleword"),
                         ("entry", "ELF entry differs from the first member")):
        with _placed() as (root, sections):
            kernel = next(section for section in sections if section.name == ".text.kernel")
            if kind == "missing":
                sections.remove(kernel)
            elif kind == "unreserved":
                kernel.addr += 4
            elif kind == "permissions":
                kernel.executable = False
            elif kind == "size":
                kernel.data = bytearray(GAP + 4)
                # Keep the image load intervals disjoint so the declaration-bound
                # size check, rather than ELF overlap validation, decides the case.
                sections.remove(next(section for section in sections if section.name == ".data.kernel"))
            elif kind == "htif":
                next(section for section in sections if section.name == ".htif").data = bytearray(4)
            _write_image(root, sections, entry=kernel.addr if kind == "entry" else BASE)
            code, output = _build(root)
            ensure(code == 0, output)
            before = (root / RECORD).read_bytes()
            code, output = _inspect(root)
            ensure(code == 1 and phrase in output, output)
            ensure((root / RECORD).read_bytes() == before, "layout refusal preserves the build record")


def _symbol_refusal(root: Path, blob: bytes | bytearray, phrase: str) -> None:
    # Rebind the altered ELF in a fresh valid build record. It is the actual
    # layout observation, not a stale artifact digest, that must refuse.
    (root / IMAGE).write_bytes(blob)
    code, output = _build(root)
    ensure(code == 0, output)
    before = (root / RECORD).read_bytes()
    code, output = _inspect(root)
    ensure(code == 1 and phrase in output, output)
    ensure((root / RECORD).read_bytes() == before and (root / IMAGE).read_bytes() == blob,
           "symbol refusal preserves the build record and image")


def _wrong_symbols() -> None:
    for label, mutation in (("kernel._start", "missing"), ("kernel._start", "address"),
                            ("kernel._start", "section"), ("tohost", "missing"),
                            ("tohost", "address"), ("tohost", "section")):
        with _placed() as (root, sections):
            symbols = _symbols(sections)
            section, value = symbols[label]
            if mutation == "missing":
                del symbols[label]
                phrase = f"missing or ambiguous symbol {label}"
            else:
                if mutation == "address":
                    symbols[label] = section, value + 4
                else:
                    symbols[label] = ".text.supervisor", value
                phrase = f"symbol {label} differs from its declared entry or window"
            _symbol_refusal(root, image.elf_bytes(sections, symbols, BASE), phrase)


def _section_header(blob: bytes | bytearray, sections: list[image.Section], name: str) -> int:
    table = int(struct.unpack_from("<Q", blob, 40)[0])
    index = next(i for i, section in enumerate(sections, 1) if section.name == name)
    return table + index * image.SHDR_SIZE


def _symbol_record(blob: bytes | bytearray, sections: list[image.Section],
                   symbols: dict[str, tuple[str, int]], label: str) -> int:
    # The fixture uses the in-tree ELF writer: every section is nonempty, the
    # symbol table follows them, and symbol records are sorted by their name.
    table = int(struct.unpack_from("<Q", blob, 40)[0])
    symtab = table + (len(sections) + 1) * image.SHDR_SIZE
    offset = int(struct.unpack_from("<Q", blob, symtab + 24)[0])
    index = sorted(symbols).index(label) + 1  # Skip the null symbol.
    return offset + index * image.SYM_SIZE


def _malformed_symbols() -> None:
    for label, mutation in (("kernel._start", "duplicate"), ("kernel._start", "undefined"),
                            ("kernel._start", "type"), ("tohost", "duplicate"),
                            ("tohost", "undefined")):
        with _placed() as (root, sections):
            symbols = _symbols(sections)
            symbols["unused"] = (".htif", HTIF)
            blob = bytearray(image.elf_bytes(sections, symbols, BASE))
            at = _symbol_record(blob, sections, symbols, label)
            if mutation == "duplicate":
                # Duplicate the name without removing another required symbol.
                name_index = struct.unpack_from("<I", blob, at)[0]
                other = _symbol_record(blob, sections, symbols, "unused")
                struct.pack_into("<I", blob, other, name_index)
                phrase = f"missing or ambiguous symbol {label}"
            else:
                if mutation == "undefined":
                    struct.pack_into("<H", blob, at + 6, 0)
                else:
                    blob[at + 4] = (image.STB_GLOBAL << 4) | 3  # STT_SECTION, not an entry label.
                phrase = f"symbol {label} differs from its declared entry or window"
            _symbol_refusal(root, blob, phrase)


def _substituted_sections() -> None:
    for name, mutation in ((".text.kernel", "missing"), (".text.kernel", "duplicate"),
                           (".text.kernel", "type"), (".text.kernel", "flags"),
                           (".text.kernel", "address"), (".text.kernel", "size"),
                           (".text.kernel", "bytes"), (".htif", "bytes")):
        with _placed() as (root, sections):
            blob = bytearray(image.elf_bytes(sections, _symbols(sections), BASE))
            header = _section_header(blob, sections, name)
            if mutation in ("missing", "duplicate"):
                other = _section_header(blob, sections, ".data.kernel")
                source, target = (other, header) if mutation == "missing" else (header, other)
                index = struct.unpack_from("<I", blob, source)[0]
                struct.pack_into("<I", blob, target, index)
                phrase = f"missing or ambiguous section {name}"
            else:
                if mutation == "type":
                    struct.pack_into("<I", blob, header + 4, image.SHT_NOBITS)
                elif mutation == "flags":
                    struct.pack_into("<Q", blob, header + 8, image.SHF_ALLOC)
                elif mutation == "address":
                    struct.pack_into("<Q", blob, header + 16, BASE)
                elif mutation == "size":
                    struct.pack_into("<Q", blob, header + 32, 1)
                else:
                    other = _section_header(blob, sections,
                                            ".data.kernel" if name == ".htif" else ".text.supervisor")
                    offset = struct.unpack_from("<Q", blob, other + 24)[0]
                    struct.pack_into("<Q", blob, header + 24, offset)
                phrase = f"section {name} differs from its physical load"
            _symbol_refusal(root, blob, phrase)


def cases() -> list[Case]:
    return [Case("complete-physical-layout-inventory", _inventory),
            Case("unplaced-development-record", _unplaced),
            Case("incompatible-declared-load-layout", _incompatible_layout),
            Case("missing-or-different-entry-symbols", _wrong_symbols),
            Case("malformed-or-ambiguous-entry-symbols", _malformed_symbols),
            Case("section-headers-differ-from-loaded-bytes", _substituted_sections)]

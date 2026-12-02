# SPDX-License-Identifier: Apache-2.0
"""Inspect successful scalar capability memory accesses in two checked corpus traces."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple

from . import dialect, trace

if TYPE_CHECKING:
    from .asm import Site


class Comparison(NamedTuple):
    tagged_phase: int
    filtered_phase: int
    control: str


# Use the numbered checks in the two corpus members as the witness boundaries.
COMPARISONS = {
    "cap-memory": Comparison(1, 8, "load-permission"),
    "cap-revoke": Comparison(2, 3, "revocation"),
}


class Access(NamedTuple):
    address: int
    tag: bool
    encoding: str


class Load(NamedTuple):
    access: Access
    tag: bool
    encoding: str


@dataclass(frozen=True)
class Traffic:
    tagged_stores: int
    tagged_loads: int
    changed_tagged_loads: int
    filtered_loads: int
    untagged_loads: int
    control: str
    address: int

    def line(self) -> str:
        return (f"tagged stores={self.tagged_stores}, tagged loads={self.tagged_loads}, "
                f"tagged loads with changed encoding={self.changed_tagged_loads}, "
                f"filtered loads={self.filtered_loads}, untagged reads={self.untagged_loads}, "
                f"{self.control} comparison at {self.address:#x}")


def _access(effect: str) -> Access:
    _, address, width, tag, encoding = effect.split()
    paddr = int(address, 16)
    if width != "8" or paddr % 8 or len(encoding) != 16:
        raise ValueError("capability access requires one aligned eight-byte effect")
    return Access(paddr, tag == "1", encoding)


def _load_destination(word: int, row: dialect.Row) -> int:
    register = 0
    for word_hi, word_lo, _, src_lo in row.slots[0].pieces:
        register |= ((word >> word_lo) & ((1 << (word_hi - word_lo + 1)) - 1)) << src_lo
    return register


def observe(member: str, records: Iterable[str], sites: Iterable[Site]) -> Traffic:
    """Observe normalized records after the runner has accepted the exit and manifest."""
    comparison = COMPARISONS[member]
    capability_sites = {site.address: site for site in sites if site.opcode in {"lc", "sc"}}
    seen: set[int] = set()
    stores: dict[int, list[tuple[int, Access]]] = defaultdict(list)
    loads: dict[int, list[tuple[int, Load]]] = defaultdict(list)
    phase = 0
    for step, (instruction, *effects) in enumerate(trace.instruction_groups(records)):
        _, pc, opcode = instruction.split()
        if any(effect.startswith("T ") for effect in effects):
            raise ValueError(f"unexpected trap at {pc}")
        site = capability_sites.get(int(pc, 16))
        if site is None:
            if len(effects) == 1 and effects[0].startswith("X 3 0 "):
                phase = int(effects[0].split()[-1], 16)
            continue
        if site.word != int(opcode, 16):
            raise ValueError(f"capability instruction at {pc} differs from the assembled word")
        seen.add(site.address)
        if site.opcode == "sc":
            if len(effects) != 1 or not effects[0].startswith("W "):
                raise ValueError(f"capability store at {pc} has no single write effect")
            stores[phase].append((step, _access(effects[0])))
        else:
            if len(effects) != 2 or not effects[0].startswith("R ") or not effects[1].startswith("X "):
                raise ValueError(f"capability load at {pc} lacks its read and register effects")
            access = _access(effects[0])
            _, register, tag, encoding = effects[1].split()
            destination = _load_destination(site.word, dialect.TABLE["lc"])
            if not destination or int(register) != destination or (tag == "1" and not access.tag):
                raise ValueError(f"capability load at {pc} has an inconsistent destination or tag")
            loads[phase].append((step, Load(access, tag == "1", encoding)))

    if seen != capability_sites.keys():
        raise ValueError("trace omits an assembled capability load or store")

    tagged_phase, filtered_phase, control = comparison
    matched_store = stores[tagged_phase]
    tagged = loads[tagged_phase]
    filtered = loads[filtered_phase]
    if len(matched_store) != 1 or len(tagged) != 1 or len(filtered) != 1:
        raise ValueError(f"{control} comparison lacks a unique store and pair of loads")
    (store_step, store), = matched_store
    (tagged_step, kept), = tagged
    (filtered_step, cleared), = filtered
    if not (store_step < tagged_step < filtered_step and store.tag
            and kept.access == cleared.access == store and kept.tag and not cleared.tag
            and kept.encoding == cleared.encoding == store.encoding):
        raise ValueError(f"{control} comparison disagrees on the stored capability or loaded tags")

    all_loads = [load for observed in loads.values() for _, load in observed]
    return Traffic(sum(access.tag for observed in stores.values() for _, access in observed),
                   sum(load.tag for load in all_loads),
                   sum(load.tag and load.encoding != load.access.encoding for load in all_loads),
                   sum(load.access.tag and not load.tag for load in all_loads),
                   sum(not load.access.tag for load in all_loads), control, store.address)

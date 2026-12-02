# SPDX-License-Identifier: Apache-2.0
"""Inspect successful scalar capability memory accesses in two checked corpus traces."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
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


def _observe_access(site: Site, group: Sequence[str]) -> Access | Load:
    instruction, *effects = group
    _, pc, opcode = instruction.split()
    if site.address != int(pc, 16) or site.word != int(opcode, 16):
        raise ValueError(f"capability instruction at {pc} differs from the assembled site")
    if site.opcode == "sc":
        if len(effects) != 1 or not effects[0].startswith("W "):
            raise ValueError(f"capability store at {pc} has no single write effect")
        return _access(effects[0])
    if len(effects) != 2 or not effects[0].startswith("R ") or not effects[1].startswith("X "):
        raise ValueError(f"capability load at {pc} lacks its read and register effects")
    access = _access(effects[0])
    _, register, tag, encoding = effects[1].split()
    destination = _load_destination(site.word, dialect.TABLE["lc"])
    if not destination or int(register) != destination or (tag == "1" and not access.tag):
        raise ValueError(f"capability load at {pc} has an inconsistent destination or tag")
    return Load(access, tag == "1", encoding)


def observe(member: str, records: Iterable[str], sites: Iterable[Site]) -> Traffic:
    """Observe normalized records after the runner has accepted the exit and manifest."""
    comparison = COMPARISONS[member]
    capability_sites = {site.address: site for site in sites if site.opcode in {"lc", "sc"}}
    seen: set[int] = set()
    stores: dict[int, list[tuple[int, Access]]] = defaultdict(list)
    loads: dict[int, list[tuple[int, Load]]] = defaultdict(list)
    phase = 0
    for step, group in enumerate(trace.instruction_groups(records)):
        _, pc, _ = group[0].split()
        effects = group[1:]
        if any(effect.startswith("T ") for effect in effects):
            raise ValueError(f"unexpected trap at {pc}")
        site = capability_sites.get(int(pc, 16))
        if site is None:
            if len(effects) == 1 and effects[0].startswith("X 3 0 "):
                phase = int(effects[0].split()[-1], 16)
            continue
        seen.add(site.address)
        observed = _observe_access(site, group)
        if isinstance(observed, Access):
            stores[phase].append((step, observed))
        else:
            loads[phase].append((step, observed))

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


class Workload(NamedTuple):
    pairs: int
    filtered: bool

    def source(self) -> str:
        if not 2 <= self.pairs <= 64:
            raise ValueError("a capability workload requires 2 to 64 store/load pairs")
        # Both masks preserve global and byte-load authority. The tagged arm
        # also preserves capability loads and both transitivity permissions.
        mask = 0x3 if self.filtered else 0xCB
        body = []
        for step in range(self.pairs):
            offset = (step % 2) * 8
            body.append(f"sc c10, {offset}(c10)\nlc c13, {offset}(c11)\n")
        return (".text\n_start:\ncmove c8, c1\nli t0, scratch\ncsetaddr c10, c8, t0\n"
                "bound_scratch:\ncsetboundsimm c10, c10, 16\n"
                "cgetbase t1, c10\nbne t1, t0, fail\n"
                "cgetlen t1, c10\nli t2, 16\nbne t1, t2, fail\n"
                f"li t0, {mask}\ncandperm c11, c10, t0\n"
                "body_start:\n" + "".join(body) +
                "body_end:\nli t0, 1\nj exit\nfail:\nli t0, 3\nexit:\nli t1, tohost\n"
                "csetaddr c31, c8, t1\nreport_exit:\nsd t0, 0(c31)\nhalt:\nj halt\n"
                ".data\n.align 3\ntohost:\n.dword 0\n.align 4\nscratch:\n.space 16\n")

    def check(self, records: Iterable[str], sites: Sequence[Site],
              symbols: dict[str, tuple[str, int]]) -> str:
        """Check every work pair and return the encoding shared by both arms."""
        first = symbols["body_start"][1]
        end = symbols["body_end"][1]
        bound = symbols["bound_scratch"][1]
        scratch = symbols["scratch"][1]
        exit_pc = symbols["report_exit"][1]
        tohost = symbols["tohost"][1]
        expected_sites = [site for site in sites if first <= site.address < end]
        if len(expected_sites) != 2 * self.pairs:
            raise ValueError("assembled workload lacks the expected store and load sites")
        step = 0
        encoding = None
        exit_seen = False
        for group in trace.instruction_groups(records):
            pc = int(group[0].split()[1], 16)
            if any(effect.startswith("T ") for effect in group[1:]):
                raise ValueError(f"workload trapped at {pc:#x}")
            if pc == bound:
                if encoding is not None or len(group) != 2 or not group[1].startswith("X 10 1 "):
                    raise ValueError("workload setup lacks a unique tagged scratch capability")
                encoding = group[1].split()[-1]
            if first <= pc < end:
                if encoding is None or step >= len(expected_sites):
                    raise ValueError("unexpected workload access outside the declared setup and count")
                access = Access(scratch + ((step // 2) % 2) * 8, True, encoding)
                expected = Load(access, not self.filtered, encoding) if step % 2 else access
                if _observe_access(expected_sites[step], group) != expected:
                    raise ValueError(f"unexpected workload access or tag at {pc:#x}")
                step += 1
            if pc == exit_pc:
                if (exit_seen or step != len(expected_sites) or len(group) != 2
                        or not group[1].startswith("W ")
                        or _access(group[1]) != Access(tohost, False, "0000000000000001")):
                    raise ValueError("workload lacks a unique successful exit after all accesses")
                exit_seen = True
        if encoding is None or not exit_seen:
            raise ValueError("missing workload setup, body or exit")
        return encoding

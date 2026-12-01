# SPDX-License-Identifier: Apache-2.0
"""Single-image scalar supervisor/copy integration, with bounded private reset.

This joins the real non-ASR context protocol and copy payload/notification path.
The copy allocation remains continuously owned; only the separate small exposed
grant slots are retired. Physical WCET, external clients and full boot remain
outside this checkpoint.
"""

import hashlib
import json
from collections import deque
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from vos import (
    asm,
    boot,
    boot_handoff,
    compiler_provenance,
    copy_notification,
    copy_partition,
    copy_service,
    copy_target,
    dialect,
    image,
    jsonc,
    kernel_restore,
    kernel_target,
    kernelrun,
    lifecycle_target,
    model_build_receipt,
    receipts,
    supervisor_context,
    trace,
)
from vos import compiler_diff as cd
from vos.boot_target import compiler_inputs

LIMITS = ("Explicit reset composition; persistent private copy allocation, separate small retired "
          "grant slots. No external clients, physical WCET, full boot roster or ring bitmap claim.")
INPUTS = (*lifecycle_target.INPUTS, *copy_partition.INPUTS, "tools/vos/scalar_join.py",
          "tools/vos/supervisor_context.py", "tools/vos/boot.py")
MAX_ROWS = 24  # At most12 supervisor stages, each with its fixed copy row.


@dataclass(frozen=True)
class Publication:
    trace_order: int
    reaction: int
    pc: int
    words: tuple[int, ...]


@dataclass(frozen=True)
class WireTrace:
    requests: tuple[Publication, ...]
    acknowledgments: tuple[Publication, ...]
    later_reads: tuple[int, ...]


@dataclass
class CopyReset:
    base: int
    begin_order: int
    last_store_order: int
    bytes_cleared: int = 0
    end_order: int | None = None
    valid: bool = True

    def store(self, order: int, at_clear_instruction: bool, fields: tuple[int, ...]) -> None:
        if (not at_clear_instruction or order <= self.last_store_order
                or self.bytes_cleared == copy_partition.OWNED_BYTES
                or fields != (self.base + self.bytes_cleared, 8, 0, 0)):
            self.valid = False
            return
        self.bytes_cleared += 8
        self.last_store_order = order

    def report(self, retirement: dict[str, int | str | None], finish_order: int) -> dict[str, int] | None:
        bitmap_readback = retirement["bitmap_readback_trace_order"]
        acknowledgment = retirement["ack_trace_order"]
        sequence = retirement["sequence"]
        if (not self.valid or self.bytes_cleared != copy_partition.OWNED_BYTES
                or self.end_order is None or not isinstance(bitmap_readback, int)
                or not isinstance(acknowledgment, int) or not isinstance(sequence, int)
                or not (bitmap_readback < self.begin_order < self.last_store_order < self.end_order
                        < finish_order < acknowledgment)):
            return None
        return {"retirement_sequence": sequence, "span_base": self.base, "cleared_bytes": self.bytes_cleared,
                "begin_trace_order": self.begin_order, "end_trace_order": self.end_order,
                "finish_trace_order": finish_order}


def wire_trace(lines: Iterable[str], *, request: int, acknowledgment: int,
               request_words: int, acknowledgment_words: int,
               supervisor_entry: int, supervisor_top: int) -> WireTrace:
    """Decode actual byte writes and sequence-last stores, never a C overlay.

    Repeated acknowledgment publication refreshes the same result; only a new
    sequence contributes another result. A later read must be in a supervisor
    reaction after the one which published that request.
    """
    memory: dict[int, int] = {}
    requests: list[Publication] = []
    acknowledgments: list[Publication] = []
    reads: list[int] = []
    order = reaction = pc = 0
    last_ack = 0
    request_reactions: dict[int, int] = {}
    for line in lines:
        for normalized in trace.normalize_commit([line]):
            kind, fields = kernelrun.parse_record(normalized)
            if kind == "I":
                order = int(line.split(maxsplit=2)[1])
                pc = fields[0]
                if pc == supervisor_entry:
                    reaction += 1
            elif kind == "W":
                address, width, tag, value = fields
                if tag or not (request <= address < request + request_words * 8 or
                               acknowledgment <= address < acknowledgment + acknowledgment_words * 8):
                    continue
                for offset in range(width):
                    memory[address + offset] = (value >> (offset * 8)) & 255
                if width == 8 and value != 0 and address in (request, acknowledgment):
                    count = request_words if address == request else acknowledgment_words
                    words = tuple(sum(memory.get(address + word * 8 + byte, 0) << (byte * 8)
                                      for byte in range(8)) for word in range(count))
                    publication = Publication(order, reaction, pc, words)
                    if address == request:
                        requests.append(publication)
                        request_reactions[value] = reaction
                    elif value != last_ack:
                        acknowledgments.append(publication)
                        last_ack = value
            elif kind == "R":
                address, width, tag, value = fields
                if (address == acknowledgment and width == 8 and not tag and value != 0
                        and supervisor_entry <= pc < supervisor_top
                        and value in request_reactions and reaction > request_reactions[value]
                        and value not in reads):
                    reads.append(value)
    return WireTrace(tuple(requests), tuple(acknowledgments), tuple(reads))


def retirement_acknowledgments(
    wire: WireTrace, bitmap_effects: list[tuple[int, str, int]], old_mask: int,
    layout: dict[str, int],
) -> list[dict[str, int | str | None]]:
    """Join scalar retirement outcomes to the bitmap's observed transition."""
    operation = layout["OP_RETIRE"]
    requests = [row for row in wire.requests if row.words[layout["REQ_OPERATION"]] == operation]
    acks = [row for row in wire.acknowledgments if row.words[layout["ACK_OPERATION"]] == operation]
    if len(requests) != len(acks):
        raise ValueError("missing scalar retirement request or acknowledgment")
    observations: list[dict[str, int | str | None]] = []
    last_ack_order = -1
    matched_effects = 0
    for request, ack in zip(requests, acks, strict=True):
        sequence = request.words[layout["REQ_SEQUENCE"]]
        members = request.words[layout["REQ_MEMBERS"]]
        request_epoch = request.words[layout["REQ_EPOCH"]]
        reported_epoch = ack.words[layout["ACK_EPOCH"]]
        status = ack.words[layout["ACK_STATUS"]]
        if (sequence != ack.words[layout["ACK_SEQUENCE"]] or members != ack.words[layout["ACK_MEMBERS"]]
                or not last_ack_order < request.trace_order < ack.trace_order
                or not 0 <= status < len(supervisor_context.STATUS)):
            raise ValueError("invalid scalar retirement acknowledgment")
        effects = [effect for effect in bitmap_effects if request.trace_order < effect[0] < ack.trace_order]
        before_order = published_order = readback_order = None
        before_word = published_word = readback_word = None
        if effects:
            if [kind for _, kind, _ in effects] != ["before", "publish", "readback"]:
                raise ValueError("scalar retirement requires one ordered bitmap read, publication and readback")
            (before_order, _, before_word), (published_order, _, published_word), (readback_order, _, readback_word) = effects
            if not before_order < published_order < readback_order or published_word != readback_word:
                raise ValueError("scalar retirement bitmap readback does not match publication")
            if before_word & old_mask or published_word != before_word | old_mask:
                raise ValueError("scalar retirement bitmap publication does not add exactly the old grant bits")
        if status == layout["STATUS_OK"] and (
            not effects or not members or reported_epoch != request_epoch + 1
            or ack.words[layout["ACK_PHASE"]] != layout["PHASE_RETIRED"]
            or ack.words[layout["ACK_STARTED"]] & members
        ):
            raise ValueError("successful scalar retirement has incomplete publication evidence")
        matched_effects += len(effects)
        observations.append({
            "sequence": sequence,
            "members": members,
            "request_epoch": request_epoch,
            "reported_epoch": reported_epoch,
            "request_trace_order": request.trace_order,
            "bitmap_before_trace_order": before_order,
            "previous_bitmap_word": before_word,
            "bitmap_trace_order": published_order,
            "published_bitmap_word": published_word,
            "added_bitmap_mask": old_mask if effects else None,
            "bitmap_readback_trace_order": readback_order,
            "observed_bitmap_word": readback_word,
            "ack_trace_order": ack.trace_order,
            "ack_clock_sample": ack.words[layout["ACK_NOW"]],
            "status": supervisor_context.STATUS[status],
        })
        last_ack_order = ack.trace_order
    if matched_effects != len(bitmap_effects):
        raise ValueError("unpaired scalar retirement bitmap effect")
    return observations


def table_rows(first_deadline: int, boundary: int, copy_slot: int,
               count: int = MAX_ROWS) -> list[tuple[str, int, int]]:
    """Immutable role, release and next deadline; no request or outcome input."""
    rows = []
    deadline = first_deadline
    for index in range(count):
        role = "copy" if index % 2 == 0 else "supervisor"
        release = deadline + boundary
        deadline = release + (copy_slot if role == "copy" else lifecycle_target.SLOT)
        rows.append((role, release, deadline))
    return rows


def source(root: Path, kernel: str, supervisor: str, copy: str,
           windows: tuple[int, int], bitmap: tuple[int, int], boundary: int,
           service_slot: int, defect: str = "none", *, generated_manifest: bool = False) -> str:
    """Compose stable owner hooks; never rewrite another emitter's assembly."""
    if defect not in ("none", "stale", "incomplete", "manifest-write"):
        raise ValueError("unknown scalar join control")
    if defect == "manifest-write" and not generated_manifest:
        raise ValueError("manifest-write control requires the checked production manifest")
    layout = supervisor_context.layout(root)
    address, cap, call, roots = (lifecycle_target._address, lifecycle_target._cap,
                                lifecycle_target._call, lifecycle_target._root)
    send, pending, _ = copy_notification.layout(root)
    init = [*cap(20, "lifecycle_owned_span", copy_partition.OWNED_BYTES, 0xfe),
            "    sc c20, 96(c31)",
            *cap(20, f"lifecycle_owned_span + {copy_partition.STACK_OFFSET}",
                 copy_partition.STACK_BYTES, 0xfe),
            f"    li x5, {copy_partition.STACK_BYTES}", "    cincoffset c20, c20, x5",
            "    sc c20, 104(c31)", "    la c20, scalar_join_copy_code",
            f"    li x5, {copy_partition.CODE_BYTES}", "    csetbounds c20, c20, x5",
            "    li x5, 0x1cb", "    candperm c20, c20, x5",
            "    cgetbase x5, c20", "    li x6, scalar_join_copy_code",
            "    li x3, 20", "    bne x5, x6, lifecycle_fail",
            "    li x5, scalar_join_copy_entry", "    csetaddr c20, c20, x5",
            "    sc c20, 112(c31)", "    sd x0, 120(c31)",
            *address(20, "service_state"), "    sd x0, 0(c20)", "    sd x0, 16(c20)",
            "    li x5, 123", "    sd x5, 64(c20)"]
    after = [*address(20, "acknowledgment"),
             f"    ld x5, {8 * layout['ACK_STATUS']}(c20)"]
    if defect == "stale":
        after += [f"    li x6, {layout['STATUS_STALE']}",
                  "    bne x5, x6, scalar_join_ack_normal", "    ld x5, 0(c20)",
                  "    li x6, 3", "    li x3, 21", "    bne x5, x6, lifecycle_fail",
                  "    ld x5, 120(c31)", "    li x6, 2", "    bne x5, x6, lifecycle_fail",
                  *call("vos_join_dispatchable", ("effects",)),
                  "    bnez x10, lifecycle_fail", *address(20, "service_state"),
                  "    li x5, 1", "    sd x5, 16(c20)", "    j scalar_join_idle",
                  "scalar_join_ack_normal:", *address(20, "acknowledgment"),
                  f"    ld x5, {8 * layout['ACK_STATUS']}(c20)"]
    if defect == "incomplete":
        after += [f"    li x6, {layout['STATUS_INCOMPLETE']}",
                  "    bne x5, x6, scalar_join_not_incomplete",
                  *call("vos_join_incomplete", ("effects", "lifecycle")),
                  "    li x3, 28", "    beqz x10, lifecycle_fail",
                  *address(20, "service_state"), "    li x5, 1", "    sd x5, 16(c20)",
                  "    j scalar_join_idle", "scalar_join_not_incomplete:",
                  *address(20, "acknowledgment"), f"    ld x5, {8 * layout['ACK_STATUS']}(c20)"]
    after += ["    bnez x5, scalar_join_idle",
              f"    ld x5, {8 * layout['ACK_OPERATION']}(c20)",
              f"    li x6, {layout['OP_START']}", "    bne x5, x6, scalar_join_idle",
              "    ld x5, 120(c31)", "    beqz x5, scalar_join_first",
              "    li x6, 2", "    bne x5, x6, scalar_join_idle",
              "    ld x5, 0(c20)", "    li x6, 3", "    bne x5, x6, scalar_join_idle",
              f"    ld x5, {8 * layout['ACK_EPOCH']}(c20)", "    li x6, 2",
              "    bne x5, x6, scalar_join_idle",
              "    li x5, 3", "    j scalar_join_mark", "scalar_join_first:",
              "    ld x5, 0(c20)", "    li x6, 1", "    bne x5, x6, scalar_join_idle",
              f"    ld x5, {8 * layout['ACK_EPOCH']}(c20)",
              "    bne x5, x6, scalar_join_idle", "    li x5, 1",
              "scalar_join_mark:", "    sd x5, 120(c31)",
              *call("vos_join_dispatchable", ("effects",)),
              "    li x3, 23", "    beqz x10, lifecycle_fail",
              *call("vos_join_epoch", ("effects",)), "    li x5, 0xffffffff",
              "    li x3, 24", "    bgtu x10, x5, lifecycle_fail", "    beqz x10, lifecycle_fail",
              *address(19, "restore_context")]
    after += [f"    sc cnull, {8 * register}(c19)" for register in range(33)]
    after += ["    sd x10, 88(c19)", "    lc c20, 104(c31)", "    sc c20, 16(c19)",
              "    lc c20, 96(c31)", "    li x5, 6", "    candperm c20, c20, x5",
              "    sc c20, 80(c19)", "    lc c20, 112(c31)", "    sc c20, 256(c19)"]
    for register, location, permissions in ((12, "service_state + 64", 3),
            (13, "service_state + 72", 7), (14, str(send), 7), (15, str(pending), 7)):
        after += cap(20, location, 8, permissions)
        if register in (13, 15):
            after += ["    sd x0, 0(c20)"]
        if register == 15:
            after += ["    li x5, 3", "    candperm c20, c20, x5"]
        after += [f"    sc c20, {8 * register}(c19)"]
    after += ["    j scalar_join_install", "scalar_join_idle:", *address(19, "restore_context")]
    after += [f"    sc cnull, {8 * register}(c19)" for register in range(33)]
    after += ["    lc c20, 112(c31)", "    li x5, scalar_join_copy_idle",
              "    csetaddr c20, c20, x5", "    sc c20, 256(c19)",
              "scalar_join_install:", *address(20, "service_state"),
              "    li x5, 1", "    sd x5, 0(c20)", *address(20, "saved_clear")]
    after += ["    li x6, 33", "scalar_join_abandon_supervisor:", "    sc cnull, 0(c20)",
              "    cincoffsetimm c20, c20, 8", "    addi x6, x6, -1",
              "    bnez x6, scalar_join_abandon_supervisor", "    ld x7, 48(c31)",
              f"    li x6, {boundary}", "    add x7, x7, x6", "    sd x7, 56(c31)",
              f"    li x6, {service_slot}", "    add x6, x7, x6", "    sd x6, 48(c31)",
              "    lc c20, 16(c31)", "    sd x6, 0(c20)", "    lc c20, 24(c31)",
              "    cmove c31, c19", "scalar_join_padding_sample:", "    ld x5, 0(c20)",
              "    sub x6, x7, x5", "    addi x6, x6, -44", "    li x3, 25",
              "    bltz x6, lifecycle_fail", "    srli x8, x6, 1", "    andi x6, x6, 1",
              "    beqz x6, scalar_join_padding_even", "    nop", "scalar_join_padding_even:",
              "    beqz x8, scalar_join_restore", "scalar_join_padding_loop:", "    addi x8, x8, -1",
              "    bnez x8, scalar_join_padding_loop", "scalar_join_restore:",
              kernel_restore.emit().replace("vos_restore", "scalar_join_restore_image"),
              "scalar_join_return_supervisor:", *roots(), *address(20, "service_state"),
              "    sd x0, 0(c20)", "    j lifecycle_not_done",
              "scalar_join_ack_continue:"]
    fault = ["    csrr x5, mcause", "    li x6, 28", "    li x3, 26",
             "    bne x5, x6, lifecycle_fail", "    cspecialrw c20, mepcc, cnull",
             "    cgetaddr x5, c20", "    li x6, vos_copy_partition_fault",
             "    bne x5, x6, lifecycle_fail", "    ld x5, 120(c31)", "    li x6, 1",
             "    bne x5, x6, scalar_join_second_fault", "    li x5, 2", "    sd x5, 120(c31)",
             "    j scalar_join_return_supervisor", "scalar_join_second_fault:", "    li x6, 3",
             "    bne x5, x6, lifecycle_fail", "    li x5, 4", "    sd x5, 120(c31)",
             "    j lifecycle_finish_check"]
    # The first RETIRE reaction has the initial START receipt's old clock.
    # Withhold its publication once; the next real timer refreshes that clock.
    # This executes the repeated-ACK1 case after the first completed copy fault.
    publish_lines = [f"    ld x5, {8 * layout['REQ_OPERATION']}(c12)",
        f"    li x6, {layout['OP_RETIRE']}", "    bne x5, x6, scalar_join_cut_done",
        f"    ld x5, {8 * layout['ACK_NOW']}(c11)", f"    li x6, {boundary}",
        "    bltu x5, x6, supervisor_poll_return", "scalar_join_cut_done:"]
    if generated_manifest:
        # The production policy's short delay supplies no waiting boundary.
        # Its initial unpublished request supplies the empty control instead.
        publish_lines = []
    if defect == "stale":
        publish_lines += [f"    ld x5, {8 * layout['REQ_EPOCH']}(c12)", "    li x6, 1",
             "    bleu x5, x6, scalar_join_publish_current",
             f"    ld x6, {8 * layout['REQ_OPERATION']}(c12)", f"    li x7, {layout['OP_START']}",
             "    bne x6, x7, scalar_join_publish_current", "    addi x5, x5, -1",
             f"    sd x5, {8 * layout['REQ_EPOCH']}(c12)", "scalar_join_publish_current:"]
    service = "\n".join([".align 16", "scalar_join_copy_code:", cd.normalize(copy),
             copy_target.adapter(root), copy_notification.adapter(root), copy_partition.entry(root),
             "scalar_join_copy_entry:", "    cspecialrw c5, pcc, cnull",
             "scalar_join_copy_base:", "    cgetbase x6, c5", "    li x7, scalar_join_copy_code",
             "    bne x6, x7, vos_copy_partition_failed_fault", "    j vos_copy_partition_entry",
             "scalar_join_copy_idle:", "    wfi", "    j scalar_join_copy_idle",
             "scalar_join_copy_code_end:"])
    return lifecycle_target.source(kernel, supervisor, windows, bitmap, boundary,
        defect=defect if defect in {"incomplete", "manifest-write"} else "none",
        owned_bytes=copy_partition.OWNED_BYTES, initial_empty=generated_manifest,
        service_text=service, init_extra="\n".join(init), after_ack="\n".join(after),
        retire_extra="\n".join(["    lc c20, 96(c31)", copy_partition.clear_span("scalar_join")]),
        fault_handler="" if defect == "manifest-write" else "\n".join(fault),
        supervisor_publish_extra="\n".join(publish_lines),
        timer_extra="\n".join([*address(20, "service_state"), "    ld x5, 0(c20)",
                                 "    beqz x5, scalar_join_timer_supervisor", "    ld x5, 16(c20)",
                                 "    bnez x5, lifecycle_control_pass", "    j scalar_join_return_supervisor",
                                 "scalar_join_timer_supervisor:"]),
        dispatch_handler="\n".join([*roots(), "    ld x5, 120(c31)", "    li x6, 4",
                                      "    li x3, 27", "    bne x5, x6, lifecycle_fail"]))


def observations(log: Path, symbols: dict[str, int], windows: tuple[int, int],
                 bitmap: tuple[int, int], bound: dict[str, object], defect: str,
                 expected_manifest: bytes | None = None) -> dict[str, object]:
    """One streaming pass over actual registers, wire cells and complete storage."""
    pc = previous_pc = order = 0
    registers = dict.fromkeys(range(32), (0, 0))
    owned = bytearray(copy_partition.OWNED_BYTES)
    acknowledgment = bytearray(256)
    tagged: set[int] = set()
    slots: dict[int, tuple[int, int]] = {}
    manifest = (lifecycle_target.ManifestTrace(symbols, expected_manifest)
                if expected_manifest is not None else None)
    entries, faults, scrubs, retire_clean, releases = [], [], [], [], []
    resets: list[CopyReset] = []
    reset_ends = 0
    retire_finishes: list[int] = []
    bitmap_writes, old_tags, fresh_tags, copy_bases = [], [], [], []
    bitmap_effects: list[tuple[int, str, int]] = []
    bitmap_reads = {symbols["lifecycle_bitmap_before_publish"]: "before",
                    symbols["lifecycle_bitmap_readback"]: "readback"}
    old_mask = bitmap[1] * ((1 << lifecycle_target.GRANTS_PER_GENERATION) - 1)
    generations, payloads, notifications = [], [], []
    saved_captures, fresh_images = [], []
    save_expected: dict[int, tuple[int, int]] | None = None
    checks: dict[int, tuple[int, list[int]]] = {}
    for reg, name, extent, perm in ((20, "supervisor_text_base", 65536, 0x1cb),
            (2, "supervisor_stack", lifecycle_target.STACK, 0xfe),
            (10, "supervisor_manifest", lifecycle_target.MANIFEST_SLOT, 3),
            (11, "acknowledgment", 256, 3),
            (12, "request", 512, 7)):
        for suffix, expected in (("tag", 1), ("base", symbols[name]),
                                 ("length", extent), ("permissions", perm)):
            checks[symbols[f"supervisor_cap_{reg}_{suffix}"]] = (expected, [])
    send, _, _ = copy_notification.layout(Path(cast(str, bound["root"])))
    expected_slots = {symbols[name] + offset for name in ("saved_clear", "restore_context")
                      for offset in range(0, 264, 8)}
    mepcc = None
    sample = None
    release = None
    work_start = None
    work_steps = []
    ack_zero, ack_fences, empty_boundaries = [], [], []
    initial_empty = False
    request_fences, refreshed_initial, idle_images, consumer_rows = [], [], [], []
    idle_traps = []
    refusal_order = None
    last_trap = None
    tenant = 0
    table: list[tuple[str, int, int]] = []
    programmed_deadline = None
    phase = 0
    no_ecall = confined = True

    def monitor(lines: Iterable[str]) -> Iterable[str]:
        nonlocal pc, previous_pc, order, mepcc, sample, release, work_start, phase
        nonlocal no_ecall, confined, save_expected, last_trap, tenant, table, programmed_deadline, refusal_order
        nonlocal initial_empty, reset_ends
        for raw in lines:
            text = raw.strip()
            if not trace.COMMIT_RE.fullmatch(text):
                continue
            normalized = trace.ORDER_RE.sub("I ", text)
            kind, fields = kernelrun.parse_record(normalized)
            if kind == "I":
                previous_pc, pc = pc, fields[0]
                order = int(text.split()[1])
                no_ecall &= fields[1] != 0x73
                if manifest is not None:
                    manifest.instruction(pc, fields[1])
                if pc == symbols["lifecycle_timer_entry"]:
                    work_start = order
                if pc == symbols["lifecycle_trap_save_begin"]:
                    save_expected = {symbols["saved_clear"] + 8 * r: registers[r] for r in range(32)}
                    if mepcc is not None:
                        save_expected[symbols["saved_clear"] + 256] = (mepcc[0], mepcc[1])
                if pc == symbols["lifecycle_trap_save_end"]:
                    saved_captures.append(save_expected is not None and len(save_expected) == 33 and
                                          all(slots.get(address) == value for address, value in save_expected.items()))
                if pc == symbols["lifecycle_trap_scrub_end"]:
                    scrubs.append(all(registers[r] == (0, 0) for r in range(1, 31)))
                if pc == symbols["supervisor_entry"]:
                    entries.append(order)
                    allowed = {2, 10, 11, 12}
                    fresh_images.append(previous_pc == symbols["vos_restore_dispatch"] and
                        all(tag == int(r in allowed) and (r in allowed or r == 13 or value == 0)
                            for r, (tag, value) in registers.items() if r))
                if pc == symbols["scalar_join_copy_entry"]:
                    generations.append(registers[11])
                    allowed = {2, 10, 12, 13, 14, 15}
                    fresh_images.append(previous_pc == symbols["scalar_join_restore_image_dispatch"] and
                        all(tag == int(r in allowed) and (r in allowed or r == 11 or value == 0)
                            for r, (tag, value) in registers.items() if r))
                idle_entry = (pc == symbols["scalar_join_copy_idle"] and
                              previous_pc == symbols["scalar_join_restore_image_dispatch"])
                if idle_entry:
                    idle_images.append(all(value == (0, 0) for r, value in registers.items() if r))
                if ((pc in (symbols["supervisor_entry"], symbols["scalar_join_copy_entry"]) or idle_entry)
                        and sample is not None):
                    role = "supervisor" if pc == symbols["supervisor_entry"] else "copy"
                    expected_role, expected_release, expected_deadline = (
                        table[len(releases)] if len(releases) < len(table) else ("exhausted", -1, -1))
                    releases.append({"expected": expected_release, "written": release,
                                     "observed": sample[1] + order - sample[0],
                                     "kind": role, "expected_kind": expected_role, "idle": idle_entry,
                                     "deadline": programmed_deadline, "expected_deadline": expected_deadline})
                    sample = None
                if pc == symbols["k_vos_kernel_lifecycle_prepare"]:
                    consumer_rows.append(tenant == 0 and last_trap == (1, 7))
                if pc == symbols["scalar_join_clear_begin"]:
                    resets.append(CopyReset(symbols["lifecycle_owned_span"], order, order))
                if pc == symbols["scalar_join_clear_end"]:
                    reset_ends += 1
                    if resets:
                        resets[-1].end_order = order
                if pc == symbols["k_vos_kernel_lifecycle_retire_finish"]:
                    retire_finishes.append(order)
                    retire_clean.append(mepcc == (0, 0) and set(slots) == expected_slots and
                                        all(value == (0, 0) for value in slots.values()) and
                                        not any(owned) and not tagged)
            elif kind == "X":
                registers[fields[0]] = (fields[1], fields[2])
                if pc in checks and fields[0] == 5:
                    checks[pc][1].append(fields[2])
                if pc == symbols["scalar_join_copy_base"] and fields[0] == 6:
                    copy_bases.append(fields[2])
                if pc == symbols["lifecycle_old_root_tag"] and fields[0] == 5:
                    old_tags.append(fields[2])
                if pc == symbols["lifecycle_fresh_root_tag"] and fields[0] == 5:
                    fresh_tags.append(fields[2])
            elif kind == "S" and fields[0] == dialect.SCRS["mepcc"]:
                mepcc = fields[1:]
            elif kind == "T":
                last_trap = fields
                if manifest is not None:
                    manifest.end_reaction()
                if fields[0] == 0:
                    faults.append((pc, fields))
                elif tenant == 1 and symbols["scalar_join_copy_idle"] <= pc <= symbols["scalar_join_copy_idle"] + 4:
                    idle_traps.append(order)
            elif kind == "R":
                if manifest is not None:
                    manifest.read(*fields)
                if pc in bitmap_reads:
                    kind = bitmap_reads[pc] if fields[:3] == (bitmap[0], 8, 0) else "invalid"
                    bitmap_effects.append((order, kind, fields[3]))
                if (pc in (symbols["lifecycle_padding_sample"], symbols["scalar_join_padding_sample"])
                        and fields[0] == windows[1]):
                    sample = (order, fields[3])
                    if work_start is not None:
                        work_steps.append(order - work_start + 44)
            elif kind == "W":
                address, width, tag, value = fields
                if resets and resets[-1].end_order is None:
                    resets[-1].store(order, pc == symbols["scalar_join_clear_word"], fields)
                if manifest is not None:
                    manifest.write(address, width, tag, value)
                if address == symbols["kernel_private"] + 56:
                    release = value
                if address == symbols["kernel_private"] + 120:
                    phase = value
                if address == symbols["service_state"]:
                    tenant = value
                if address == windows[0]:
                    programmed_deadline = value
                    if not table:
                        table = table_rows(value, cast(int, bound["padded_boundary_steps"]),
                                           cast(int, bound["copy_slot_steps"]))
                if address < bitmap[0] + 8 and bitmap[0] < address + width:
                    bitmap_writes.append(value)
                    if pc == symbols["lifecycle_bitmap_publish"] and (address, width, tag) == (bitmap[0], 8, 0):
                        bitmap_effects.append((order, "publish", value))
                if address == send and value == 1:
                    notifications.append(order)
                if address == symbols["service_state"] + 72 and width == 1 and value == 123:
                    payloads.append(order)
                if symbols["supervisor_text_base"] <= pc < symbols["supervisor_text_end"]:
                    confined &= any(symbols[name] <= address and address + width <= symbols[name] + size
                                    for name, size in (("request", 512), ("supervisor_stack", lifecycle_target.STACK)))
                if address in expected_slots and width == 8:
                    slots[address] = (tag, value)
                offset = address - symbols["acknowledgment"]
                if offset >= 0 and offset + width <= len(acknowledgment):
                    acknowledgment[offset:offset + width] = value.to_bytes(width, "little")
                if (address == symbols["acknowledgment"] and width == 8 and value == 0 and
                        previous_pc == symbols["lifecycle_ack_publish"]):
                    initial_empty = True
                offset = address - symbols["lifecycle_owned_span"]
                if offset >= 0 and offset + width <= len(owned):
                    owned[offset:offset + width] = value.to_bytes(width, "little")
                    for slot in range(offset // 8, (offset + width - 1) // 8 + 1):
                        tagged.discard(slot)
                    if tag:
                        tagged.add(offset // 8)
                if address == symbols["acknowledgment"] and width == 8 and value != 0:
                    ack_fences.append(previous_pc == symbols["lifecycle_ack_publish"])
                    if value == 2:
                        ack_zero.append(not any(owned) and not tagged)
                    empty_boundaries.append(value)
                    if value == 1:
                        refreshed_initial.append((int.from_bytes(acknowledgment[80:88], "little"), phase))
                    if int.from_bytes(acknowledgment[8:16], "little") in (2, 3):
                        refusal_order = order
                if address == symbols["request"] and width == 8 and value != 0:
                    request_fences.append(previous_pc == symbols["supervisor_publish"])
            yield raw

    with log.open(encoding="utf-8") as lines:
        wire = wire_trace(monitor(lines), request=symbols["request"], acknowledgment=symbols["acknowledgment"],
                          request_words=64, acknowledgment_words=32,
                          supervisor_entry=symbols["supervisor_entry"], supervisor_top=symbols["supervisor_text_end"])
    expected_entries = 2 if defect == "none" else 1
    reqs = [list(item.words[:6]) for item in wire.requests]
    acks = [list(item.words[:12]) for item in wire.acknowledgments]
    if defect == "manifest-write":
        facts = {
            "actual_supervisor_cap_checks": bool(entries) and all(len(values) == len(entries) and
                all(value == expected for value in values) for expected, values in checks.values()),
            "supervisor_stores_confined": confined,
            "no_extra_syscall": no_ecall,
            "manifest_write_fault_at_named_instruction":
                faults == [(symbols["supervisor_permission_control"], (0, 28))],
            "fault_precedes_requests_and_copy": not reqs and not acks and not payloads and
                not notifications and not generations and not bitmap_writes,
        }
        if manifest is not None:
            facts.update(manifest.facts(require_reads=False))
        else:
            facts["exact_generated_manifest_in_target"] = False
        return {"ok": all(facts.values()), "facts": facts, "requests": reqs, "acknowledgments": acks}
    facts = {
        "actual_copy_payload_notification": len(payloads) == len(notifications) == expected_entries,
        "fresh_copy_generations": generations == [(0, n) for n in range(1, expected_entries + 1)],
        "exact_copy_pcc_base": copy_bases == [symbols["scalar_join_copy_code"]] * expected_entries,
        "completed_copy_faults": faults == [(symbols["vos_copy_partition_fault"], (0, 28))] * expected_entries,
        "all_resident_scrubs": bool(scrubs) and all(scrubs),
        "all_33_trap_words_and_tags_saved": bool(saved_captures) and all(saved_captures),
        "fresh_images_exclude_undeclared_roots": bool(fresh_images) and all(fresh_images),
        "save_restore_mepcc_before_completion": retire_clean == [True],
        "whole_owned_zero_at_ack": bool(ack_zero) and all(ack_zero),
        "actual_supervisor_cap_checks": bool(entries) and all(len(values) == len(entries) and
             all(value == expected for value in values) for expected, values in checks.values()),
        "supervisor_stores_confined": confined,
        "no_extra_syscall": no_ecall,
        "ack_sequence_last_fences": bool(ack_fences) and all(ack_fences),
        "request_sequence_last_fences": bool(request_fences) and all(request_fences),
        "ack_consumed_in_later_reaction": set(wire.later_reads) >= ({1, 2} if defect != "incomplete" else {1}),
        "fixed_table_releases": bool(releases) and all(item["expected"] == item["observed"] == item["written"] and
              item["kind"] == item["expected_kind"] and item["deadline"] == item["expected_deadline"] for item in releases),
        "idle_copy_zero_authority": bool(idle_images) and all(idle_images),
        "only_supervisor_rows_consume_requests": bool(consumer_rows) and all(consumer_rows),
        "source_work_account": bool(work_steps) and max(work_steps) <= cast(int, bound["longest_path_steps"]),
        "bitmap_old_and_fresh": bitmap_writes == [old_mask] and old_tags == [0] and fresh_tags == [1],
    }
    if manifest is None:
        facts["refreshed_start_ack_does_not_redispatch"] = (len(refreshed_initial) == 2 and
            refreshed_initial[0][0] < cast(int, bound["padded_boundary_steps"]) <= refreshed_initial[1][0] and
            refreshed_initial[1][1] == 2)
    else:
        facts["start_ack_does_not_redispatch"] = len(refreshed_initial) == 1
    if defect == "incomplete":
        facts["incomplete_refusal"] = len(acks) == 2 and acks[-1][0:2] == [2, 3] and phase == 2
    else:
        facts["actual_start_retire_start"] = [r[:2] for r in reqs] == [[1, 2], [2, 1], [3, 2]]
        facts["empty_and_occupied_boundaries"] = (initial_empty if manifest is not None else
                                                  empty_boundaries.count(2) >= 2)
        facts["fresh_epoch_or_stale_refusal"] = len(acks) == 3 and acks[-1][0:2] == [3, 2 if defect == "stale" else 0] and acks[-1][3] == 2
        facts["final_copy_state"] = phase == (2 if defect == "stale" else 4)
    if defect != "none":
        facts["refusal_preserves_next_idle_copy_row"] = bool(releases) and releases[-1]["idle"] is True and bool(idle_traps) and refusal_order is not None and idle_traps[-1] > refusal_order
    if manifest is not None:
        facts.update(manifest.facts(require_reads=True))
    retirement_finding = None
    try:
        retirements = retirement_acknowledgments(
            wire, bitmap_effects, old_mask,
            supervisor_context.layout(Path(cast(str, bound["root"]))))
    except ValueError as error:
        retirements = []
        retirement_finding = str(error)
    facts["retirement_publication_and_ack_linked"] = (
        retirement_finding is None and len(retirements) == 1
        and retirements[0]["status"] == ("INCOMPLETE" if defect == "incomplete" else "OK")
        and sum(kind == "publish" for _, kind, _ in bitmap_effects) == len(bitmap_writes))
    copy_reset = (resets[0].report(retirements[0], retire_finishes[0])
                  if facts["retirement_publication_and_ack_linked"] and len(resets) == len(retire_finishes) == reset_ends == 1
                  else None)
    facts["all_owned_words_and_tags_cleared"] = copy_reset is not None
    return {"ok": all(facts.values()), "facts": facts, "requests": reqs, "acknowledgments": acks,
            "later_ack_reads": wire.later_reads, "release_instants": releases, "handler_steps": work_steps,
            "retirement_acknowledgments": retirements, "retirement_finding": retirement_finding,
            "copy_reset": copy_reset}


@dataclass(frozen=True)
class TargetCase:
    simulator: Path
    profile: Path
    out: Path
    name: str
    symbols: dict[str, int]
    windows: tuple[int, int]
    bitmap: tuple[int, int]
    bound: dict[str, object]
    instruction_limit: int
    timeout: int
    expected_manifest: bytes | None = None


def execute_case(case: TargetCase) -> dict[str, object]:
    """Independent process, image, log and observer; no shared writes."""
    elf = case.out / f"{case.name}.elf"
    log = case.out / f"{case.name}.trace"
    console = case.out / f"{case.name}.console"
    members = [{"id": member, "entry": f"{case.symbols[label]:#x}"} for member, label in (
        ("kernel", "_start"), ("supervisor", "supervisor_entry"),
        ("copy-service", "scalar_join_copy_entry"))]
    # The read-only manifest control stops at its named supervisor store. Keep
    # all entries visible to the projector so an unexpected copy call still fails.
    expected_members = members[:2] if case.name == "manifest-write" else members
    record: dict[str, object] = {"members": expected_members}
    observation = boot.boot_image(
        [str(case.simulator), "--config", str(case.profile), "--trace-commit",
         "--terminal-log", str(console), "--inst-limit", str(case.instruction_limit), str(elf)],
        console, boot.entries_of({"members": members}), case.symbols["tohost"],
        case.timeout, log, cwd=case.out)
    projection = observation.projection
    events = case.out / f"{case.name}.events"
    events.write_bytes(projection.event_log())
    boot_findings = boot.run_findings(observation, record)
    with log.open(encoding="utf-8") as retained:
        tail = "".join(deque(retained, maxlen=64))
    verdict, code, detail = cd.htif_verdict(tail, observation.returncode)
    observed = observations(log, case.symbols, case.windows, case.bitmap, case.bound, case.name,
                            case.expected_manifest)
    result: dict[str, object] = {"name": case.name, "verdict": verdict, "code": code, "detail": detail,
        "ok": not boot_findings and verdict == "pass" and observed["ok"] is True,
        "observations": observed,
        "source_sha256": receipts.digest(case.out / f"{case.name}.s"),
        "image_sha256": receipts.digest(elf), "trace_sha256": receipts.digest(log),
        "boot_observation": {**boot.expected_block(observation, receipts.digest(elf)),
            "members": expected_members, "records": projection.records,
            "returncode": observation.returncode, "timed_out": observation.timed_out,
            "wall_seconds": observation.wall_seconds, "htif_exit": projection.htif_exit,
            "emulator_verdict": projection.verdict, "findings": boot_findings,
            "production_admission": False, "milestone_acceptance": "open",
            "scope": "bounded scalar checkpoint; reset initialization, no authenticated full-roster boot"}}
    receipts.write(case.out / f"{case.name}.json", result)
    return result


def run(root: Path, out: Path, ccomp: Path, arguments: list[str], simulator: Path,
        build_receipt: Path, timeout: int = 1800, *,
        generated_manifest: bool = False) -> dict[str, object]:
    out.mkdir(parents=True, exist_ok=True)
    receipts.write(out / "report.json", {"ok": False, "status": "incomplete",
                                       "generated_manifest": generated_manifest})
    try:
        provenance, provenance_files = compiler_provenance.read(ccomp)
    except (OSError, ValueError, TypeError) as error:
        receipts.write(out / "report.json", {"status": "refused", "ok": False,
            "stage": "compiler-provenance", "reason": str(error),
            "generated_manifest": generated_manifest, "production_admission": False,
            "milestone_acceptance": "open", "target_execution": False})
        raise
    inputs, model = receipts.inputs(root, *INPUTS), receipts.inputs(root, "model")
    external = {"compiler": receipts.digest(ccomp), "simulator": receipts.digest(simulator)}
    model_receipt = model_build_receipt.capture(build_receipt)
    external["build_receipt"] = model_receipt.sha256
    private = compiler_inputs(arguments)
    model_receipt.require_model(external["simulator"], model)
    args = [str(ccomp), *arguments, "-fverifiedos-typed", f"-I{root / 'components/supervisor/include'}", f"-I{root / 'kernel/include'}"]
    unit = root / "components/supervisor/test/context_join.c"
    snapshot: dict[str, bytes] = {}
    expected_manifest = None
    if generated_manifest:
        unit, snapshot, expected_manifest = lifecycle_target.manifest_unit(root, out)
    unit_bytes = unit.read_bytes() if generated_manifest else b""
    kernel = cd.compile_c([*args, "-DVOS_JOIN_KERNEL", "-DVOS_JOIN_INITIAL_EPOCH=1",
                           f"-DVOS_JOIN_OWNED_BYTES={copy_partition.OWNED_BYTES}"], unit, out / "kernel", timeout)
    supervisor = cd.compile_c(args, root / "components/supervisor/test/context_join.c", out / "supervisor", timeout)
    if generated_manifest:
        lifecycle_target.manifest_unchanged(root, out, snapshot)
        if unit.read_bytes() != unit_bytes:
            raise ValueError("generated scalar join unit changed during compilation")
    config = copy_service.configuration(root)
    (out / "copy_service_config.h").write_text(copy_service.configuration_header(config), encoding="utf-8")
    copy = cd.compile_c([str(ccomp), *arguments, "-fverifiedos-typed", f"-I{out}",
                        f"-I{root / 'components/copy-service/include'}"], root / "components/copy-service/test/target_unit.c", out / "copy", timeout)
    if kernel.stream is None or supervisor.stream is None or copy.stream is None:
        raise ValueError(f"typed join compilation refused: {kernel.said};{supervisor.said};{copy.said}")
    counts = lifecycle_target.instruction_counts(kernel.stream)
    bound = lifecycle_target.longest_path(counts, copy_partition.OWNED_BYTES, 1 << 26)
    copy_counts = lifecycle_target.instruction_counts(copy.stream)
    # In this immutable entry only initialization loops64 times, two one-byte
    # stages run, and the empty submit scan executes zero iterations. The most
    # repeated leaf, occupancy, is called ten times. The uniform1024 multiplier
    # exceeds every whole-body traversal count, including65 initialization
    # traversals and all branch paths. It does not model arbitrary input loads.
    copy_steps = 1024 * sum(copy_counts.values()) + 16384
    service_slot = 1 << copy_steps.bit_length()
    hooks = 4 * (copy_partition.OWNED_BYTES // 8 + 33) + 4096
    hooks += 4 * sum(counts.values())  # actual fault helper and dispatch predicates
    bound["joined_hook_steps"] = hooks
    bound["longest_path_steps"] = cast(int, bound["longest_path_steps"]) + hooks
    boundary = 1 << bound["longest_path_steps"].bit_length()
    backoff_count = (len(json.loads(snapshot["manifest.json"])["payload"]["policy"]["backoff"])
                     if generated_manifest else 1)
    bound.update({"padded_boundary_steps": boundary, "root": str(root), "copy_reaction_steps": copy_steps,
                  "copy_slot_steps": service_slot, "copy_counts": copy_counts,
                  "supervisor_reaction": lifecycle_target.reaction_path(
                      lifecycle_target.instruction_counts(supervisor.stream), backoff_count=backoff_count)})
    instruction_limit = MAX_ROWS * (boundary + max(service_slot, lifecycle_target.SLOT)) + 1048576
    windows = boot_handoff.timer_windows(root)
    probe = asm.Assembler(source(root, kernel.stream, supervisor.stream, copy.stream, windows, (0, 1), boundary,
                                 service_slot, generated_manifest=generated_manifest),
                          "layout", text_base=lifecycle_target.TEXT_BASE, data_base=lifecycle_target.DATA_BASE)
    probe.assemble()
    bitmap = kernel_target.revocation_window(root, probe.symbols["grant_slots"])
    profile = jsonc.load(root / boot_handoff.MAIN_CONFIG)
    if not isinstance(profile, dict):
        raise TypeError("model profile must be an object")
    platform = profile.get("platform")
    if not isinstance(platform, dict):
        raise TypeError("model profile lacks its platform object")
    platform["instructions_per_tick"] = 1
    profile_path = out / "profile.json"
    receipts.write(profile_path, profile)
    cases = []
    controls = ("none", "stale", "incomplete", "manifest-write") if generated_manifest else ("none", "stale", "incomplete")
    for defect in controls:
        emitted = source(root, kernel.stream, supervisor.stream, copy.stream, windows, bitmap, boundary,
                         service_slot, defect, generated_manifest=generated_manifest)
        source_path = out / f"{defect}.s"
        source_path.write_text(emitted, encoding="utf-8")
        assembler = asm.Assembler(emitted, defect, text_base=lifecycle_target.TEXT_BASE, data_base=lifecycle_target.DATA_BASE)
        sections, symbols, entry = assembler.assemble()
        if assembler.symbols["scalar_join_copy_code_end"] - assembler.symbols["scalar_join_copy_code"] > copy_partition.CODE_BYTES:
            raise ValueError("copy code exceeds the exact composed PCC extent")
        elf = out / f"{defect}.elf"
        image.write_elf(elf, sections, symbols, entry)
        cases.append(TargetCase(simulator, profile_path, out, defect, assembler.symbols,
                                windows, bitmap, bound, instruction_limit, timeout, expected_manifest))
    # Assembly and all file creation above are serial. Workers receive immutable
    # source-bound inputs and own only their distinct trace/receipt paths.
    with ProcessPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(execute_case, cases))
    unchanged = inputs == receipts.inputs(root, *INPUTS) and model == receipts.inputs(root, "model")
    unchanged &= private == compiler_inputs(arguments) and external == {
        "compiler": receipts.digest(ccomp), "simulator": receipts.digest(simulator),
        "build_receipt": receipts.digest(build_receipt)}
    if not compiler_provenance.unchanged(provenance_files):
        raise ValueError("contained compiler build receipt changed during execution")
    if generated_manifest:
        lifecycle_target.manifest_unchanged(root, out, snapshot)
        if unit.read_bytes() != unit_bytes:
            raise ValueError("generated scalar join unit changed during execution")
    report = {"compiler_provenance": provenance, "compiler_receipts_sha256": provenance_files,
            "ok": unchanged and len(results) == len(controls) and all(item["ok"] is True for item in results),
              "sources": inputs, "model_sources": model, "external": external, "compiler_inputs": private,
              "bound": bound, "results": results, "limits": LIMITS, "instruction_limit": instruction_limit,
              "timeout_seconds_per_image": timeout, "inputs_unchanged": unchanged,
              "generated_manifest": generated_manifest, "production_admission": False,
              "milestone_acceptance": "open",
              "production_manifest": {name: hashlib.sha256(data).hexdigest() for name, data in snapshot.items()},
              "expected_manifest_sha256": hashlib.sha256(expected_manifest).hexdigest() if expected_manifest is not None else None}
    receipts.write(out / "report.json", report)
    return report

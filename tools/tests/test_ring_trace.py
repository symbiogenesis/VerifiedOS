# SPDX-License-Identifier: Apache-2.0
"""Check interval accounting and independently replay the retained scalar trace."""

import gzip
import hashlib
import json
import tempfile
from dataclasses import replace
from pathlib import Path

from tests.harness import TOOLS, Case, ensure
from vos import asm, copy_notification, copy_service, image
from vos.ring_trace import (
    CompletedTake,
    CopyRingInputs,
    CopyRingLayout,
    DrainObservation,
    observe_bound_copy_ring,
    observe_copy_ring,
)

LAYOUT = CopyRingLayout(0x1000, 0x2000, 1, 0x3000,
                        range(0x10, 0x18, 4), range(0x20, 0x24, 4),
                        range(0x30, 0x38, 4), range(0x50, 0x60, 4),
                        0x4000, 0x4008, 0x40)
type Effect = tuple[int, str]


def _store(address: int, value: int, width: int = 1) -> str:
    return f"W {address:016X} {width} 0 {value:0{width * 2}X}"


def _trace(effects: list[Effect]) -> list[str]:
    return [line
            for order, (pc, effect) in enumerate(effects)
            for line in (f"I {order} {pc:016X} 00000013", effect) if line]


def _reset() -> list[Effect]:
    return [(0x10, _store(LAYOUT.ring_base, 0)),
            (0x14, _store(LAYOUT.ring_base + 1, 0))]


def _take(tail: int, request: int, length: int) -> list[Effect]:
    return [(0x30, ""), (0x50, _store(LAYOUT.length_output, length, 8)),
            (0x54, _store(LAYOUT.request_output, request, 4)),
            (0x34, _store(LAYOUT.ring_base + 1, tail)), (0x38, "")]


def _intervals() -> None:
    head = LAYOUT.ring_base
    send = LAYOUT.send_address
    checkpoint = (LAYOUT.drain_checkpoint, "")
    records = _trace([*_reset(), (0x20, _store(head, 1)), (0x20, _store(head, 2)),
                      (0x80, _store(send, 1, 8)), (0x80, _store(send, 1, 8)),
                      (0x80, _store(send, 2, 8)), *_take(1, 7, 5), checkpoint,
                      *_take(2, 8, 0), checkpoint, (0x30, ""), (0x38, ""), checkpoint,
                      (0x20, _store(head, 3)), (0x20, _store(head, 0)),
                      *_take(3, 9, 1), *_take(0, 7, 3), checkpoint,
                      (0x84, _store(LAYOUT.tohost, 1, 8))])
    result = observe_copy_ring(records, LAYOUT, capacity=2, span=4)
    ensure(result.drains == (DrainObservation(12, 2, (CompletedTake(7, 5),), 2),
                             DrainObservation(18, 1, (CompletedTake(8, 0),), 0),
                             DrainObservation(21, 0, (), 0),
                             DrainObservation(34, 2, (CompletedTake(9, 1), CompletedTake(7, 3)), 0)),
           "interval peaks, empty drains, coalesced sends, or index wrap were misread")
    ensure(tuple(drain.drained_requests for drain in result.drains) == (1, 1, 0, 2),
           "drain counts must be derived from observed completions")
    ensure(result.terminal_order == 35, "terminal instruction position was lost")


def _refusals() -> None:
    head = LAYOUT.ring_base
    checkpoint = (LAYOUT.drain_checkpoint, "")
    terminal = (0x84, _store(LAYOUT.tohost, 1, 8))
    valid = _trace([*_reset(), (0x20, _store(head, 1)), *_take(1, 1, 1),
                    checkpoint, terminal])
    controls = [
        ("missing reset", _trace([_reset()[1], checkpoint, terminal])),
        ("overlapping write", _trace([*_reset(), (0x20, _store(head - 1, 0, 2)),
                                      checkpoint, terminal])),
        ("wrong writer", _trace([*_reset(), (0x90, _store(head, 1)), checkpoint, terminal])),
        ("lost publication", _trace([*_reset(), *_take(1, 1, 1), checkpoint, terminal])),
        ("overfull ring", _trace([*_reset(), *((0x20, _store(head, i)) for i in (1, 2, 3)),
                                 checkpoint, terminal])),
        ("nonconsecutive order", [*valid[:2], *valid[4:]]),
        ("missing drain checkpoint", _trace([*_reset(), terminal])),
        ("missing terminal", valid[:-2]),
        ("nonzero HTIF status", _trace([*_reset(), checkpoint, (0x84, _store(LAYOUT.tohost, 3, 8))])),
        ("post-terminal record", [*valid, "I 10 0000000000000088 00000013"]),
    ]
    for name, records in controls:
        try:
            observe_copy_ring(records, LAYOUT, capacity=2, span=4)
        except ValueError:
            continue
        raise AssertionError(f"{name}: invalid observation accepted")


def _bound_inputs() -> None:
    layout = replace(LAYOUT, send_address=0x5000)
    sections, symbols, entry = asm.Assembler(".text\n" + "nop\n" * 30 + ".data\n.space 0x3010\n",
                                               text_base=0x10, data_base=0x1000).assemble()
    with tempfile.TemporaryDirectory(prefix="vos-ring-elf-") as directory:
        path = Path(directory) / "ring.elf"
        image.write_elf(path, sections, symbols, entry)
        elf = path.read_bytes()

    effects = [*_reset(), (0x20, _store(layout.ring_base, 1)), *_take(1, 7, 5),
               (0x80, _store(layout.send_address, 1, 8)), (layout.drain_checkpoint, ""),
               (0x84, _store(layout.tohost, 1, 8))]
    raw = "\n".join(_trace(effects)).encode()
    expected = CopyRingInputs(hashlib.sha256(elf).hexdigest(), hashlib.sha256(raw).hexdigest(),
                              layout, capacity=2, span=4)
    result = observe_bound_copy_ring(elf, raw, expected)
    ensure(result.drains == (DrainObservation(9, 1, (CompletedTake(7, 5),), 1),),
           "image-bound observation disagrees with the assembled control")

    changed_word = raw.replace(b"0000000000000020 00000013", b"0000000000000020 00000093", 1)
    wrong_entry = raw.replace(b"0000000000000010 00000013", b"0000000000000014 00000013", 1)
    outside_text = raw.replace(b"0000000000000084 00000013", b"0000000000000100 00000013", 1)
    controls = [
        (elf + b"x", raw, expected, "ELF differs from its expected digest"),
        (elf, changed_word, expected, "raw scalar trace differs"),
        (elf, changed_word, replace(expected, raw_trace_sha256=hashlib.sha256(changed_word).hexdigest()),
         "instruction word differs from ELF text"),
        (elf, wrong_entry, replace(expected, raw_trace_sha256=hashlib.sha256(wrong_entry).hexdigest()),
         "starts outside the ELF entry"),
        (elf, outside_text, replace(expected, raw_trace_sha256=hashlib.sha256(outside_text).hexdigest()),
         "instruction is outside aligned ELF text"),
        (elf, raw, replace(expected, layout=replace(layout, take_snapshot=layout.submit)),
         "disjoint aligned loaded code"),
        (elf, raw, replace(expected, layout=replace(layout, drain_checkpoint=0x1000)),
         "checkpoints require aligned loaded instructions"),
        (elf, raw, replace(expected, layout=replace(layout, request_output=0x6000)),
         "aligned loaded writable extents"),
        (elf, raw, replace(expected, layout=replace(layout, send_address=0x2000)),
         "MMIO outside loaded extents"),
    ]
    for candidate_elf, candidate_trace, descriptor, refusal in controls:
        try:
            observe_bound_copy_ring(candidate_elf, candidate_trace, descriptor)
        except ValueError as error:
            ensure(refusal in str(error), f"unexpected image-bound refusal {error}")
            continue
        raise AssertionError(f"image-bound observation omitted refusal {refusal!r}")


def _retained_inputs() -> tuple[bytes, CopyRingInputs, str, int]:
    root = TOOLS.parent
    retained = root / "docs/implementation/retained-evidence"
    runtime = retained / "holdfast-q25bb-standalone-runtime-20261125"
    envelope = retained / "holdfast-q25bb-target-envelope-20261126"
    report = json.loads((runtime / "report.json").read_bytes())
    envelope_report = json.loads((envelope / "archived-notification-envelope.json").read_bytes())
    ensure(envelope_report["elf_sha256"] == report["elf_sha256"],
           "layout and trace describe different executable images")
    stores = [segment for segment in envelope_report["load_segments"] if segment["flags"] & 2]
    ensure(len(stores) == 1, "retained harness requires a single writable load segment")
    # The first object in the harness's separately placed data section is its
    # aligned notification ring. The runtime report records actual adapter PCs.
    symbols = report["assembled_member_ranges"]["src/atomic_target.s"]["vos_copy_symbols"]
    bounds = {name: int(address, 16) for name, address in symbols.items()}
    compiled = report["assembled_member_ranges"]["compiled C"]["vos_copy_symbols"]
    send, _, _ = copy_notification.layout(root)
    # Lay out the retained caller's generated data declarations at the image's
    # bound writable segment. Output addresses come from the declared labels.
    data = copy_notification.controls(root).split("\n.data\n", 1)[1]
    _, labels, _ = asm.Assembler(".data\n" + data, data_base=int(stores[0]["address"], 16)).assemble()
    layout = CopyRingLayout(
        labels["notification_ring"][1], send, 1, int(envelope_report["htif_address"], 16),
        range(bounds["vos_copy_init_generation"], bounds["vos_copy_init_refuse"], 4),
        range(bounds["vos_copy_submit"], bounds["vos_copy_submit_return"], 4),
        range(bounds["vos_copy_take"], bounds["vos_copy_take_return"], 4),
        range(int(compiled["vos_copy_take_snapshot"], 16), int(compiled["vos_copy_target_ring_bytes"], 16), 4),
        labels["notification_length"][1], labels["notification_request"][1],
        bounds["vos_copy_take_return"],
    )
    raw = gzip.decompress((runtime / "standalone-notification.log.gz").read_bytes())
    ensure(hashlib.sha256(raw).hexdigest() == report["raw_log_sha256"], "retained raw trace drift")
    config = copy_service.configuration(root)
    summary = envelope_report["trace_summary"]
    normalized_sha = summary["trace_sha256"]
    retired_instructions = summary["retired_instructions"]
    if not isinstance(normalized_sha, str) or type(retired_instructions) is not int or retired_instructions <= 0:
        raise ValueError("retained trace summary has an invalid digest or instruction count")
    ensure(normalized_sha == report["runtime_observed"]["trace_sha256"],
           "retained normalized trace receipts disagree")
    expected = CopyRingInputs(report["elf_sha256"], report["raw_log_sha256"], layout,
                              config.capacity, config.span)
    return raw, expected, normalized_sha, retired_instructions - 1


def _retained_notification() -> None:
    raw, expected, normalized_sha, terminal_order = _retained_inputs()
    result = observe_copy_ring(raw.decode("utf-8").splitlines(), expected.layout,
                               capacity=expected.capacity, span=expected.span)
    ensure(result.normalized_trace_sha256 == normalized_sha, "retained normalized trace drift")
    ensure(result.drains == (DrainObservation(7141, 1, (CompletedTake(7, 1),), 2),),
           "published index, drained request, or paired send accounting disagrees with the harness")
    ensure(result.terminal_order == terminal_order,
           "expected terminal HTIF write was not observed")


def _malformed_effects() -> None:
    head = LAYOUT.ring_base
    send = LAYOUT.send_address
    checkpoint = (LAYOUT.drain_checkpoint, "")
    terminal = (0x84, _store(LAYOUT.tohost, 1, 8))
    valid = _trace([*_reset(), checkpoint, terminal])
    controls = [
        (f"W {head:016X} 1 0", "malformed scalar commit record"),
        (f" W {head:016X} 1 0 01", "malformed scalar commit record"),
        ("T 0", "malformed scalar commit record"),
        (f"W {send:016X} -1 0 00", "malformed scalar commit record"),
        (f"W {send + 1:016X} 0 0 00", "invalid scalar memory effect width"),
        (f"W {head:016X} 1 0 0001", "invalid scalar memory effect width"),
        (_store(send - 1, 0, 2), "invalid notification send store"),
        (_store(send + 1, 0), "invalid notification send store"),
        (_store(LAYOUT.tohost - 1, 0, 2), "scalar trace does not terminate with HTIF success"),
        (_store(LAYOUT.tohost + 1, 0), "scalar trace does not terminate with HTIF success"),
    ]
    for effect, refusal in controls:
        records = [*valid[:-2], effect, *valid[-2:]]
        try:
            observe_copy_ring(records, LAYOUT, capacity=2, span=4)
        except ValueError as error:
            ensure(str(error) == refusal, f"{effect!r}: unexpected refusal {error}")
            continue
        raise AssertionError(f"malformed effect disappeared from otherwise valid trace: {effect!r}")


def _take_output_refusals() -> None:
    entry, length, request, tail, returned = _take(1, 7, 5)
    prefix = [*_reset(), (0x20, _store(LAYOUT.ring_base, 1))]
    suffix = [(LAYOUT.drain_checkpoint, ""), (0x84, _store(LAYOUT.tohost, 1, 8))]
    controls = [
        ([entry, request, tail, returned], "without one complete pair"),
        ([entry, length, request, returned], "unmatched output stores"),
        ([entry, length, request, tail, returned, *_take(2, 8, 9)[:2]], "quiescent take boundary"),
        ([entry, length, length, request, tail, returned], "invalid copy take output store"),
        ([entry, (0x80, length[1]), request, tail, returned], "invalid copy take output store"),
        ([entry, (0x50, _store(LAYOUT.length_output + 1, 0)), request, tail, returned],
         "invalid copy take output store"),
        ([entry, length, request, tail, length, returned], "invalid copy take output store"),
        ([length, entry, request, tail, returned], "invalid copy take output store"),
    ]
    for effects, refusal in controls:
        try:
            observe_copy_ring(_trace([*prefix, *effects, *suffix]), LAYOUT, capacity=2, span=4)
        except ValueError as error:
            ensure(refusal in str(error), f"unexpected output refusal {error}")
            continue
        raise AssertionError(f"invalid take outputs accepted: {effects!r}")

    records = _trace([*prefix, *_take(1, 7, 5), *suffix])
    ambiguous = replace(LAYOUT, request_output=LAYOUT.length_output + 4)
    try:
        observe_copy_ring(records, ambiguous, capacity=2, span=4)
    except ValueError as error:
        ensure(str(error) == "overlapping copy observation addresses", f"unexpected layout refusal {error}")
    else:
        raise AssertionError("overlapping copy output extents accepted")


def cases() -> list[Case]:
    return [Case("publication, wrap and interval accounting", _intervals),
            Case("incomplete and invalid ring traces are refused", _refusals),
            Case("malformed effects and partial device writes are refused", _malformed_effects),
            Case("successful takes require a pair of scoped request and length stores", _take_output_refusals),
            Case("observations bind exact ELF bytes, layout and retired words", _bound_inputs),
            Case("standalone purecap notification trace", _retained_notification)]

# SPDX-License-Identifier: Apache-2.0
"""Check interval accounting and independently replay the retained scalar trace."""

import gzip
import hashlib
import json

from tests.harness import TOOLS, Case, ensure
from vos import copy_notification, copy_service
from vos.ring_trace import CopyRingLayout, DrainObservation, observe_copy_ring

LAYOUT = CopyRingLayout(0x1000, 0x2000, 1, 0x3000,
                        range(0x10, 0x18, 4), range(0x20, 0x24, 4),
                        range(0x30, 0x34, 4), 0x38)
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


def _intervals() -> None:
    head = LAYOUT.ring_base
    tail = head + 1
    send = LAYOUT.send_address
    checkpoint = (LAYOUT.drain_checkpoint, "")
    records = _trace([*_reset(), (0x20, _store(head, 1)), (0x20, _store(head, 2)),
                      (0x80, _store(send, 1, 8)), (0x80, _store(send, 1, 8)),
                      (0x80, _store(send, 2, 8)), (0x30, _store(tail, 1)), checkpoint,
                      (0x30, _store(tail, 2)), checkpoint, checkpoint,
                      (0x20, _store(head, 3)), (0x20, _store(head, 0)),
                      (0x30, _store(tail, 3)), (0x30, _store(tail, 0)), checkpoint,
                      (0x84, _store(LAYOUT.tohost, 1, 8))])
    result = observe_copy_ring(records, LAYOUT, capacity=2, span=4)
    ensure(result.drains == (DrainObservation(8, 2, 1, 2), DrainObservation(10, 1, 1, 0),
                             DrainObservation(11, 0, 0, 0), DrainObservation(16, 2, 2, 0)),
           "interval peaks, empty drains, coalesced sends, or index wrap were misread")
    ensure(result.terminal_order == 17, "terminal instruction position was lost")


def _refusals() -> None:
    head = LAYOUT.ring_base
    tail = head + 1
    checkpoint = (LAYOUT.drain_checkpoint, "")
    terminal = (0x84, _store(LAYOUT.tohost, 1, 8))
    valid = _trace([*_reset(), (0x20, _store(head, 1)), (0x30, _store(tail, 1)),
                    checkpoint, terminal])
    controls = [
        ("missing reset", _trace([_reset()[1], checkpoint, terminal])),
        ("overlapping write", _trace([*_reset(), (0x20, _store(head - 1, 0, 2)),
                                      checkpoint, terminal])),
        ("wrong writer", _trace([*_reset(), (0x90, _store(head, 1)), checkpoint, terminal])),
        ("lost publication", _trace([*_reset(), (0x30, _store(tail, 1)), checkpoint, terminal])),
        ("overfull ring", _trace([*_reset(), *((0x20, _store(head, i)) for i in (1, 2, 3)),
                                 checkpoint, terminal])),
        ("nonconsecutive order", [*valid[:2], *valid[4:]]),
        ("missing drain checkpoint", _trace([*_reset(), terminal])),
        ("missing terminal", valid[:-2]),
        ("nonzero HTIF status", _trace([*_reset(), checkpoint, (0x84, _store(LAYOUT.tohost, 3, 8))])),
        ("post-terminal record", [*valid, "I 6 0000000000000088 00000013"]),
    ]
    for name, records in controls:
        try:
            observe_copy_ring(records, LAYOUT, capacity=2, span=4)
        except ValueError:
            continue
        raise AssertionError(f"{name}: invalid observation accepted")


def _retained_notification() -> None:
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
    send, _, _ = copy_notification.layout(root)
    layout = CopyRingLayout(
        int(stores[0]["address"], 16), send, 1, int(envelope_report["htif_address"], 16),
        range(bounds["vos_copy_init_generation"], bounds["vos_copy_init_refuse"], 4),
        range(bounds["vos_copy_submit"], bounds["vos_copy_submit_return"], 4),
        range(bounds["vos_copy_take"], bounds["vos_copy_take_return"], 4),
        bounds["vos_copy_take_return"],
    )
    raw = gzip.decompress((runtime / "standalone-notification.log.gz").read_bytes())
    ensure(hashlib.sha256(raw).hexdigest() == report["raw_log_sha256"], "retained raw trace drift")
    config = copy_service.configuration(root)
    result = observe_copy_ring(raw.decode("utf-8").splitlines(), layout,
                               capacity=config.capacity, span=config.span)
    summary = envelope_report["trace_summary"]
    ensure(result.normalized_trace_sha256 == report["runtime_observed"]["trace_sha256"]
           == summary["trace_sha256"],
           "retained normalized trace drift")
    ensure(result.drains == (DrainObservation(7141, 1, 1, 2),),
           "published index, drained request, or paired send accounting disagrees with the harness")
    ensure(result.terminal_order == summary["retired_instructions"] - 1,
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


def cases() -> list[Case]:
    return [Case("publication, wrap and interval accounting", _intervals),
            Case("incomplete and invalid ring traces are refused", _refusals),
            Case("malformed effects and partial device writes are refused", _malformed_effects),
            Case("standalone purecap notification trace", _retained_notification)]

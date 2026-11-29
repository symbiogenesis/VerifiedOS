# SPDX-License-Identifier: Apache-2.0
"""Observe one initialized copy ring in a scalar notification trace."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass

from vos import trace
from vos.kernelrun import parse_record


@dataclass(frozen=True)
class CopyRingLayout:
    ring_base: int
    send_address: int
    notification_identity: int
    tohost: int
    initialize: range
    submit: range
    take: range
    drain_checkpoint: int


@dataclass(frozen=True)
class DrainObservation:
    trace_order: int
    queue_high_water: int
    drained_requests: int
    notification_stores: int


@dataclass(frozen=True)
class CopyRingObservation:
    drains: tuple[DrainObservation, ...]
    terminal_order: int
    normalized_trace_sha256: str


def observe_copy_ring(lines: Iterable[str], layout: CopyRingLayout, *, capacity: int,
                      span: int) -> CopyRingObservation:
    """Use every index publication up to each drain checkpoint and count send writes.

    The caller supplies the actual image's adapter extents and MMIO layout. The
    observer expects an isolated reset followed by ordinary one-slot publications
    and takes, whose index bytes the [target layout unit](../../copy-service/src/target_layout.c)
    checks. A send to the paired identity counts once even when the pending bit
    was already set. Trace order is an instruction index. The caller selects the
    first instruction after the observed drain for its checkpoint.
    """
    if not 0 < capacity < span <= 256:
        raise ValueError("copy ring requires a bounded single-byte index")

    digest = hashlib.sha256()
    drains: list[DrainObservation] = []
    order = pc = -1
    initialized = head = tail = high_water = drained = notifications = 0
    terminal = False
    for raw in lines:
        text = raw.rstrip()
        if not trace.COMMIT_RE.fullmatch(text):
            if text and text.lstrip().split(maxsplit=1)[0] in {"I", "X", "S", "C", "R", "W", "T"}:
                raise ValueError("malformed scalar commit record")
            continue
        if terminal:
            raise ValueError("commit records follow the terminal write")
        record = trace.ORDER_RE.sub("I ", text)
        if order >= 0:
            digest.update(b"\n")
        digest.update(record.encode("utf-8"))
        kind, fields = parse_record(record)
        if kind == "I":
            next_order = int(text.split(maxsplit=2)[1])
            if next_order != order + 1:
                raise ValueError("nonconsecutive scalar trace order")
            order, pc = next_order, fields[0]
            if pc == layout.drain_checkpoint:
                if initialized != 2:
                    raise ValueError("drain before ring initialization")
                drains.append(DrainObservation(order, high_water, drained, notifications))
                high_water, drained, notifications = (head - tail) % span, 0, 0
            continue
        if order < 0 or kind == "T":
            raise ValueError("effects before an instruction or trap in scalar trace")
        if kind in ("R", "W") and (fields[1] <= 0 or len(text.rsplit(" ", 1)[1]) != 2 * fields[1]):
            raise ValueError("invalid scalar memory effect width")
        if kind != "W":
            continue

        address, width, tag, value = fields
        offset = address - layout.ring_base
        if offset < 2 and offset + width > 0:
            if offset not in (0, 1) or width != 1 or tag:
                raise ValueError("invalid copy ring index store")
            if initialized < 2:
                if pc not in layout.initialize or offset != initialized or value != 0:
                    raise ValueError("copy ring initialization does not publish zero indices in order")
                initialized += 1
            elif offset == 0 and pc in layout.submit and value == (head + 1) % span:
                head = value
            elif offset == 1 and pc in layout.take and value == (tail + 1) % span and head != tail:
                tail = value
                drained += 1
            else:
                raise ValueError("unexpected copy ring index publication")
            occupancy = (head - tail) % span
            if occupancy > capacity:
                raise ValueError("copy ring occupancy exceeds capacity")
            high_water = max(high_water, occupancy)
        elif address < layout.send_address + 8 and layout.send_address < address + width:
            if (address, width, tag) != (layout.send_address, 8, 0):
                raise ValueError("invalid notification send store")
            notifications += int(initialized == 2 and value == layout.notification_identity)
        elif address < layout.tohost + 8 and layout.tohost < address + width:
            if (address, width, tag, value) != (layout.tohost, 8, 0, 1):
                raise ValueError("scalar trace does not terminate with HTIF success")
            terminal = True

    if not terminal or not drains:
        raise ValueError("scalar trace requires a completed drain and terminal write")
    return CopyRingObservation(tuple(drains), order, digest.hexdigest())

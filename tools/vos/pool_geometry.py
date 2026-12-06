# SPDX-License-Identifier: Apache-2.0
"""Bounded offline comparison of immutable elastic-pool geometries.

Reports only snapshot-local capacity, not grants, a runtime allocator, or a
demonstration that the composition meets its schedule or holder obligations.
"""

from dataclasses import dataclass, replace
from math import lcm
from typing import Literal

from vos import elastic_pool as pool
from vos import revocation as rev

MAX_SLOTS = 64
MAX_CLASSES = 16
MAX_SNAPSHOTS = 32
MAX_REQUESTS = 128


class GeometryError(ValueError):
    """A layout or the comparison envelope is unsupported."""


@dataclass(frozen=True)
class Hold:
    base: int
    length: int
    phase: Literal["live", "retained"]
    cls: int | None = None  # live allocations keep their exact class


@dataclass(frozen=True)
class Request:
    cls: int
    payload: int


@dataclass(frozen=True)
class Snapshot:
    name: str
    holds: tuple[Hold, ...]
    requests: tuple[Request, ...]


@dataclass(frozen=True)
class ClassResult:
    cls: int
    slots: int
    blocked: int
    requested: int
    fits: int
    refused: int
    slack_bytes: int


@dataclass(frozen=True)
class LayoutResult:
    reserved_span: int
    slot_bytes: int
    gap_bytes: int
    tail_bytes: int
    snapshots: tuple[tuple[ClassResult, ...], ...]


@dataclass(frozen=True)
class Comparison:
    names: tuple[str, ...]
    standing: LayoutResult
    candidate: LayoutResult
    improves_fixture: bool


def _nat(value: int) -> bool:
    return type(value) is int and value >= 0


def _check_plan(plan: pool.Plan) -> None:
    if len(plan.slots) > MAX_SLOTS or len(plan.classes) > MAX_CLASSES:
        raise GeometryError("layout exceeds comparison bounds")
    try:
        plan.validate()
    except pool.PoolError as exc:
        raise GeometryError(str(exc)) from exc


def _align(value: int, alignment: int) -> int:
    return -(-value // alignment) * alignment


def packed(plan: pool.Plan, classes: tuple[int, ...]) -> pool.Plan:
    """Propose an immutable table for one stated class order, not an optimum."""
    _check_plan(plan)
    if not 0 < len(classes) <= MAX_SLOTS:
        raise GeometryError("unsupported class order")
    slots: list[tuple[int, int]] = []
    cursor = plan.base
    for cls in classes:
        if not _nat(cls) or cls >= len(plan.classes):
            raise GeometryError("unknown class")
        kind = plan.classes[cls]
        base = _align(cursor, lcm(kind.alignment, rev.GRANULE))
        slots.append((base, cls))
        cursor = base + kind.length
    candidate = replace(plan, slots=tuple(slots))
    _check_plan(candidate)
    return candidate


def _check_snapshot(plan: pool.Plan, snapshot: Snapshot) -> None:
    if (type(snapshot.name) is not str or not snapshot.name or len(snapshot.holds) > MAX_SLOTS
            or len(snapshot.requests) > MAX_REQUESTS):
        raise GeometryError("invalid snapshot shape or comparison bounds")
    extents: list[tuple[int, int]] = []
    for hold in snapshot.holds:
        if (not _nat(hold.base) or not _nat(hold.length) or hold.length == 0
                or hold.phase not in ("live", "retained")
                or hold.base < plan.base
                or hold.base + hold.length > plan.base + plan.span):
            raise GeometryError("invalid held extent")
        if hold.phase == "live":
            if (hold.cls is None or not _nat(hold.cls) or hold.cls >= len(plan.classes)
                    or hold.length != plan.classes[hold.cls].length):
                raise GeometryError("invalid live extent class")
        elif hold.cls is not None:
            raise GeometryError("retained fragment must not declare a live class")
        top = hold.base + hold.length
        if any(hold.base < hi and lo < top for lo, hi in extents):
            raise GeometryError("overlapping held extents")
        extents.append((hold.base, top))
    for request in snapshot.requests:
        if (not _nat(request.cls) or request.cls >= len(plan.classes)
                or not _nat(request.payload) or request.payload == 0
                or request.payload > plan.classes[request.cls].length):
            raise GeometryError("unsupported request class or payload")


def _granules(base: int, length: int) -> tuple[int, int]:
    return base // rev.GRANULE, _align(base + length, rev.GRANULE) // rev.GRANULE


def _layout(plan: pool.Plan, snapshots: tuple[Snapshot, ...]) -> LayoutResult:
    slots = tuple((base, plan.classes[cls].length, cls) for base, cls in plan.slots)
    slot_bytes = sum(length for _, length, _ in slots)
    span = max(base + length for base, length, _ in slots) - plan.base
    rows: list[tuple[ClassResult, ...]] = []
    for snapshot in snapshots:
        # Keep currently held backing charged under either layout. Live objects
        # additionally require the exact standing slot extent, never a resized
        # replacement. A retained fragment conservatively blocks the whole
        # intersecting revocation granule, not just the named bytes.
        for hold in snapshot.holds:
            if not any((base == hold.base and length == hold.length and cls == hold.cls)
                       if hold.phase == "live" else
                       (base <= hold.base and hold.base + hold.length <= base + length)
                       for base, length, cls in slots):
                raise GeometryError("layout does not retain held extent")
        held = tuple(_granules(hold.base, hold.length) for hold in snapshot.holds)
        blocked: list[int] = [0] * len(plan.classes)
        total: list[int] = [0] * len(plan.classes)
        for base, length, cls in slots:
            total[cls] += 1
            lo, hi = _granules(base, length)
            if any(lo < stop and start < hi for start, stop in held):
                blocked[cls] += 1
        classes: list[ClassResult] = []
        for cls, kind in enumerate(plan.classes):
            payloads = [request.payload for request in snapshot.requests if request.cls == cls]
            if payloads and not total[cls]:
                raise GeometryError("layout omits a demanded class")
            fits = min(len(payloads), total[cls] - blocked[cls])
            classes.append(ClassResult(cls, total[cls], blocked[cls], len(payloads),
                                       fits, len(payloads) - fits,
                                       sum(kind.length - p for p in payloads[:fits])))
        rows.append(tuple(classes))
    return LayoutResult(span, slot_bytes, span - slot_bytes, plan.span - span, tuple(rows))


def compare(standing: pool.Plan, candidate: pool.Plan,
            snapshots: tuple[Snapshot, ...]) -> Comparison:
    """Check both layouts and compare the very same finite demand snapshots."""
    for plan in (standing, candidate):
        _check_plan(plan)
    if replace(standing, slots=candidate.slots) != candidate:
        raise GeometryError("comparison changes the pool envelope or class table")
    if not 0 < len(snapshots) <= MAX_SNAPSHOTS:
        raise GeometryError("missing or excessive comparison snapshots")
    for snapshot in snapshots:
        _check_snapshot(standing, snapshot)
    if len({s.name for s in snapshots}) != len(snapshots):
        raise GeometryError("duplicate comparison snapshots")
    before, after = _layout(standing, snapshots), _layout(candidate, snapshots)
    fits = tuple((left.fits, right.fits)
                 for a, b in zip(before.snapshots, after.snapshots, strict=True)
                 for left, right in zip(a, b, strict=True))
    # A shorter span does not compensate for any class-local lost demand; a
    # capacity gain does not justify increased reserved span in this fixture.
    improved = (all(new >= old for old, new in fits)
                and after.reserved_span <= before.reserved_span
                and (any(new > old for old, new in fits)
                     or after.reserved_span < before.reserved_span))
    return Comparison(tuple(s.name for s in snapshots), before, after, improved)

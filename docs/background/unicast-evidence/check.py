#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay the [finite multiple-unicast certificate](README.md#replay-contract)."""

import argparse
import hashlib
import json
import re
from collections import deque
from itertools import product
from pathlib import Path

TABLES = "c9abcf613071c578e51d9255282b8e2d280fbf5109761d6413b6e02b78564517"
type Direction = tuple[int, int]
type Vector = list[int]


def read_lists(article: Path) -> tuple[set[int], list[int], set[int], set[int]]:
    with article.open("rb") as stream:
        html = stream.read(2_000_001)
    if len(html) > 2_000_000:
        raise ValueError("expected the version 1 HTML article")
    lists = []
    for tag in (b"A1.Ex59.m1", b"A1.Ex60.m1", b"S4.Ex44X.m3", b"S4.Ex44Xa.m3"):
        matches = re.findall(rb'<math id="' + re.escape(tag) + rb'"[^>]*alttext="([^"]*)"', html)
        if len(matches) != 1:
            raise ValueError(f"expected exactly one formula {tag!r}")
        lists.append([int(n) for n in re.findall(rb"[0-9]+", matches[0])])
    if hashlib.sha256(json.dumps(lists).encode()).hexdigest() != TABLES:
        raise ValueError("numerical lists differ from Braverman–He v1")
    removed, order, constants, ignored = lists
    if sorted(order) != list(range(182)) or len(set(removed)) != 175 or not set(removed) <= set(range(910)):
        raise ValueError("invalid order or deletion set")
    if len(set(constants + ignored)) != 18 or not set(constants + ignored) <= set(removed):
        raise ValueError("invalid partition of deleted edges")
    return set(removed), order, set(constants), set(ignored)


# Encode a + b theta as a + 3b, with theta squared equal to -1.
F = range(9)
ADD = [[(x % 3 + y % 3) % 3 + 3 * ((x // 3 + y // 3) % 3) for y in F] for x in F]


def multiply(x: int, y: int) -> int:
    b, a = divmod(x, 3)
    d, c = divmod(y, 3)
    return (a*c - b*d) % 3 + 3 * ((a*d + b*c) % 3)


MUL = [[multiply(x, y) for y in F] for x in F]
CUBE = [MUL[MUL[x][x]][x] for x in F]
TRIPLES = [(0, 0, 1)] + [(0, 1, x) for x in F] + [(1, x, y) for x, y in product(F, repeat=2)]


def graph() -> list[dict[int, int]]:
    """At each vertex map an incidence index to its opposite vertex."""
    adj: list[dict[int, int]] = [{} for _ in range(182)]
    edge = 0
    for point, p in enumerate(TRIPLES):
        for line, q in enumerate(TRIPLES, start=91):
            x, y, z = (MUL[a][b] for a, b in zip(p, q, strict=True))
            if ADD[ADD[x][y]][z] == 0:
                adj[point][edge] = line
                adj[line][edge] = point
                edge += 1
    if edge != 910 or any(len(row) != 10 for row in adj):
        raise ValueError("incorrect incidence graph")
    return adj


def distances(adj: list[dict[int, int]], removed: set[int], demands: set[int]) -> None:
    for start in range(91):
        targets = [v for e, v in adj[start].items() if e in demands]
        distance = {start: 0}
        queue = deque([start])
        while queue:
            u = queue.popleft()
            for edge, v in adj[u].items():
                if edge not in removed and v not in distance:
                    distance[v] = distance[u] + 1
                    queue.append(v)
        if any(distance.get(v) != 5 for v in targets):
            raise ValueError("demand distance differs from five")


def directions(row: dict[int, int], line: bool) -> dict[int, Direction]:
    # Use the exact linear coordinates of each neighbor in the first two.
    neighbors = [TRIPLES[v % 91] for v in row.values()]
    basis = list(zip(neighbors[0], neighbors[1], strict=True))
    coords = {tuple(ADD[MUL[x][a]][MUL[y][b]] for a, b in basis):
              (CUBE[x], CUBE[y]) if line else (x, y) for x, y in product(F, repeat=2)}
    if len(coords) != 81 or any(t not in coords for t in neighbors):
        raise ValueError("bad local basis")
    return {edge: coords[t] for edge, t in zip(row, neighbors, strict=True)}


def det(u: Direction, v: Direction) -> int:
    return ADD[MUL[u[0]][v[1]]][MUL[2][MUL[u[1]][v[0]]]]


def interpolate(known: dict[Direction, Vector], target: Direction) -> Vector:
    if len(known) != 5:
        raise ValueError("expected five distinct inputs")
    result = [0] * 157
    for u, vector in known.items():
        numerator = denominator = 1
        for v in known:
            if u != v:
                numerator = MUL[numerator][det(target, v)]
                denominator = MUL[denominator][det(u, v)]
        if not denominator:
            raise ValueError("singular input directions")
        weight = MUL[denominator].index(numerator)
        result = [ADD[a][MUL[weight][b]] for a, b in zip(result, vector, strict=True)]
    return result


class DecodeError(ValueError):
    """A sink's coefficient vector differs from its demand."""


def replay(adj: list[dict[int, int]], order: list[int], demands: set[int],
           constants: set[int], ignored: set[int], *, corrupt: bool) -> None:
    inputs = {e: [int(e == d) for d in sorted(demands)] for e in demands}
    sent: dict[int, Vector] = {}
    decoded: set[int] = set()
    done: set[int] = set()
    for vertex in order:
        row = adj[vertex]
        coords = directions(row, vertex >= 91)
        known: dict[Direction, Vector] = {}
        outputs = []
        for edge, other in row.items():
            if edge in ignored:
                continue
            if edge in constants:
                known[coords[edge]] = [0] * 157
            elif edge in demands and other not in done:
                known[coords[edge]] = inputs[edge]
            elif edge not in demands and other in done:
                known[coords[edge]] = sent[edge]
            else:
                outputs.append(edge)
        if len(known) != 5:
            raise ValueError(f"wrong number of known values at vertex {vertex}")
        for edge in outputs:
            value = interpolate(known, coords[edge])
            if edge in demands:
                if value != inputs[edge]:
                    raise DecodeError(f"wrong decoded vector for demand {edge}")
                decoded.add(edge)
            elif edge in sent:
                raise ValueError("second transmission on an edge")
            else:
                sent[edge] = [0] * 157 if corrupt and edge == 0 else value
        done.add(vertex)
    if decoded != demands or sent.keys() != set(range(910)) - demands - constants - ignored:
        raise ValueError("incomplete execution")


def check(article: Path) -> None:
    removed, order, constants, ignored = read_lists(article)
    demands = removed - constants - ignored
    adj = graph()
    distances(adj, removed, demands)
    replay(adj, order, demands, constants, ignored, corrupt=False)
    try:
        replay(adj, order, demands, constants, ignored, corrupt=True)
    except DecodeError:
        return
    raise ValueError("zeroing edge 0 did not break decoding")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("article", type=Path)
    try:
        check(parser.parse_args().article)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"FAIL unicast: {error}\n")
    print("ok unicast: 157 sessions at distance five, 735 transmissions, edge-0 control detected")

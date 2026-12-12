#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recheck the twelve finite Hadamard matrices in the [manifest](manifest.json)."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from vos.atomic import atomic_path
from vos.jsonutil import unique_object
from vos.pyversion import require_supported

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "manifest.json"
REPORT = HERE / "verification.json"
MIRROR = "bbeartheancient/hoa64"
FILE_COUNT = 12


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_rows(data: bytes, order: int) -> int:
    """Check H H^T = order I using exact sign and Hamming comparisons."""
    if type(order) is not int or order <= 0:
        raise ValueError("expected a positive order")
    packed_rows: list[int] = []
    reader = csv.reader(io.StringIO(data.decode("ascii")), strict=True)
    for row_number, row in enumerate(reader, start=1):
        if row_number > order or len(row) != order:
            raise ValueError(f"wrong dimensions at row {row_number}")
        packed = 0
        for column, cell in enumerate(row, start=1):
            if cell not in ("1", "-1"):
                raise ValueError(f"non-sign entry at row {row_number}, column {column}")
            if cell == "1":
                packed |= 1 << (column - 1)
        for earlier, old in enumerate(packed_rows, start=1):
            if 2 * (packed ^ old).bit_count() != order:
                raise ValueError(f"nonorthogonal rows {earlier} and {row_number}")
        packed_rows.append(packed)
    if len(packed_rows) != order:
        raise ValueError(f"wrong row count: {len(packed_rows)} instead of {order}")
    return order * (order - 1) // 2


def check_controls() -> None:
    positive = b"1,1,1,1\n1,-1,1,-1\n1,1,-1,-1\n1,-1,-1,1\n"
    if check_rows(positive, 4) != 6:
        raise AssertionError("positive control failed")
    # Distinct rows of 2I - J in order five have distance two but dot product one.
    odd = b"\n".join(b",".join(b"1" if i == j else b"-1" for j in range(5)) for i in range(5))
    for name, data, order in (
        ("flipped sign", positive.replace(b"1", b"-1", 1), 4),
        ("rounded half-distance", odd, 5),
        ("invalid entry", positive.replace(b"1", b"0", 1), 4),
        ("missing row", positive.split(b"\n", 1)[1], 4),
    ):
        try:
            check_rows(data, order)
        except ValueError:
            continue
        raise AssertionError(f"{name} negative control accepted")


def load_manifest() -> dict[str, Any]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    revision = manifest["source_revision"]
    entries = manifest["files"]
    if (manifest["source_repository"] != f"https://github.com/{MIRROR}"
            or not isinstance(revision, str) or not re.fullmatch("[0-9a-f]{40}", revision)):
        raise ValueError("expected the pinned mirror and a full commit hash")
    if not isinstance(entries, list) or len(entries) != FILE_COUNT:
        raise ValueError(f"expected exactly {FILE_COUNT} finite witnesses")
    orders: set[int] = set()
    for entry in entries:
        order = entry["order"]
        if not isinstance(order, int) or order <= 0 or order % 4:
            raise ValueError(f"invalid Hadamard order: {order!r}")
        if order in orders or entry["name"] != f"hadamard_{order}.csv.gz":
            raise ValueError(f"duplicate order or wrong file name: {order}")
        orders.add(order)
        url = f"https://raw.githubusercontent.com/{MIRROR}/{revision}/matrices/{entry['name']}"
        if entry["download_url"] != url:
            raise ValueError(f"URL does not name the pinned file: {order}")
        for digest_key in ("sha256_gzip", "sha256_csv"):
            digest = entry[digest_key]
            if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError(f"invalid {digest_key}: {order}")
    return manifest


def read_matrix(entry: dict[str, Any], input_dir: Path, download: bool) -> bytes:
    path = input_dir / entry["name"]
    if download:
        with urlopen(entry["download_url"], timeout=60) as response:
            compressed = response.read()
    else:
        compressed = path.read_bytes()
    if sha256(compressed) != entry["sha256_gzip"]:
        raise ValueError(f"compressed SHA-256 mismatch: {entry['name']}")
    if download:
        input_dir.mkdir(parents=True, exist_ok=True)
        with atomic_path(path) as pending:
            pending.write_bytes(compressed)
    return compressed


def verify(manifest: dict[str, Any], input_dir: Path, download: bool) -> dict[str, Any]:
    check_controls()
    results = []
    for entry in manifest["files"]:
        compressed = read_matrix(entry, input_dir, download)
        data = gzip.decompress(compressed)
        if sha256(data) != entry["sha256_csv"]:
            raise ValueError(f"decoded SHA-256 mismatch: {entry['name']}")
        pairs = check_rows(data, entry["order"])
        results.append(
            {
                "order": entry["order"],
                "checked_distinct_row_pairs": pairs,
                "sha256_gzip": sha256(compressed),
                "sha256_csv": sha256(data),
                "verdict": "PASS",
            }
        )
        print(f"order {entry['order']}: PASS ({pairs} distinct row pairs)", flush=True)
    return {
        "source_revision": manifest["source_revision"],
        "method": "Exact square dimensions, +/-1 alphabet, and Hamming distance n/2 for every distinct row pair; diagonal norms follow from the sign alphabet.",
        "controls": "Order-4 positive, flipped sign, odd-order half-distance, invalid entry and missing row controls passed.",
        "results": results,
    }


def main() -> None:
    require_supported(ROOT)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, type=Path, help=f"directory for the {FILE_COUNT} .csv.gz files")
    parser.add_argument("--download", action="store_true", help="fetch pinned URLs into the input directory")
    parser.add_argument("--write-report", action="store_true", help="regenerate tracked verification.json")
    args = parser.parse_args()
    report = verify(load_manifest(), args.input_dir, args.download)
    rendered = json.dumps(report, indent=2) + "\n"
    if args.write_report:
        with atomic_path(REPORT) as pending:
            pending.write_text(rendered, encoding="utf-8", newline="")
        print(f"wrote {REPORT}")
    elif rendered != REPORT.read_text(encoding="utf-8"):
        raise ValueError("verification.json differs from the exact rerun")
    else:
        print(f"verified all {len(report['results'])} matrices and the tracked report")


if __name__ == "__main__":
    main()

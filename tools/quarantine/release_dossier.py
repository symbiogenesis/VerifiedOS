# SPDX-License-Identifier: Apache-2.0
"""Check a bounded scalar release-dossier fixture, never a production release."""

import json
import re
from collections.abc import Mapping
from typing import Any

from vos import receipts
from vos.jsonutil import unique_object

SCOPE = "scalar-dossier-fixture"
IDENTITIES = frozenset({
    "profile", "roster", "source_closure", "image", "checker", "schedule", "policy",
    "devicetree", "operating_points", "reservations", "rtl", "netlist", "mask", "lot",
})
CATEGORIES = frozenset({
    "member", "core", "endpoint", "cpu_path", "dma_path", "transition", "workload",
})
_HEADER = {"schema_version", "scope"}
_COMMON = {"configuration", "population", "protections_enabled"}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]*")


class DossierError(ValueError):
    """A dossier is incomplete, inconsistent or not independently bound."""


def _object(value: object, where: str, keys: set[str] | frozenset[str] | None = None) -> dict[str, Any]:
    if not isinstance(value, dict) or (keys is not None and value.keys() != keys):
        raise DossierError(f"{where}: invalid object fields")
    return value


def _name(value: object, where: str) -> str:
    if not isinstance(value, str) or _NAME.fullmatch(value) is None:
        raise DossierError(f"{where}: invalid name")
    return value


def _sha(value: object, where: str) -> str:
    if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
        raise DossierError(f"{where}: invalid SHA-256")
    return value


def _names(value: object, where: str) -> set[str]:
    if not isinstance(value, list):
        raise DossierError(f"{where}: expected name list")
    names = {_name(item, where) for item in value}
    if len(names) != len(value):
        raise DossierError(f"{where}: duplicate name")
    return names


def _hashes(value: object, where: str, keys: set[str] | frozenset[str]) -> dict[str, str]:
    return {name: _sha(digest, f"{where}/{name}")
            for name, digest in _object(value, where, keys).items()}


def _record(data: bytes, where: str, fields: set[str]) -> dict[str, Any]:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise DossierError(f"{where}: unreadable JSON: {error}") from error
    row = _object(value, where, fields | _HEADER)
    if type(row["schema_version"]) is not int or row["schema_version"] != 1 or row["scope"] != SCOPE:
        raise DossierError(f"{where}: invalid fixture scope or version")
    return row


def _population(value: object) -> dict[str, set[str]]:
    rows = {kind: _names(names, f"population/{kind}")
            for kind, names in _object(value, "population", CATEGORIES).items()}
    if any(not names for kind, names in rows.items() if kind != "dma_path"):
        raise DossierError("population: required scalar category is empty")
    return rows


def _configuration(value: object, expected: dict[str, str], where: str) -> None:
    bound = _hashes(value, where, IDENTITIES)
    for name in sorted(IDENTITIES):
        if bound[name] != expected[name]:
            raise DossierError(f"{where}/{name}: configuration differs")


def _protections(value: object, where: str) -> None:
    if value is not True:
        raise DossierError(f"{where}: protections are not enabled")


def _bytes_hashes(blobs: Mapping[str, bytes], expected: dict[str, str], where: str) -> None:
    if blobs.keys() != expected.keys():
        raise DossierError(f"{where}: byte population differs")
    for name, digest in expected.items():
        if not isinstance(blobs[name], bytes) or receipts.digest_bytes(blobs[name]) != digest:
            raise DossierError(f"{where}/{name}: reviewed digest differs")


def _closure(graph: dict[str, set[str]], roots: set[str]) -> None:
    """Reject cycles and evidence not needed by any reviewed subject."""
    done: set[str] = set()
    active: set[str] = set()
    for root in sorted(roots):
        work = [(root, False)]
        while work:
            name, exit_node = work.pop()
            if exit_node:
                active.remove(name)
                done.add(name)
            elif name not in done:
                if name in active:
                    raise DossierError(f"claim/{name}: cyclic dependency")
                active.add(name)
                work.append((name, True))
                work.extend((dependency, False) for dependency in sorted(graph[name]))
    if done != graph.keys():
        raise DossierError("claims: orphaned evidence")


def check(review_bytes: bytes, review_sha256: str, manifest_bytes: bytes,
          configuration_bytes: Mapping[str, bytes], receipt_bytes: Mapping[str, bytes]) -> dict[str, object]:
    """Check independently reviewed bytes and the complete structural fixture join.

    [The product-gate checkpoint](../../docs/implementation/contracts/product-gate.md#7-bounded-scalar-dossier-closure-reader)
    requires the caller to supply the independent expectation identity, not obtain
    it from the candidate manifest. Actual proof, physical and signature replays
    are outside this fixture. There is no production-release path.
    """
    if receipts.digest_bytes(review_bytes) != _sha(review_sha256, "review identity"):
        raise DossierError("review: independent expectation digest differs")
    review = _record(review_bytes, "review", _COMMON | {"claims"})
    manifest = _record(manifest_bytes, "manifest", _COMMON | {"review_sha256", "receipts"})
    if manifest["review_sha256"] != review_sha256:
        raise DossierError("manifest: independent expectation identity differs")
    config = _hashes(review["configuration"], "review configuration", IDENTITIES)
    _configuration(manifest["configuration"], config, "manifest configuration")
    configuration_snapshots = dict(configuration_bytes)
    _bytes_hashes(configuration_snapshots, config, "configuration")
    _protections(review["protections_enabled"], "review")
    _protections(manifest["protections_enabled"], "manifest")

    population = _population(review["population"])
    candidate = _population(manifest["population"])
    for kind in sorted(CATEGORIES):
        if population[kind] != candidate[kind]:
            raise DossierError(f"population/{kind}: differs from review")
    subjects = {(kind, name) for kind, names in population.items() for name in names}
    covered: set[tuple[str, str]] = set()
    roots: set[str] = set()
    graph: dict[str, set[str]] = {}
    assumptions: dict[str, set[str]] = {}
    reviewed_digests: dict[str, str] = {}
    claims = _object(review["claims"], "claims")
    for name, raw in sorted(claims.items()):
        _name(name, "claim identity")
        where = f"claim/{name}"
        claim = _object(raw, where, {"subject", "dependencies", "assumptions", "receipt_sha256"})
        subject = _object(claim["subject"], f"{where}/subject", {"category", "id"})
        kind = _name(subject["category"], f"{where}/category")
        identifier = _name(subject["id"], f"{where}/id")
        if kind == "auxiliary":
            if identifier != name:
                raise DossierError(f"{where}: auxiliary subject must name its claim")
        else:
            key = (kind, identifier)
            if key not in subjects or key in covered:
                raise DossierError(f"{where}: unknown or duplicate population subject")
            covered.add(key)
            roots.add(name)
        dependencies = _names(claim["dependencies"], f"{where}/dependencies")
        if not dependencies <= claims.keys():
            raise DossierError(f"{where}: undeclared dependency")
        graph[name] = dependencies
        assumptions[name] = _names(claim["assumptions"], f"{where}/assumptions")
        reviewed_digests[name] = _sha(claim["receipt_sha256"], f"{where}/receipt")
    if covered != subjects:
        raise DossierError("claims: omitted population subject")
    _closure(graph, roots)

    manifest_digests = _hashes(manifest["receipts"], "manifest receipts", set(claims))
    if manifest_digests != reviewed_digests:
        raise DossierError("manifest receipts: differ from independent review")
    receipt_snapshots = dict(receipt_bytes)
    _bytes_hashes(receipt_snapshots, reviewed_digests, "receipts")
    for name in sorted(claims):
        where = f"receipt/{name}"
        entry = _record(receipt_snapshots[name], where,
                        {"claim", "configuration", "protections_enabled", "dependencies",
                         "assumptions", "verdict"})
        if entry["claim"] != name or entry["verdict"] != "fixture-pass":
            raise DossierError(f"{where}: claim identity or verdict differs")
        _configuration(entry["configuration"], config, f"{where}/configuration")
        _protections(entry["protections_enabled"], where)
        if _names(entry["assumptions"], f"{where}/assumptions") != assumptions[name]:
            raise DossierError(f"{where}: assumptions differ from review")
        expected_dependencies = {dependency: reviewed_digests[dependency] for dependency in graph[name]}
        if _hashes(entry["dependencies"], f"{where}/dependencies", graph[name]) != expected_dependencies:
            raise DossierError(f"{where}: dependency identities differ from review")

    return {"scope": SCOPE, "tier": "research-structure", "decision": "fixture-pass",
            "production_release": False, "review_sha256": review_sha256,
            "manifest_sha256": receipts.digest_bytes(manifest_bytes),
            "claims_checked": len(claims), "subjects_covered": len(subjects)}

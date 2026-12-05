# SPDX-License-Identifier: Apache-2.0
"""Check structural scalar closure with independent identities, never production claims."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from quarantine import release_dossier as dossier
from tests.harness import Case, ensure
from vos import jsonc, receipts

ROOT = Path(__file__).resolve().parents[3]
BASIS = "fixture-basis"
WORKLOAD = "workload/scalar-copy"


def _encode(row: dict[str, Any]) -> bytes:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


@dataclass
class Fixture:
    review: dict[str, Any]
    manifest: dict[str, Any]
    configuration: dict[str, bytes]
    evidence: dict[str, bytes]

    def check(self) -> dict[str, object]:
        review = _encode(self.review)
        return dossier.check(review, receipts.digest_bytes(review), _encode(self.manifest),
                             self.configuration, self.evidence)

    def rebind_review(self) -> None:
        self.manifest["review_sha256"] = receipts.digest_bytes(_encode(self.review))

    def mutate_receipt(self, name: str, mutate: Callable[[dict[str, Any]], None],
                       *, reviewed: bool = False) -> None:
        row = json.loads(self.evidence[name])
        mutate(row)
        data = _encode(row)
        digest = receipts.digest_bytes(data)
        self.manifest["receipts"][name] = digest
        self.evidence[name] = data
        if reviewed:
            self.review["claims"][name]["receipt_sha256"] = digest
            self.rebind_review()


def _fixture() -> Fixture:
    composition = (ROOT / "tools/composer/m8a-composition.json").read_bytes()
    source = json.loads(composition)
    profile = ROOT / source["configuration"]["path"]
    profile_bytes = profile.read_bytes()
    rot_bytes = (ROOT / "model/config/verifiedos-rot.json").read_bytes()
    # The member and selected hart populations come from the independent scalar
    # fixture inputs; endpoint, path, transition and workload facts below are
    # synthetic, exercising join consistency rather than representing a product.
    members = [row["id"] for row in source["members"]]
    main_hart = json.loads(jsonc.strip_comments(profile_bytes.decode()))["platform"]["hartid"]
    rot_hart = json.loads(jsonc.strip_comments(rot_bytes.decode()))["platform"]["hartid"]
    population = {
        "member": members,
        "core": [f"main-hart-{main_hart}", f"rot-hart-{rot_hart}"],
        "endpoint": ["copy"],
        "cpu_path": ["main-copy"],
        "dma_path": ["fixture-dma"],
        "transition": ["restart"],
        "workload": ["scalar-copy"],
    }
    artifacts = {identity: f"synthetic scalar fixture {identity}".encode()
                 for identity in dossier.IDENTITIES}
    artifacts.update({
        "profile": _encode({"main": receipts.digest_bytes(profile_bytes), "rot": receipts.digest_bytes(rot_bytes)}),
        "roster": (ROOT / source["roster"]).read_bytes(),
        "source_closure": composition,
        "checker": (ROOT / "tools/vos/admission_production.py").read_bytes(),
    })
    configuration = {name: receipts.digest_bytes(blob) for name, blob in artifacts.items()}
    header = {"schema_version": 1, "scope": dossier.SCOPE}
    claims: dict[str, Any] = {}
    evidence: dict[str, bytes] = {}

    def claim(name: str, category: str, identifier: str, dependencies: list[str],
              assumptions: list[str]) -> None:
        entry = {**header, "claim": name, "configuration": configuration,
                 "protections_enabled": True, "assumptions": assumptions,
                 "dependencies": {dep: receipts.digest_bytes(evidence[dep]) for dep in dependencies},
                 "verdict": "fixture-pass"}
        evidence[name] = _encode(entry)
        claims[name] = {"subject": {"category": category, "id": identifier},
                        "dependencies": dependencies, "assumptions": assumptions,
                        "receipt_sha256": receipts.digest_bytes(evidence[name])}

    claim(BASIS, "auxiliary", BASIS, [], ["FixtureSyntheticPremise"])
    claim("support", "auxiliary", "support", [BASIS], [])
    for kind, identifiers in population.items():
        for identifier in identifiers:
            claim(f"{kind}/{identifier}", kind, identifier, [BASIS, "support"], [])
    common = {**header, "configuration": configuration, "population": population,
              "protections_enabled": True}
    # Round-trip to avoid review/manifest sharing mutable objects across controls.
    review = json.loads(_encode({**common, "claims": claims}))
    manifest = json.loads(_encode({
        **common, "review_sha256": receipts.digest_bytes(_encode(review)),
        "receipts": {name: row["receipt_sha256"] for name, row in claims.items()},
    }))
    return Fixture(review, manifest, artifacts, evidence)


def _refused(run: Callable[[], object], phrase: str) -> None:
    try:
        run()
    except dossier.DossierError as error:
        ensure(phrase in str(error), f"wrong refusal: {error}")
        return
    raise AssertionError(f"missing refusal: {phrase}")


def _positive() -> None:
    fixture = _fixture()
    result = fixture.check()
    ensure(result["decision"] == "fixture-pass" and result["tier"] == "research-structure"
           and result["production_release"] is False, "fixture must not authorize production")
    ensure(result["subjects_covered"] == sum(map(len, fixture.review["population"].values()))
           and result["claims_checked"] == len(fixture.evidence), "complete nonempty fixture closure")
    # A valid empty DMA category is explicit, not a missing inventory.
    name = fixture.manifest["population"]["dma_path"].pop()
    fixture.review["population"]["dma_path"].remove(name)
    label = f"dma_path/{name}"
    del fixture.manifest["receipts"][label], fixture.review["claims"][label], fixture.evidence[label]
    fixture.rebind_review()
    ensure(fixture.check()["production_release"] is False, "empty DMA category remains fixture-only")


def _drop_population(kind: str) -> None:
    fixture = _fixture()
    fixture.manifest["population"][kind].pop()
    _refused(fixture.check, "population")


def _changed_configuration(name: str) -> None:
    fixture = _fixture()
    replacement = b"other configuration identity"
    fixture.configuration[name] = replacement
    fixture.manifest["configuration"][name] = receipts.digest_bytes(replacement)
    _refused(fixture.check, f"configuration/{name}")


def _substituted_bytes() -> None:
    fixture = _fixture()
    fixture.configuration["checker"] = b"other checker"
    _refused(fixture.check, "configuration/checker: reviewed digest differs")


def _workload_different_lot() -> None:
    fixture = _fixture()
    # Even when the revised receipt digest has been independently recorded, a
    # workload that names another lot cannot join the unchanged configuration.
    fixture.mutate_receipt(WORKLOAD, lambda row: row["configuration"].update(
        lot=receipts.digest_bytes(b"different lot")), reviewed=True)
    _refused(fixture.check, f"receipt/{WORKLOAD}/configuration/lot")


def _workload_protection_disabled() -> None:
    fixture = _fixture()
    fixture.mutate_receipt(WORKLOAD, lambda row: row.update(protections_enabled=False), reviewed=True)
    _refused(fixture.check, f"receipt/{WORKLOAD}: protections")


def _manifest_protection_disabled() -> None:
    fixture = _fixture()
    fixture.manifest["protections_enabled"] = False
    _refused(fixture.check, "manifest: protections")


def _extra_assumption() -> None:
    fixture = _fixture()
    fixture.mutate_receipt(WORKLOAD, lambda row: row["assumptions"].append("UnreviewedPremise"),
                           reviewed=True)
    _refused(fixture.check, f"receipt/{WORKLOAD}: assumptions")


def _missing_dependency() -> None:
    fixture = _fixture()
    fixture.mutate_receipt(WORKLOAD, lambda row: row["dependencies"].pop(BASIS), reviewed=True)
    _refused(fixture.check, f"receipt/{WORKLOAD}/dependencies")


def _wrong_dependency() -> None:
    fixture = _fixture()
    fixture.mutate_receipt(WORKLOAD, lambda row: row["dependencies"].update(
        {BASIS: receipts.digest_bytes(b"changed dependency")}), reviewed=True)
    _refused(fixture.check, f"receipt/{WORKLOAD}: dependency identities")


def _missing_receipt() -> None:
    fixture = _fixture()
    del fixture.evidence[BASIS]
    _refused(fixture.check, "receipts: byte population differs")


def _substituted_receipt() -> None:
    fixture = _fixture()
    fixture.evidence[BASIS] = b"other dependency receipt"
    _refused(fixture.check, f"receipts/{BASIS}: reviewed digest differs")


def _recomputed_manifest_digest() -> None:
    fixture = _fixture()
    # The candidate cannot review a changed receipt by recomputing its digest.
    fixture.mutate_receipt(WORKLOAD, lambda row: row["assumptions"].append("CandidatePremise"))
    _refused(fixture.check, "manifest receipts: differ from independent review")


def _changed_review() -> None:
    fixture = _fixture()
    original = receipts.digest_bytes(_encode(fixture.review))
    fixture.review["claims"][WORKLOAD]["assumptions"].append("CandidatePremise")
    fixture.rebind_review()
    _refused(lambda: dossier.check(_encode(fixture.review), original, _encode(fixture.manifest),
                                  fixture.configuration, fixture.evidence), "review: independent")


def _omitted_claim() -> None:
    fixture = _fixture()
    del fixture.review["claims"][WORKLOAD], fixture.manifest["receipts"][WORKLOAD], fixture.evidence[WORKLOAD]
    fixture.rebind_review()
    _refused(fixture.check, "claims: omitted population subject")


def _cycle() -> None:
    fixture = _fixture()
    fixture.review["claims"][BASIS]["dependencies"] = [WORKLOAD]
    fixture.rebind_review()
    _refused(fixture.check, "cyclic dependency")


def _orphan() -> None:
    fixture = _fixture()
    fixture.review["claims"]["orphan"] = {
        "subject": {"category": "auxiliary", "id": "orphan"},
        "dependencies": [], "assumptions": [], "receipt_sha256": receipts.digest_bytes(b"orphan"),
    }
    fixture.rebind_review()
    _refused(fixture.check, "claims: orphaned evidence")


def _unknown_dependency() -> None:
    fixture = _fixture()
    fixture.review["claims"][WORKLOAD]["dependencies"].append("not-declared")
    fixture.rebind_review()
    _refused(fixture.check, "undeclared dependency")


def _duplicate_json() -> None:
    fixture = _fixture()
    review = _encode(fixture.review)
    manifest = b'{"schema_version":1,' + _encode(fixture.manifest)[1:]
    _refused(lambda: dossier.check(review, receipts.digest_bytes(review), manifest,
                                  fixture.configuration, fixture.evidence), "duplicate JSON key")


def _wrong_scope() -> None:
    fixture = _fixture()
    fixture.manifest["scope"] = "production"
    _refused(fixture.check, "manifest: invalid fixture scope")


def _unknown_field() -> None:
    fixture = _fixture()
    fixture.manifest["production_release"] = True
    _refused(fixture.check, "manifest: invalid object fields")


def cases() -> list[Case]:
    return [
        Case("nonempty-structural-fixture-only", _positive),
        *(Case(f"missing-{kind}", partial(_drop_population, kind))
          for kind in ("core", "endpoint", "dma_path")),
        *(Case(f"changed-{name}", partial(_changed_configuration, name))
          for name in ("image", "checker", "schedule", "policy", "rtl", "mask", "lot")),
        Case("changed-checker-bytes", _substituted_bytes),
        Case("workload-different-lot", _workload_different_lot),
        Case("workload-disabled-protections", _workload_protection_disabled),
        Case("manifest-disabled-protections", _manifest_protection_disabled),
        Case("extra-assumption", _extra_assumption),
        Case("missing-dependency", _missing_dependency),
        Case("wrong-dependency-digest", _wrong_dependency),
        Case("missing-receipt-bytes", _missing_receipt),
        Case("substituted-receipt-bytes", _substituted_receipt),
        Case("recomputed-candidate-digest-is-not-review", _recomputed_manifest_digest),
        Case("changed-review-identity", _changed_review),
        Case("omitted-population-claim", _omitted_claim),
        Case("cyclic-dependencies", _cycle),
        Case("orphaned-claim", _orphan),
        Case("undeclared-dependency", _unknown_dependency),
        Case("duplicate-json-field", _duplicate_json),
        Case("wrong-scope", _wrong_scope),
        Case("unknown-production-flag", _unknown_field),
    ]

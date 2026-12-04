# SPDX-License-Identifier: Apache-2.0
"""Production skeleton, build and derivation joins remain honest whole-image refusals."""

import json
import os
import shutil
from collections.abc import Callable, Generator
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from tests.harness import Case, ensure
from tests.test_composition import (
    ROOT,
    _rebind_inventory_source,
    _resolve_descriptors,
    _sandbox,
    _write,
)
from vos import admission_production as production
from vos import boot, composer, composition, image
from vos.cli import admission as cli

PROJECTIONS = "out/production"
BUILD = "products/build.json"
IMAGE = "products/image.elf"
GRAPH = "products/graph.json"
INSTALL_BLOCKERS = {
    "InstalledArtifactMappingUnavailable": ("M7.1a/M7.1d", ["R-13-003"]),
    "TalCheckerUnavailable": ("R-18-018(b)/M7.1c", ["R-06-008", "R-06-009", "R-18-018"]),
    "SourceCorrespondenceUnavailable": ("M1.4/Q2c", ["R-05-026", "R-13-028"]),
    "CicCheckerUnavailable": ("M7.1c", ["R-06-008", "R-06-010"]),
}

INDEPENDENT_CASES = True


def _record(root: Path) -> dict[str, object]:
    return production.make_record(root, composition.EXAMPLE, PROJECTIONS, BUILD, IMAGE, GRAPH)


def _refused(fn: Callable[[], object], phrase: str | tuple[str, ...]) -> None:
    try:
        fn()
    except (production.ProductionAdmissionError, composition.CompositionError) as error:
        phrases = (phrase,) if isinstance(phrase, str) else phrase
        ensure(any(item in str(error) for item in phrases), f"wrong refusal: {error}")
        return
    raise AssertionError(f"missing refusal: {phrase}")


@contextmanager
def _fixture(*, evidence: bool = True, kernel_status: str | None = None) -> Generator[tuple[Path, dict[str, Any]]]:
    # All products and derivation bytes below are synthetic controls. They supply
    # exact declared identities and a real ELF container, never proof evidence.
    with _sandbox() as (root, raw):
        if kernel_status is not None:
            contract = root / boot.CONTRACT
            lines = contract.read_bytes().splitlines(keepends=True)
            for index, line in enumerate(lines):
                if line.startswith(b"| `kernel` |"):
                    cells = line.split(b"|")
                    cells[4] = f" `{kernel_status}` ".encode()
                    lines[index] = b"|".join(cells)
            contract.write_bytes(b"".join(lines))
        for checker in (*production.CHECKERS, production.POPULATION, production.REGISTER):
            target = root / checker
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / checker, target)
        runtime = [member for member in raw["members"]
                   if member["id"] not in ("composer", "admission")]
        (root / "products").mkdir()
        (root / "derivations").mkdir()
        artifacts = {}
        for index, member in enumerate(runtime):
            artifact = f"products/{member['id']}.bin"
            (root / artifact).write_bytes(f"synthetic artifact for {member['id']}".encode())
            artifacts[member["artifact_slot"]] = composition.reference(root, artifact)
            if evidence:
                derivation = f"derivations/{member['id']}.json"
                (root / derivation).write_bytes(composer.canonical_bytes({
                    "scope": "fixture-reference", "production_admission": False,
                    "binds_sha256": artifacts[member["artifact_slot"]]["sha256"],
                    "steps": [{"judgment": 2, "move": 0, "facet": 0, "site": 0}]}))
                member["derivation"]["source"] = composition.reference(root, derivation)
                member["admission_tier"] = index % 3
        graph = _resolve_descriptors(root, raw)
        memory = boot.regions(root / raw["configuration"]["path"])[0]
        raw["graph_placement"] = {"base": hex(memory.base + 4096), "bytes": len(graph)}
        _write(root, raw)
        image.write_elf(root / IMAGE, [
            image.Section(".text", memory.base, bytearray(b"\x13\0\0\0"), executable=True),
            image.Section(".handler_graph", memory.base + 4096, bytearray(graph))], {}, memory.base)
        (root / GRAPH).write_bytes(graph)
        outputs = composition.projections(root)
        composition.emit(root, composition.EXAMPLE, PROJECTIONS)
        built = composition.build_record(root, composition.EXAMPLE, outputs, artifacts,
                                         composition.reference(root, IMAGE), graph)
        (root / BUILD).write_bytes(composer.canonical_bytes(built))
        yield root, raw


def _bound_refusal() -> None:
    with _fixture() as (root, raw):
        result = _record(root)
        ensure(result["decision"] == "refused" and result["generation_accepted"] is False
               and result["production_admission"] is False, "bound declarations never become evidence")
        expected = ["rot-firmware", "mmode-firmware", "kernel", "supervisor", "crypto-core",
                    "storage", "copy-service"]
        members = cast("list[dict[str, Any]]", result["members"])
        ensure([member["member"] for member in members] == expected,
               "independent complete runtime roster remains present in the refusal")
        built = json.loads((root / BUILD).read_bytes())
        routes = {"rot-firmware": "bootstrap-release", "mmode-firmware": "bootstrap-release",
                  "kernel": "tcb-release", "crypto-core": "tcb-release",
                  "supervisor": "checker-admitted", "storage": "unresolved", "copy-service": "checker-admitted"}
        for member in members:
            declaration = next(item for item in raw["members"] if item["id"] == member["member"])
            ensure(member["artifact"] == built["artifacts"][declaration["artifact_slot"]],
                   "actual member artifact joins its exact declared symbolic slot")
            ensure(member["tier"] == declaration["admission_tier"]
                   and member["derivation"] == declaration["derivation"],
                   "declared tier and source identity survive the join")
            blockers = {blocker["rule"]: blocker for blocker in member["blockers"]}
            route = routes[member["member"]]
            ensure(member["proof_route"] == route and member["route_basis"],
                   "independent reviewed route expectations and their cited grounds survive")
            ensure("DerivationAbsent" not in blockers, "present derivation metadata stays bound")
            if route == "checker-admitted":
                for rule, (owner, requirements) in INSTALL_BLOCKERS.items():
                    ensure(rule in blockers and blockers[rule]["owner"] == owner
                           and blockers[rule]["requirements"] == requirements,
                           "each missing installation prerequisite names its owner and register basis")
            else:
                expected_rule = "ProofRouteUnresolved" if route == "unresolved" else "ReleaseEvidenceUnavailable"
                ensure(expected_rule in blockers and not INSTALL_BLOCKERS.keys() & blockers.keys(),
                       "release and unresolved members retain their own obligations")
        ensure(result["image"] == composition.reference(root, IMAGE)
               and result["graph"] == composition.reference(root, GRAPH), "actual image and graph bytes bind")
        inputs = {ref["path"]: ref["sha256"] for ref in cast("list[dict[str, str]]", result["inputs"])}
        for member in members:
            ref = member["derivation"]["source"]
            ensure(inputs[ref["path"]] == ref["sha256"], "exact derivation source bytes bind")
        ensure(result["schema_version"] == 2 and result["proof_routing"] == {
            "policy": composition.reference(root, production.POPULATION),
            "authority": composition.reference(root, production.REGISTER)}, "review policy and authority bytes bind")
        production.validate_record(root, result)
        ensure(composer.canonical_bytes(_record(root)) == composer.canonical_bytes(result),
               "unchanged joined refusal is deterministic")


def _rebuild(root: Path, raw: dict[str, Any], changed: str) -> None:
    """Rebind an intentional fixture edit through its actual composition inputs."""
    _rebind_inventory_source(root, raw, changed)
    built = json.loads((root / BUILD).read_bytes())
    outputs = composition.projections(root)
    composition.emit(root, composition.EXAMPLE, PROJECTIONS)
    rebuilt = composition.build_record(root, composition.EXAMPLE, outputs, built["artifacts"],
                                       composition.reference(root, IMAGE), (root / GRAPH).read_bytes())
    (root / BUILD).write_bytes(composer.canonical_bytes(rebuilt))


def _policy_schema_and_membership() -> None:
    changes: list[tuple[Callable[[dict[str, Any]], None], str]] = [
        (lambda policy: policy.update(schema_version=True), "invalid schema"),
        (lambda policy: policy.update(schema_version=2), "invalid schema"),
        (lambda policy: policy.update(accepted=True), "invalid schema"),
        (lambda policy: policy.update(members={}), "invalid schema"),
        (lambda policy: policy["members"].pop(), "runtime request membership"),
        (lambda policy: policy["members"].append({"member": "extra", "route": "unresolved",
                                                "requirements": ["R-06-001"]}), "runtime request membership"),
        (lambda policy: policy["members"].append(policy["members"][0]), "repeats a member"),
        (lambda policy: policy["members"][0].update(route="accepted"), "invalid member declaration"),
        (lambda policy: policy["members"][0].update(requirements=[]), "invalid member declaration"),
        (lambda policy: policy["members"][0].update(requirements=["R-05-091", "R-05-091"]),
         "invalid member declaration"),
        (lambda policy: policy["members"][0].update(requirements=[False]), "invalid member declaration"),
        (lambda policy: policy["members"][0].update(tier=0), "invalid member declaration"),
    ]
    for change, phrase in changes:
        with _fixture() as (root, raw):
            output = root / "products/admission.json"
            production.publish_record(root, _record(root), "products/admission.json")
            previous = output.read_bytes()
            path = root / production.POPULATION
            policy = json.loads(path.read_bytes())
            change(policy)
            path.write_bytes(composer.canonical_bytes(policy))
            _rebuild(root, raw, production.POPULATION)
            _refused(lambda: _record(root), phrase)
            ensure(output.read_bytes() == previous, "malformed routing preserves a prior refusal record")
    with _fixture() as (root, raw):
        path = root / production.POPULATION
        path.write_bytes(b'{"schema_version":1,' + path.read_bytes()[1:])
        _rebuild(root, raw, production.POPULATION)
        _refused(lambda: _record(root), "duplicate JSON key")


def _policy_replay() -> None:
    with _fixture() as (root, raw):
        original = _record(root)
        path = root / production.POPULATION
        policy = json.loads(path.read_bytes())
        declaration = next(item for item in policy["members"] if item["member"] == "supervisor")
        declaration["route"] = "unresolved"
        path.write_bytes(composer.canonical_bytes(policy))
        _rebuild(root, raw, production.POPULATION)
        _refused(lambda: production.validate_record(root, original), "differs")
        changed = _record(root)
        member = next(item for item in cast("list[dict[str, Any]]", changed["members"])
                      if item["member"] == "supervisor")
        ensure(member["proof_route"] == "unresolved"
               and "ProofRouteUnresolved" in {item["rule"] for item in member["blockers"]}
               and changed["generation_accepted"] is False,
               "a reviewed policy change is visible and cannot make evidence pass")
    with _fixture() as (root, _raw):
        result = _record(root)
        for field, value in (("proof_route", "checker-admitted"), ("blockers", []), ("route_basis", [])):
            forged = json.loads(composer.canonical_bytes(result))
            forged["members"][0][field] = value
            _refused(lambda forged=forged: production.validate_record(root, forged), "differs")
        forged = json.loads(composer.canonical_bytes(result))
        supervisor = next(member for member in forged["members"] if member["member"] == "supervisor")
        kernel = next(member for member in forged["members"] if member["member"] == "kernel")
        for field in ("proof_route", "route_basis", "blockers"):
            supervisor[field] = kernel[field]
        _refused(lambda: production.validate_record(root, forged), "differs")
        _refused(lambda: production.validate_record(root, dict(result, schema_version=1)), "differs")


def _proof_route_requirements() -> None:
    relative = production.REGISTER
    for change in ("unknown", "retired", "fenced", "storage-blocker", "installed-mapping"):
        with _fixture() as (root, raw):
            destination = "products/admission.json"
            result = _record(root)
            production.publish_record(root, result, destination)
            previous = (root / destination).read_bytes()
            register = root / relative
            original = register.read_text(encoding="utf-8")
            requirement_id = {
                "storage-blocker": "R-06-005", "installed-mapping": "R-13-003",
            }.get(change, "R-05-091")
            requirement = next(line for line in original.splitlines() if line.startswith(f"**{requirement_id}** "))
            if change == "retired":
                replacement = f"~~{requirement}~~"
            elif change == "fenced":
                replacement = f"```md\n{requirement}\n```"
            else:
                replacement = requirement.replace(requirement_id, "R-99-999", 1)
            register.write_text(original.replace(requirement, replacement, 1), encoding="utf-8")
            if change == "storage-blocker":
                policy_file = root / production.POPULATION
                policy = json.loads(policy_file.read_bytes())
                storage = next(member for member in policy["members"] if member["member"] == "storage")
                storage["requirements"].remove(requirement_id)
                policy_file.write_bytes(composer.canonical_bytes(policy))
                _rebind_inventory_source(root, raw, production.POPULATION)
            _rebuild(root, raw, relative)
            _refused(lambda: _record(root), f"inactive requirement {requirement_id}")
            ensure((root / destination).read_bytes() == previous,
                   "an inactive proof-route citation preserves the previous refusal")


def _missing_and_forged_evidence() -> None:
    with _fixture(evidence=False) as (root, _raw):
        result = _record(root)
        install_blockers = {"TierUnassigned", "DerivationAbsent", *INSTALL_BLOCKERS}
        for member in cast("list[dict[str, Any]]", result["members"]):
            rules = {blocker["rule"] for blocker in member["blockers"]}
            if member["proof_route"] == "checker-admitted":
                ensure(install_blockers <= rules,
                       "checker-admitted members report absent admission evidence")
            else:
                ensure(not install_blockers & rules,
                       "release and unresolved routes do not infer admission obligations from the census")
                ensure(bool({"ReleaseEvidenceUnavailable", "ProofRouteUnresolved"} & rules),
                       "release and unresolved routes retain missing-evidence blockers")
            ensure(all(blocker["owner"] for blocker in member["blockers"]), "every blocker names its owner")
        for forged in (dict(result, generation_accepted=True), dict(result, production_admission=True),
                       dict(result, decision="accepted"), dict(result, schema_version=True)):
            _refused(lambda forged=forged: production.validate_record(root, forged), "differs")
        _refused(lambda: production.publish_record(root, dict(result, production_admission=True),
                                                  "products/forged.json"), "differs")
        ensure(not (root / "products/forged.json").exists(), "forged acceptance cannot publish")
        request = root / PROJECTIONS / "admission-request.json"
        value = json.loads(request.read_bytes())
        value["payload"]["members"][0]["certificate"] = {"accepted": True, "steps": []}
        request.write_bytes(composer.canonical_bytes(value))
        _refused(lambda: _record(root), "stale projection")


def _install_obligation_replay() -> None:
    with _fixture() as (root, _raw):
        result = _record(root)
        for rule in INSTALL_BLOCKERS:
            forged = json.loads(composer.canonical_bytes(result))
            copy = next(member for member in forged["members"] if member["member"] == "copy-service")
            copy["blockers"] = [item for item in copy["blockers"] if item["rule"] != rule]
            _refused(lambda forged=forged: production.validate_record(root, forged), "differs")
        current_state = "authenticated current-generation state and successor publication"
        expected = cast("list[str]", result["open"])
        ensure(current_state in expected, "refusal keeps the generation-state join visible")
        forged = dict(result, open=[item for item in expected if item != current_state])
        _refused(lambda: production.validate_record(root, forged), "differs")


def _storage_role_obligations() -> None:
    expected = {
        "StorageFilesystemBoundaryUnavailable": ("M5.3d/M7.1a/M7.1d", ["R-06-006"]),
        "StorageIntegrityReaderBoundaryUnavailable": ("M5.3d/M7.1a/M7.1d", ["R-06-005"]),
        "StorageTransactorBoundaryUnavailable": ("M5.4/M7.1a/M7.1d", ["R-06-005"]),
    }
    for volume in ("system-integrity", "user-data"):
        with _fixture() as (root, raw):
            source = "derivations/storage.json"
            path = root / source
            evidence = json.loads(path.read_bytes())
            evidence.update(volume=volume, accepted=True, proof_route="tcb-release")
            path.write_bytes(composer.canonical_bytes(evidence))
            declaration = next(member for member in raw["members"] if member["id"] == "storage")
            declaration["derivation"]["source"] = composition.reference(root, source)
            _write(root, raw)
            _rebuild(root, raw, source)
            result = _record(root)
            member = next(member for member in cast("list[dict[str, Any]]", result["members"])
                          if member["member"] == "storage")
            blockers = {blocker["rule"]: blocker for blocker in member["blockers"]}
            ensure(member["proof_route"] == "unresolved" and "ProofRouteUnresolved" in blockers,
                   "a volume label and supplied release flags cannot classify a combined installed population")
            for rule, (owner, requirements) in expected.items():
                ensure(rule in blockers and blockers[rule]["owner"] == owner
                       and blockers[rule]["requirements"] == requirements,
                       "each missing installed role names its separate producer and register basis")
            ensure(result["decision"] == "refused" and result["generation_accepted"] is False,
                   "declared storage metadata never supplies release or admission evidence")
            production.validate_record(root, result)
            for rule in expected:
                forged = json.loads(composer.canonical_bytes(result))
                storage = next(item for item in forged["members"] if item["member"] == "storage")
                storage["blockers"] = [item for item in storage["blockers"] if item["rule"] != rule]
                _refused(lambda forged=forged: production.validate_record(root, forged), "differs")


def _roster_status() -> None:
    for status in ("fixture", "executable"):
        with _fixture(kernel_status=status) as (root, _raw):
            result = _record(root)
            member = next(member for member in cast("list[dict[str, Any]]", result["members"])
                          if member["member"] == "kernel")
            rules = {blocker["rule"] for blocker in member["blockers"]}
            ensure(("RosterMemberUnaccepted" in rules) == (status != "executable"),
                   "fixture runtime members are unaccepted by the production boundary")
            ensure("ReleaseEvidenceUnavailable" in rules and result["generation_accepted"] is False,
                   "executable TCB status alone supplies no release evidence")


def _stale_joins() -> None:
    for relative, phrase in ((IMAGE, "image"), (GRAPH, "graph"),
                             ("products/storage.bin", "stale source"),
                             ("derivations/storage.json", "stale source"),
                             (f"{PROJECTIONS}/manifest.c", "stale projection"),
                             (production.POPULATION, ("stale source", "differs")),
                             (production.REGISTER, ("stale source", "differs"))):
        with _fixture() as (root, _raw):
            result = _record(root)
            path = root / relative
            path.write_bytes(path.read_bytes() + b"substitution")
            _refused(lambda result=result: production.validate_record(root, result), phrase)
    with _fixture() as (root, _raw):
        result = _record(root)
        built = json.loads((root / BUILD).read_bytes())
        built["artifacts"]["storage-artifact"] = built["artifacts"]["crypto-core-artifact"]
        (root / BUILD).write_bytes(composer.canonical_bytes(built))
        _refused(lambda: production.validate_record(root, result), "substituted artifact")
    for relative in (BUILD, *production.CHECKERS):
        with _fixture() as (root, _raw):
            result = _record(root)
            path = root / relative
            path.write_bytes(path.read_bytes() + b"\n")
            # A checker shared with composition may refuse at its earlier source
            # or projection binding; a receipt-only checker changes the replay.
            phrase = ("stale source", "stale projection", "differs")
            _refused(lambda result=result: production.validate_record(root, result), phrase)


def _publication_and_cli() -> None:
    with _fixture() as (root, _raw):
        result = _record(root)
        protected = [IMAGE, GRAPH, BUILD, composition.EXAMPLE,
                     "products/storage.bin", "derivations/storage.json",
                     f"{PROJECTIONS}/admission-request.json", production.POPULATION,
                     production.REGISTER, *production.CHECKERS]
        for relative in protected:
            before = (root / relative).read_bytes()
            _refused(lambda relative=relative: production.publish_record(root, result, relative), "overwrite")
            ensure((root / relative).read_bytes() == before, "publication preserves each consumed input")
        alias = root / "products/alias.json"
        os.link(root / "derivations/storage.json", alias)
        _refused(lambda: production.publish_record(root, result, "products/alias.json"), "overwrite")
        for index, relative in enumerate((production.POPULATION, production.REGISTER)):
            route_alias = root / f"products/route-alias-{index}.json"
            before = (root / relative).read_bytes()
            os.link(root / relative, route_alias)
            _refused(lambda route_alias=route_alias: production.publish_record(
                root, result, route_alias.relative_to(root).as_posix()), "overwrite")
            ensure((root / relative).read_bytes() == before, "routing input aliases preserve consumed bytes")
        production.publish_record(root, result, "products/admission.json")
        production.validate_record(root, json.loads((root / "products/admission.json").read_bytes()))
        args = ["production-record", composition.EXAMPLE, "--projections", PROJECTIONS,
                "--build-record", BUILD, "--image", IMAGE, "--graph", GRAPH,
                "--out", "products/cli-admission.json"]
        output = StringIO()
        with patch.object(cli.corpus, "find_root", return_value=root), redirect_stdout(output):
            ensure(cli.main(args) == 1, "CLI never succeeds a generation with an unavailable checker")
            ensure(cli.main(["check-production-record", "products/cli-admission.json"]) == 1,
                   "current refusal replay remains a refused generation")
            saved = root / "products/cli-admission.json"
            original = saved.read_bytes()
            for duplicate in (b'"production_admission":true,', b'"schema_version":true,',
                              b'"image":{"path":"products/substitute.bin","sha256":"forged"},'):
                saved.write_bytes(b"{" + duplicate + original[1:])
                ensure(cli.main(["check-production-record", "products/cli-admission.json"]) == 2,
                       "ambiguous saved production flags and identities are unreadable input")
            saved.write_bytes(original)
            ensure(cli.main(["check-production-record", "products/cli-admission.json"]) == 1,
                   "restored exact refusal record still replays")
        ensure('"production_admission": false' in output.getvalue(), "CLI preserves evidence scope")
        ensure("duplicate JSON key" in output.getvalue(), "saved-record ambiguity receives a named refusal")


def _publication_drift() -> None:
    for relative in ("derivations/storage.json", production.POPULATION, production.REGISTER):
        with _fixture() as (root, _raw):
            result = _record(root)
            path = root / relative
            path.write_bytes(path.read_bytes() + b"\n")
            _refused(lambda root=root, result=result: production.publish_record(
                root, result, "products/admission.json"), "stale admission input")
            ensure(not (root / "products/admission.json").exists(), "drift publishes no record")


def _publication_io_failures() -> None:
    write = Path.write_bytes
    for existing in (False, True):
        for phase in ("write", "replace"):
            with _fixture() as (root, _raw):
                result = _record(root)
                destination = "products/admission.json"
                output = root / destination
                if existing:
                    production.publish_record(root, result, destination)
                previous = output.read_bytes() if existing else None
                failure = OSError(f"injected {phase} failure")

                def interrupted_write(path: Path, data: bytes, output: Path = output,
                                      failure: OSError = failure) -> int:
                    if path.parent == output.parent and path.name.startswith(f".{output.name}."):
                        write(path, data[:17])
                        raise failure
                    return write(path, data)

                control = (patch.object(Path, "write_bytes", interrupted_write) if phase == "write" else
                           patch.object(Path, "replace", side_effect=failure))
                with control:
                    try:
                        production.publish_record(root, result, destination)
                    except OSError as error:
                        ensure(error is failure, "publication preserves the original I/O failure")
                    else:
                        raise AssertionError(f"publication ignored {phase} failure")
                ensure((output.read_bytes() if output.exists() else None) == previous,
                       "failed publication preserves the previous record or absent destination")
                ensure(not list(output.parent.glob(f".{output.name}.*.tmp")),
                       "failed publication removes pending bytes")


def _publication_pending_drift() -> None:
    write = Path.write_bytes
    for relative in ("derivations/storage.json", production.POPULATION, production.REGISTER, IMAGE):
        with _fixture() as (root, _raw):
            result = _record(root)
            destination = "products/admission.json"
            output = root / destination
            production.publish_record(root, result, destination)
            previous = output.read_bytes()
            changed = root / relative
            original = changed.read_bytes()

            def write_then_substitute(path: Path, data: bytes, output: Path = output,
                                      changed: Path = changed, original: bytes = original) -> int:
                count = write(path, data)
                if path.parent == output.parent and path.name.startswith(f".{output.name}."):
                    write(changed, original + b"\n")
                return count

            with patch.object(Path, "write_bytes", write_then_substitute):
                _refused(lambda root=root, result=result, destination=destination:
                         production.publish_record(root, result, destination),
                         ("stale", "differs", "image"))
            ensure(output.read_bytes() == previous, "input drift after writing preserves the prior record")
            ensure(not list(output.parent.glob(f".{output.name}.*.tmp")),
                   "input drift removes the uncommitted replacement")
            write(changed, original)
            production.publish_record(root, result, destination)
            ensure(output.read_bytes() == previous, "unchanged retry publishes the same deterministic refusal")


def _publication_pending_bytes() -> None:
    write = Path.write_bytes
    for existing in (False, True):
        for substitute in (False, True):
            with _fixture() as (root, _raw):
                result = _record(root)
                destination = "products/admission.json"
                output = root / destination
                if existing:
                    production.publish_record(root, result, destination)
                previous = output.read_bytes() if existing else None

                def incomplete_write(path: Path, data: bytes, output: Path = output,
                                     substitute: bool = substitute) -> int:
                    if path.parent == output.parent and path.name.startswith(f".{output.name}."):
                        return write(path, data[:-1] + b" " if substitute else data[:17])
                    return write(path, data)

                with patch.object(Path, "write_bytes", incomplete_write):
                    _refused(lambda root=root, result=result, destination=destination:
                             production.publish_record(root, result, destination),
                             "pending admission record differs")
                ensure((output.read_bytes() if output.exists() else None) == previous,
                       "unexpected pending bytes preserve the previous record or absent destination")
                ensure(not list(output.parent.glob(f".{output.name}.*.tmp")),
                       "unexpected pending bytes are removed")


def _publication_final_recheck() -> None:
    with _fixture() as (root, _raw):
        result = _record(root)
        destination = "products/admission.json"
        output = root / destination
        production.publish_record(root, result, destination)
        previous = output.read_bytes()
        source = root / "derivations/storage.json"
        original = source.read_bytes()
        validate = production.validate_record
        calls = 0

        def drift_after_validation(root_path: Path, record: object) -> None:
            nonlocal calls
            validate(root_path, record)
            calls += 1
            if calls == 2:
                source.write_bytes(original + b"\n")

        with patch.object(production, "validate_record", drift_after_validation):
            _refused(lambda: production.publish_record(root, result, destination), "stale admission input")
        ensure(calls == 2 and output.read_bytes() == previous,
               "the original input fingerprints are checked after the final refusal replay")
        ensure(not list(output.parent.glob(f".{output.name}.*.tmp")), "late drift cleans pending bytes")


def _construction_drift() -> None:
    validate = composition.validate_build_record
    for relative in (IMAGE, GRAPH, "products/storage.bin", "derivations/storage.json",
                     f"{PROJECTIONS}/admission-request.json", BUILD,
                     production.POPULATION, production.REGISTER, *production.CHECKERS):
        with _fixture() as (root, _raw):
            def substituted_join(root_path: Path, source: str, record: object, outputs: dict[str, bytes],
                                 graph_data: bytes, image_ref: dict[str, str], relative: str = relative) -> None:
                validate(root_path, source, record, outputs, graph_data, image_ref)
                path = root_path / relative
                path.write_bytes(path.read_bytes() + b"\n")
            with patch.object(composition, "validate_build_record", substituted_join):
                _refused(lambda: _record(root), "stale admission input")


def _declared_input_paths() -> None:
    with _fixture() as (root, _raw):
        relative = f"{PROJECTIONS}/manifest.c"
        declared = root / relative
        original = root / "products/original-manifest.c"
        replacement = root / "products/changed-manifest.c"
        original.write_bytes(declared.read_bytes())
        replacement.write_bytes(original.read_bytes() + b"changed")
        target = original
        resolve = Path.resolve
        validate_build = composition.validate_build_record
        validate_record = production.validate_record
        replays = 0

        def resolve_input(path: Path, strict: bool = False) -> Path:
            return resolve(target if path == declared else path, strict=strict)

        def redirect_after_build(root_path: Path, source: str, record: object, outputs: dict[str, bytes],
                                 graph_data: bytes, image_ref: dict[str, str]) -> None:
            nonlocal target
            validate_build(root_path, source, record, outputs, graph_data, image_ref)
            target = replacement

        def redirect_after_replay(root_path: Path, record: object) -> None:
            nonlocal target, replays
            validate_record(root_path, record)
            replays += 1
            if replays == 2:
                target = replacement

        with patch.object(Path, "resolve", resolve_input):
            result = _record(root)
            paths = {ref["path"] for ref in cast("list[dict[str, str]]", result["inputs"])}
            ensure(relative in paths and original.relative_to(root).as_posix() not in paths,
                   "the record binds the declared input path")
            with patch.object(composition, "validate_build_record", redirect_after_build):
                _refused(lambda: _record(root), f"stale admission input: {relative}")
            target = original
            destination = "products/admission.json"
            output = root / destination
            production.publish_record(root, result, destination)
            previous = output.read_bytes()
            with patch.object(production, "validate_record", redirect_after_replay):
                _refused(lambda: production.publish_record(root, result, destination),
                         f"stale admission input: {relative}")
            ensure(replays == 2 and output.read_bytes() == previous,
                   "a redirect after the final replay preserves the prior record")
            ensure(not list(output.parent.glob(f".{output.name}.*.tmp")),
                   "redirected input removes pending bytes")


def _current_checker_dependencies() -> None:
    with _fixture() as (root, raw):
        source = "tools/vos/cli/admission.py"
        path = root / source
        path.write_bytes(path.read_bytes() + b"\nfrom vos import checker_fixture\n")
        helper = "tools/vos/checker_fixture.py"
        (root / helper).write_text("raise RuntimeError('must not execute')\n", encoding="utf-8")
        _rebind_inventory_source(root, raw, source)
        built = json.loads((root / BUILD).read_bytes())
        outputs = composition.projections(root)
        composition.emit(root, composition.EXAMPLE, PROJECTIONS)
        rebuilt = composition.build_record(root, composition.EXAMPLE, outputs, built["artifacts"],
                                             composition.reference(root, IMAGE), (root / GRAPH).read_bytes())
        (root / BUILD).write_bytes(composer.canonical_bytes(rebuilt))
        result = _record(root)
        inputs = cast("list[dict[str, str]]", result["inputs"])
        ensure(helper not in production.CHECKERS and any(ref["path"] == helper for ref in inputs),
               "new checker imports in the selected checkout join current refusal-record inputs")
        production.validate_record(root, result)
        (root / helper).unlink()
        _refused(lambda: production.validate_record(root, result), "checker_fixture")


def cases() -> list[Case]:
    return [Case("production joins bind every declared identity but refuse unchecked evidence", _bound_refusal),
            Case("proof-route policy schema and exact runtime membership refuse malformed declarations", _policy_schema_and_membership),
            Case("proof-route changes rebind and forged classifications cannot replay", _policy_replay),
            Case("proof-route citations require active entries in the bound register", _proof_route_requirements),
            Case("missing tiers and derivations remain per-member generation refusals", _missing_and_forged_evidence),
            Case("installation and authenticated-state obligations cannot be removed from replay", _install_obligation_replay),
            Case("both storage volumes retain separate missing installed-role obligations", _storage_role_obligations),
            Case("production status rejects fixtures and retains executable proof obligations", _roster_status),
            Case("image graph artifact derivation and projection substitutions refuse", _stale_joins),
            Case("publication protects consumed bytes and CLI reports a refused generation", _publication_and_cli),
            Case("derivation drift before publication withholds the record", _publication_drift),
            Case("partial writes and replacement failures preserve prior admission records", _publication_io_failures),
            Case("input drift after pending bytes refuses before replacement", _publication_pending_drift),
            Case("short and substituted pending bytes preserve prior admission records", _publication_pending_bytes),
            Case("original fingerprints recheck after final refusal replay", _publication_final_recheck),
            Case("drift after the build join cannot publish stale owner identities", _construction_drift),
            Case("construction and publication recheck the declared paths", _declared_input_paths),
            Case("current checker dependency membership is bound on replay", _current_checker_dependencies)]

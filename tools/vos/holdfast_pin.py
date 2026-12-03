# SPDX-License-Identifier: Apache-2.0
"""Single-owner metadata, inspection, document sync, and checks for the HoldFast pilot pin."""

import hashlib
import json
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, cast

from vos import copy_q25bb_client

PIN_FILE: Final = "tools/holdfast-pin.json"
SCHEMA: Final = "verifiedos-holdfast-pin/1"
EVIDENCE_REL: Final = "docs/implementation/retained-evidence"
REPLAY_KINDS: Final[tuple[str, ...]] = ("q25ba", "q25bb", "q35")
DEFAULT_DOCS: Final[tuple[str, ...]] = (
    "PLAN.md",
    "THIRD-PARTY.md",
    "docs/assurance/sail-memory-bindings.md",
    "docs/implementation/comparisons/resident-backend-distribution.md",
)
Q35_SOURCE_PRODUCERS: Final[tuple[str, ...]] = (
    "docs/assurance/compiler-route-contract.md",
    "docs/language/first-release.md",
    "examples/first_slice.hf",
    "tools/opam/menhir.lock",
    "tools/opam/rocq.lock",
    "tools/rocq/packet_source_correspondence.v",
    "tools/rocq/packet_span_layout.v",
    "tools/rocq/sync_core.v",
    "tools/toolchain/core_soundness.py",
    "tools/toolchain/first_slice.py",
    "tools/toolchain/menhir_fork.py",
    "tools/toolchain/packet_protected.py",
    "tools/toolchain/parser_checked.py",
    "tools/toolchain/verifiedos_handoff.py",
)
Q25BA_IMPACT_PREFIXES: Final[tuple[str, ...]] = (
    "examples/first_slice.hf",
    "tools/rocq/first_slice",
    "tools/rocq/packet_",
    "tools/rocq/sync_core",
    "tools/toolchain/first_slice.py",
    "tools/toolchain/packet_",
    "tools/toolchain/verifiedos_handoff.py",
    "tools/toolchain/core_soundness.py",
)
Q25BB_IMPACT_PREFIXES: Final[tuple[str, ...]] = (
    "examples/copy_service",
    "tools/rocq/copy_service_laws.v",
    "tools/tests/fixtures/q25bb-copy-client",
    "tools/toolchain/copy_service_trial.py",
    "tools/toolchain/cli/holdfast_copy_trial.py",
)

_HEX40_RE: Final = re.compile(r"^[0-9a-f]{40}$")
_HEX64_RE: Final = re.compile(r"^[0-9a-f]{64}$")
_MENHIR_REV_RE: Final = re.compile(r'^SOURCE_REVISION\s*=\s*"([0-9a-f]{40})"', re.MULTILINE)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _git(repo: Path, *args: str) -> bytes:
    resolved = str(repo.resolve())
    return subprocess.check_output(
        [
            "git",
            "--no-lazy-fetch",
            "--no-replace-objects",
            "-c",
            f"safe.directory={resolved}",
            "-C",
            resolved,
            *args,
        ],
        stderr=subprocess.PIPE,
        timeout=30,
    )


def default_holdfast_repo(root: Path) -> Path:
    """Resolve the default sibling HoldFast checkout alongside `root`."""
    return root.resolve().parent / "HoldFast"


def load_pin(root: Path) -> dict[str, Any]:
    """Load and structurally validate `tools/holdfast-pin.json`."""
    path = root / PIN_FILE
    if not path.is_file():
        raise FileNotFoundError(f"missing HoldFast pin file: {path}")
    parsed = json.loads(path.read_text(encoding="utf-8"))
    _require(isinstance(parsed, dict), f"{PIN_FILE}: root must be a JSON object")
    _require(parsed.get("schema") == SCHEMA, f"{PIN_FILE}: expected schema {SCHEMA!r}")
    return cast(dict[str, Any], parsed)


def write_pin(root: Path, data: Mapping[str, Any]) -> None:
    """Write `tools/holdfast-pin.json` in canonical sorted JSON."""
    path = root / PIN_FILE
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def _extract_menhir_revision(source_bytes: bytes) -> str:
    match = _MENHIR_REV_RE.search(source_bytes.decode("utf-8"))
    if match is None:
        raise ValueError("tools/toolchain/menhir_fork.py lacks SOURCE_REVISION")
    return str(match.group(1))


def inspect_holdfast(
    repo: Path,
    pin_doc: Mapping[str, Any],
    target: str | None = None,
) -> dict[str, Any]:
    """Inspect a local HoldFast checkout and compare `target` against the pinned revision."""
    repo = repo.resolve(strict=True)
    _require((repo / ".git").exists(), f"not a Git checkout: {repo}")
    status = _git(repo, "status", "--porcelain").decode("utf-8").strip()
    _require(not status, f"HoldFast checkout has uncommitted changes:\n{status}")

    current = str(pin_doc["revision"])
    _require(_HEX40_RE.fullmatch(current) is not None, f"invalid current pin: {current!r}")
    target_spec = target or "HEAD"
    resolved = _git(repo, "rev-parse", "--verify", f"{target_spec}^{{commit}}").decode("utf-8").strip()
    _require(_HEX40_RE.fullmatch(resolved) is not None, f"invalid resolved revision: {resolved!r}")

    descendant = subprocess.run(
        [
            "git",
            "--no-lazy-fetch",
            "--no-replace-objects",
            "-c",
            f"safe.directory={repo}",
            "-C",
            str(repo),
            "merge-base",
            "--is-ancestor",
            current,
            resolved,
        ],
        capture_output=True,
        check=False,
        timeout=30,
    )
    is_descendant = descendant.returncode == 0
    _require(is_descendant, f"HoldFast revision {resolved} does not descend from {current}")

    reuse_sha = _sha256_bytes(_git(repo, "show", f"{resolved}:REUSE.toml"))
    licenses_tree = _git(repo, "rev-parse", f"{resolved}:LICENSES").decode("utf-8").strip()
    menhir_rev = _extract_menhir_revision(_git(repo, "show", f"{resolved}:tools/toolchain/menhir_fork.py"))

    diff_raw = _git(repo, "diff", "--name-only", "-z", "--no-renames", current, resolved)
    changed_files = sorted(name for name in diff_raw.decode("utf-8").split("\0") if name)
    commit_count = int(_git(repo, "rev-list", "--count", f"{current}..{resolved}").decode("utf-8").strip())

    q35_producers = sorted(set(changed_files) & set(Q35_SOURCE_PRODUCERS))
    q25ba_touched = sorted(
        path for path in changed_files if path.startswith(Q25BA_IMPACT_PREFIXES)
    )
    q25bb_touched = sorted(
        path for path in changed_files if path.startswith(Q25BB_IMPACT_PREFIXES)
    )
    return {
        "holdfast_repo": str(repo),
        "current_revision": current,
        "target_revision": resolved,
        "already_current": current == resolved,
        "descends_from_current": is_descendant,
        "commits_ahead": commit_count,
        "changed_files": changed_files,
        "reuse_toml_sha256": reuse_sha,
        "reuse_toml_changed": reuse_sha != pin_doc.get("reuse_toml_sha256"),
        "licenses_tree_oid": licenses_tree,
        "licenses_tree_changed": licenses_tree != pin_doc.get("licenses_tree_oid"),
        "menhir_fork_revision": menhir_rev,
        "menhir_fork_changed": menhir_rev != pin_doc.get("menhir_fork_revision"),
        "impact": {
            "q35_source_producers_changed": q35_producers,
            "q25ba_inputs_changed": q25ba_touched,
            "q25bb_inputs_changed": q25bb_touched,
        },
    }


def _sync_document_text(
    rel: str,
    text: str,
    *,
    repo_url: str,
    revision: str,
) -> str:
    short = revision[:7]
    escaped_url = re.escape(repo_url)
    updated = re.sub(
        rf"{escaped_url}/(blob|tree)/[0-9a-f]{{40}}",
        rf"{repo_url}/\1/{revision}",
        text,
    )
    if rel == "PLAN.md":
        updated = re.sub(
            r"at revision `[0-9a-f]{40}` as the first HoldFast consumer",
            f"at revision `{revision}` as the first HoldFast consumer",
            updated,
        )
    if rel == "docs/implementation/comparisons/resident-backend-distribution.md":
        updated = re.sub(
            rf"revision \[`[0-9a-f]{{7,40}}`\]\({escaped_url}/tree/[0-9a-f]{{40}}\)",
            f"revision [`{short}`]({repo_url}/tree/{revision})",
            updated,
        )
    return updated


def sync_documents(
    root: Path,
    pin_doc: Mapping[str, Any],
    *,
    revision: str | None = None,
    dry_run: bool = False,
) -> dict[str, list[str]]:
    """Sync pinned HoldFast URLs and pin lines across all `pinned_documents`."""
    target_rev = revision or str(pin_doc["revision"])
    _require(_HEX40_RE.fullmatch(target_rev) is not None, f"invalid target revision: {target_rev!r}")
    repo_url = str(pin_doc["repository_url"]).rstrip("/")
    docs = pin_doc.get("pinned_documents")
    _require(isinstance(docs, list) and bool(docs), "pinned_documents must be a non-empty list")

    changed: list[str] = []
    unchanged: list[str] = []
    for rel in cast(list[str], docs):
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError(f"missing pinned document: {rel}")
        original = path.read_text(encoding="utf-8")
        updated = _sync_document_text(rel, original, repo_url=repo_url, revision=target_rev)
        if updated != original:
            changed.append(rel)
            if not dry_run:
                path.write_text(updated, encoding="utf-8", newline="\n")
        else:
            unchanged.append(rel)
    return {"changed": changed, "unchanged": unchanged}


def _check_manifest_entry(
    evidence_root: Path,
    entry: Mapping[str, Any],
    label: str,
) -> tuple[Path, dict[str, Any]] | None:
    rel = entry.get("path")
    sha = entry.get("sha256")
    if not isinstance(rel, str) or not rel.endswith("/manifest.json"):
        return None
    if not isinstance(sha, str) or _HEX64_RE.fullmatch(sha) is None:
        return None
    manifest_path = (evidence_root / rel).resolve()
    if not manifest_path.is_relative_to(evidence_root.resolve()) or not manifest_path.is_file():
        return None
    if _sha256_file(manifest_path) != sha:
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    _require(isinstance(manifest, dict) and isinstance(manifest.get("files"), dict),
             f"{label}: malformed manifest.json at {rel}")
    return manifest_path, cast(dict[str, Any], manifest)


def _load_bundle_member_json(
    bundle_dir: Path,
    manifest: Mapping[str, Any],
    member_name: str,
) -> dict[str, Any]:
    files = cast(Mapping[str, Any], manifest["files"])
    if member_name not in files:
        raise ValueError(f"{bundle_dir.name}: missing manifest entry {member_name}")
    entry = cast(Mapping[str, Any], files[member_name])
    member_path = bundle_dir / str(entry.get("path", member_name))
    if not member_path.is_file():
        raise FileNotFoundError(f"{bundle_dir.name}: missing member file {member_name}")
    raw = member_path.read_bytes()
    expected_sha = entry.get("sha256")
    expected_bytes = entry.get("bytes")
    if _sha256_bytes(raw) != expected_sha or len(raw) != expected_bytes:
        raise ValueError(f"{bundle_dir.name}: member {member_name} digest or byte count mismatch")
    loaded = json.loads(raw.decode("utf-8"))
    _require(isinstance(loaded, dict), f"{bundle_dir.name}: {member_name} must be a JSON object")
    return cast(dict[str, Any], loaded)


def check_pin(root: Path) -> list[str]:
    """Validate `tools/holdfast-pin.json`, its retained bundles, and all pinned documents."""
    findings: list[str] = []
    try:
        pin_doc = load_pin(root)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return [str(error)]

    for field in ("revision", "previous_revision", "licenses_tree_oid", "menhir_fork_revision"):
        value = pin_doc.get(field)
        if not isinstance(value, str) or _HEX40_RE.fullmatch(value) is None:
            findings.append(f"{PIN_FILE}: {field} must be a 40-hex SHA, got {value!r}")

    reuse_sha = pin_doc.get("reuse_toml_sha256")
    if not isinstance(reuse_sha, str) or _HEX64_RE.fullmatch(reuse_sha) is None:
        findings.append(f"{PIN_FILE}: reuse_toml_sha256 must be a 64-hex SHA-256, got {reuse_sha!r}")

    repo_url = pin_doc.get("repository_url")
    if not isinstance(repo_url, str) or not repo_url.startswith("https://"):
        findings.append(f"{PIN_FILE}: repository_url must be an HTTPS URL, got {repo_url!r}")
        repo_url = ""

    docs = pin_doc.get("pinned_documents")
    if not isinstance(docs, list) or not docs or not all(isinstance(item, str) for item in docs):
        findings.append(f"{PIN_FILE}: pinned_documents must be a non-empty list of paths")
        docs = []

    revision = str(pin_doc.get("revision", ""))
    evidence_root = root / EVIDENCE_REL

    replays = pin_doc.get("replays")
    if not isinstance(replays, dict) or set(replays) != set(REPLAY_KINDS):
        findings.append(f"{PIN_FILE}: replays must define exact keys {list(REPLAY_KINDS)}")
        replays = {}

    for kind in REPLAY_KINDS:
        raw_entry = replays.get(kind)
        if not isinstance(raw_entry, dict):
            findings.append(f"{PIN_FILE}: replays.{kind} must be an object")
            continue
        try:
            resolved = _check_manifest_entry(evidence_root, raw_entry, f"replays.{kind}")
            if resolved is None:
                findings.append(
                    f"{PIN_FILE}: replays.{kind} manifest missing or SHA-256 mismatch: {raw_entry.get('path')!r}"
                )
                continue
            manifest_path, manifest = resolved
            bundle_dir = manifest_path.parent
            if kind == "q25ba":
                comparison = _load_bundle_member_json(bundle_dir, manifest, "comparison.json")
                if comparison.get("producer_revision") != revision:
                    findings.append(
                        f"{bundle_dir.name}: comparison.json producer_revision "
                        f"({comparison.get('producer_revision')!r}) != {revision!r}"
                    )
                findings.extend(
                    f"{bundle_dir.name}: comparison.json sets {flag}=True"
                    for flag in ("artifact_accepted", "production_admission", "full_machine_refinement_closed")
                    if comparison.get(flag) is True
                )
                if "handoff-verify.json" in manifest["files"]:
                    verify = _load_bundle_member_json(bundle_dir, manifest, "handoff-verify.json")
                    if verify.get("git_revision") != revision:
                        findings.append(
                            f"{bundle_dir.name}: handoff-verify.json git_revision != {revision!r}"
                        )
                    findings.extend(
                        f"{bundle_dir.name}: handoff-verify.json {flag} must be False"
                        for flag in ("artifact_accepted", "production_admission", "full_machine_refinement_closed")
                        if verify.get(flag) is not False
                    )
            elif kind == "q25bb":
                comparison = _load_bundle_member_json(bundle_dir, manifest, "comparison.json")
                if comparison.get("holdfast_revision") != revision:
                    findings.append(
                        f"{bundle_dir.name}: comparison.json holdfast_revision "
                        f"({comparison.get('holdfast_revision')!r}) != {revision!r}"
                    )
                for flag, expected in copy_q25bb_client.NON_ACCEPTANCE_FLAGS.items():
                    if comparison.get(flag) is not expected:
                        findings.append(
                            f"{bundle_dir.name}: comparison.json {flag} must be {expected!r}"
                        )
            elif kind == "q35":
                report = _load_bundle_member_json(bundle_dir, manifest, "report.json")
                hf = report.get("holdfast")
                if not isinstance(hf, dict) or hf.get("revision") != revision:
                    findings.append(
                        f"{bundle_dir.name}: report.json holdfast.revision != {revision!r}"
                    )
        except (OSError, ValueError, json.JSONDecodeError) as error:
            findings.append(f"replays.{kind}: {error}")

    historical = pin_doc.get("historical_replays")
    if not isinstance(historical, list):
        findings.append(f"{PIN_FILE}: historical_replays must be a list")
    else:
        for index, raw_item in enumerate(historical):
            if not isinstance(raw_item, dict):
                findings.append(f"{PIN_FILE}: historical_replays[{index}] must be an object")
                continue
            try:
                if _check_manifest_entry(evidence_root, raw_item, f"historical_replays[{index}]") is None:
                    findings.append(
                        f"{PIN_FILE}: historical_replays[{index}] manifest missing or SHA-256 mismatch: "
                        f"{raw_item.get('path')!r}"
                    )
            except (OSError, ValueError, json.JSONDecodeError) as error:
                findings.append(f"historical_replays[{index}]: {error}")

    if _HEX40_RE.fullmatch(revision) and repo_url:
        url_re = re.compile(rf"{re.escape(repo_url.rstrip('/'))}/(?:blob|tree)/([0-9a-f]{{40}})")
        for rel in cast(list[str], docs):
            path = root / rel
            if not path.is_file():
                findings.append(f"missing pinned document: {rel}")
                continue
            text = path.read_text(encoding="utf-8")
            drifted = sorted({rev for rev in url_re.findall(text) if rev != revision})
            if drifted:
                findings.append(
                    f"{rel}: contains stale HoldFast URL revision(s) {drifted}; expected {revision}"
                )
            if rel == "PLAN.md":
                expected_line = f"at revision `{revision}` as the first HoldFast consumer"
                if expected_line not in text:
                    findings.append(f"PLAN.md: missing current pin declaration {expected_line!r}")
                for kind in ("q25ba", "q25bb"):
                    entry = replays.get(kind)
                    if isinstance(entry, dict):
                        mpath = f"{EVIDENCE_REL}/{entry.get('path', '')}"
                        msha = str(entry.get("sha256", ""))
                        if mpath not in text or msha not in text:
                            findings.append(
                                f"PLAN.md: must cite active {kind} manifest {mpath} with SHA256 {msha}"
                            )
            elif rel == "docs/assurance/sail-memory-bindings.md":
                entry = replays.get("q35")
                if isinstance(entry, dict):
                    rel_path = f"../implementation/retained-evidence/{entry.get('path', '')}"
                    msha = str(entry.get("sha256", ""))
                    if rel_path not in text or msha not in text:
                        findings.append(
                            f"{rel}: must cite active q35 manifest {rel_path} with SHA256 {msha}"
                        )
            elif rel == "docs/implementation/comparisons/resident-backend-distribution.md":
                short = revision[:7]
                expected_ref = f"revision [`{short}`]({repo_url.rstrip('/')}/tree/{revision})"
                if expected_ref not in text:
                    findings.append(f"{rel}: missing current tree link {expected_ref!r}")
    return findings


def advance_pin_record(
    pin_doc: Mapping[str, Any],
    new_revision: str,
    new_replays: Mapping[str, dict[str, str]],
    *,
    reuse_toml_sha256: str | None = None,
    licenses_tree_oid: str | None = None,
    menhir_fork_revision: str | None = None,
) -> dict[str, Any]:
    """Return an updated `tools/holdfast-pin.json` payload preserving superseded manifests."""
    _require(_HEX40_RE.fullmatch(new_revision) is not None, f"invalid new revision: {new_revision!r}")
    current = str(pin_doc["revision"])
    updated: dict[str, Any] = json.loads(json.dumps(pin_doc))
    historical = list(cast(list[dict[str, Any]], updated.get("historical_replays", [])))
    seen_paths = {item["path"] for item in historical if "path" in item}

    replays = cast(dict[str, dict[str, str]], updated["replays"])
    for kind, replacement in new_replays.items():
        _require(kind in REPLAY_KINDS, f"unknown replay kind: {kind!r}")
        previous_entry = replays.get(kind)
        if previous_entry is not None and previous_entry.get("path") != replacement.get("path"):
            prev_path = previous_entry["path"]
            if prev_path not in seen_paths:
                historical.insert(
                    0,
                    {
                        "kind": kind,
                        "revision": current,
                        "path": prev_path,
                        "sha256": previous_entry["sha256"],
                    },
                )
                seen_paths.add(prev_path)
        replays[kind] = {
            "path": str(replacement["path"]),
            "sha256": str(replacement["sha256"]),
        }

    updated["previous_revision"] = current
    updated["revision"] = new_revision
    updated["historical_replays"] = historical
    if reuse_toml_sha256 is not None:
        _require(_HEX64_RE.fullmatch(reuse_toml_sha256) is not None, "invalid reuse_toml_sha256")
        updated["reuse_toml_sha256"] = reuse_toml_sha256
    if licenses_tree_oid is not None:
        _require(_HEX40_RE.fullmatch(licenses_tree_oid) is not None, "invalid licenses_tree_oid")
        updated["licenses_tree_oid"] = licenses_tree_oid
    if menhir_fork_revision is not None:
        _require(_HEX40_RE.fullmatch(menhir_fork_revision) is not None, "invalid menhir_fork_revision")
        updated["menhir_fork_revision"] = menhir_fork_revision
    return updated

# SPDX-License-Identifier: Apache-2.0
"""Behavioral tests and refusal controls for `vos.holdfast_pin` and `run.py holdfast-pin`."""

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tests.harness import TOOLS, Case, ensure
from vos import copy_q25bb_client, holdfast_pin
from vos.cli import holdfast_pin as holdfast_pin_cli

INDEPENDENT_CASES = True
_ROOT = TOOLS.parent
_URL = "https://github.com/symbiogenesis/VelaLang"
_MENHIR_REV = "3" * 40


def _write_bundle(ev_root: Path, directory: str, members: dict[str, object]) -> dict[str, str]:
    bundle_dir = ev_root / directory
    bundle_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, object] = {}
    for name, payload in members.items():
        raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
        (bundle_dir / name).write_bytes(raw)
        files[name] = {
            "path": name,
            "encoding": "identity",
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    manifest_raw = (json.dumps({"files": files}, indent=2, sort_keys=True) + "\n").encode("utf-8")
    manifest_path = bundle_dir / "manifest.json"
    manifest_path.write_bytes(manifest_raw)
    return {
        "path": f"{directory}/manifest.json",
        "sha256": hashlib.sha256(manifest_raw).hexdigest(),
    }


def _git_init_holdfast(repo: Path) -> str:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, timeout=30)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True, timeout=30)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, timeout=30)
    (repo / "REUSE.toml").write_text("version = 1\n", encoding="utf-8")
    (repo / "LICENSES").mkdir(exist_ok=True)
    (repo / "LICENSES/Apache-2.0.txt").write_text("Apache-2.0\n", encoding="utf-8")
    (repo / "tools/toolchain").mkdir(parents=True, exist_ok=True)
    (repo / "tools/toolchain/menhir_fork.py").write_text(
        f'SOURCE_REVISION = "{_MENHIR_REV}"\n', encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, timeout=30)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "initial"], check=True, timeout=30)
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True, timeout=30).strip()


def _make_fixture(base: Path) -> tuple[Path, Path, str]:
    hf_repo = base / "HoldFast"
    rev = _git_init_holdfast(hf_repo)
    reuse_sha = hashlib.sha256((hf_repo / "REUSE.toml").read_bytes()).hexdigest()
    lic_tree = subprocess.check_output(["git", "-C", str(hf_repo), "rev-parse", "HEAD:LICENSES"], text=True, timeout=30).strip()

    vos_root = base / "VerifiedOS"
    ev_root = vos_root / holdfast_pin.EVIDENCE_REL
    replays = {
        "q25ba": _write_bundle(ev_root, "holdfast-q25ba-test", {
            "comparison.json": {"producer_revision": rev},
            "handoff-verify.json": {
                "git_revision": rev,
                "artifact_accepted": False,
                "production_admission": False,
                "full_machine_refinement_closed": False,
            },
        }),
        "q25bb": _write_bundle(ev_root, "holdfast-q25bb-test", {
            "comparison.json": {"holdfast_revision": rev, **copy_q25bb_client.NON_ACCEPTANCE_FLAGS},
        }),
        "q35": _write_bundle(ev_root, "holdfast-q35-test", {
            "report.json": {"holdfast": {"revision": rev}},
        }),
    }
    docs = {
        "PLAN.md": (
            f"at revision `{rev}` as the first HoldFast consumer "
            f"[Q25ba]({holdfast_pin.EVIDENCE_REL}/{replays['q25ba']['path']}) "
            f"SHA256 `{replays['q25ba']['sha256']}` "
            f"[Q25bb]({holdfast_pin.EVIDENCE_REL}/{replays['q25bb']['path']}) "
            f"SHA256 `{replays['q25bb']['sha256']}` "
            f"[HoldFast]({_URL}/blob/{rev}/PLAN.md#q25ba)\n"
        ),
        "THIRD-PARTY.md": f"[REUSE]({_URL}/blob/{rev}/REUSE.toml)\n",
        "docs/assurance/sail-memory-bindings.md": (
            f"[Q35](../implementation/retained-evidence/{replays['q35']['path']}) "
            f"SHA256 `{replays['q35']['sha256']}` "
            f"[Entry]({_URL}/blob/{rev}/docs/language/first-release.md#foreign-entry)\n"
        ),
        "docs/implementation/comparisons/resident-backend-distribution.md": (
            f"uses HoldFast revision [`{rev[:7]}`]({_URL}/tree/{rev})\n"
        ),
    }
    for rel, text in docs.items():
        path = vos_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    (vos_root / "tools").mkdir(parents=True, exist_ok=True)
    pin_doc: dict[str, Any] = {
        "schema": holdfast_pin.SCHEMA,
        "repository_url": _URL,
        "revision": rev,
        "previous_revision": rev,
        "reuse_toml_sha256": reuse_sha,
        "licenses_tree_oid": lic_tree,
        "menhir_fork_revision": _MENHIR_REV,
        "pinned_documents": list(docs),
        "replays": replays,
        "historical_replays": [],
    }
    holdfast_pin.write_pin(vos_root, pin_doc)
    return vos_root, hf_repo, rev


def _live_pin_passes() -> None:
    findings = holdfast_pin.check_pin(_ROOT)
    ensure(not findings, "live HoldFast pin check failed:\n  " + "\n  ".join(findings))


def _stale_url_refused_and_repaired() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-hf-pin-") as td:
        vos_root, _, rev = _make_fixture(Path(td))
        ensure(holdfast_pin.check_pin(vos_root) == [], "clean fixture must pass")
        stale = "a" * 40
        tp = vos_root / "THIRD-PARTY.md"
        tp.write_text(tp.read_text(encoding="utf-8").replace(rev, stale), encoding="utf-8")
        findings = holdfast_pin.check_pin(vos_root)
        ensure(any("stale HoldFast URL" in f for f in findings), f"expected stale URL finding, got {findings}")
        synced = holdfast_pin.sync_documents(vos_root, holdfast_pin.load_pin(vos_root))
        ensure(synced["changed"] == ["THIRD-PARTY.md"], f"unexpected sync result: {synced}")
        ensure(holdfast_pin.check_pin(vos_root) == [], "repaired fixture must pass")


def _manifest_digest_mismatch_refused() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-hf-pin-") as td:
        vos_root, _, _ = _make_fixture(Path(td))
        pin_doc = holdfast_pin.load_pin(vos_root)
        pin_doc["replays"]["q25ba"]["sha256"] = "0" * 64
        holdfast_pin.write_pin(vos_root, pin_doc)
        findings = holdfast_pin.check_pin(vos_root)
        ensure(any("replays.q25ba manifest missing or SHA-256 mismatch" in f for f in findings), str(findings))


def _non_acceptance_flag_refused() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-hf-pin-") as td:
        vos_root, _, rev = _make_fixture(Path(td))
        pin_doc = holdfast_pin.load_pin(vos_root)
        ev_root = vos_root / holdfast_pin.EVIDENCE_REL
        pin_doc["replays"]["q25bb"] = _write_bundle(ev_root, "holdfast-q25bb-bad", {
            "comparison.json": {"holdfast_revision": rev, **copy_q25bb_client.NON_ACCEPTANCE_FLAGS, "production_admission": True},
        })
        holdfast_pin.write_pin(vos_root, pin_doc)
        findings = holdfast_pin.check_pin(vos_root)
        ensure(any("production_admission must be False" in f for f in findings), str(findings))


def _mismatched_report_revision_refused() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-hf-pin-") as td:
        vos_root, _, _ = _make_fixture(Path(td))
        pin_doc = holdfast_pin.load_pin(vos_root)
        ev_root = vos_root / holdfast_pin.EVIDENCE_REL
        pin_doc["replays"]["q35"] = _write_bundle(ev_root, "holdfast-q35-bad", {
            "report.json": {"holdfast": {"revision": "b" * 40}},
        })
        holdfast_pin.write_pin(vos_root, pin_doc)
        findings = holdfast_pin.check_pin(vos_root)
        ensure(any("report.json holdfast.revision !=" in f for f in findings), str(findings))


def _license_change_refused_unless_acknowledged() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-hf-pin-") as td:
        vos_root, hf_repo, _ = _make_fixture(Path(td))
        (hf_repo / "REUSE.toml").write_text("version = 2\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(hf_repo), "add", "REUSE.toml"], check=True, timeout=30)
        subprocess.run(["git", "-C", str(hf_repo), "commit", "-q", "-m", "license-change"], check=True, timeout=30)
        new_rev = subprocess.check_output(["git", "-C", str(hf_repo), "rev-parse", "HEAD"], text=True, timeout=30).strip()
        info = holdfast_pin.inspect_holdfast(hf_repo, holdfast_pin.load_pin(vos_root), new_rev)
        ensure(info["reuse_toml_changed"] is True, "expected reuse_toml_changed=True")
        with patch.object(holdfast_pin_cli, "find_root", lambda: vos_root):
            rc = holdfast_pin_cli.main(["sync", "--holdfast", str(hf_repo), "--revision", new_rev, "--dry-run"])
            ensure(rc == 1, f"sync without acknowledgement must refuse, got rc={rc}")
            rc_ack = holdfast_pin_cli.main([
                "sync", "--holdfast", str(hf_repo), "--revision", new_rev,
                "--acknowledge-license-change", "--dry-run",
            ])
            ensure(rc_ack == 0, f"sync with acknowledgement must succeed, got rc={rc_ack}")


def _advance_pin_record_preserves_history() -> None:
    with tempfile.TemporaryDirectory(prefix="vos-hf-pin-") as td:
        vos_root, _, rev = _make_fixture(Path(td))
        pin_doc = holdfast_pin.load_pin(vos_root)
        new_rev = "c" * 40
        updated = holdfast_pin.advance_pin_record(
            pin_doc,
            new_rev,
            {"q25ba": {"path": "holdfast-q25ba-new/manifest.json", "sha256": "1" * 64}},
        )
        ensure(updated["previous_revision"] == rev and updated["revision"] == new_rev, "revision advance mismatch")
        ensure(
            any(item["path"] == pin_doc["replays"]["q25ba"]["path"] for item in updated["historical_replays"]),
            "superseded q25ba manifest not preserved in historical_replays",
        )
        updated_again = holdfast_pin.advance_pin_record(updated, "d" * 40, {})
        paths = [item["path"] for item in updated_again["historical_replays"]]
        ensure(len(paths) == len(set(paths)), "historical_replays must not duplicate paths")


def cases() -> list[Case]:
    return [
        Case("holdfast-pin-live-check-passes", _live_pin_passes),
        Case("holdfast-pin-stale-url-refused-and-repaired", _stale_url_refused_and_repaired),
        Case("holdfast-pin-manifest-digest-mismatch-refused", _manifest_digest_mismatch_refused),
        Case("holdfast-pin-non-acceptance-flag-refused", _non_acceptance_flag_refused),
        Case("holdfast-pin-mismatched-report-revision-refused", _mismatched_report_revision_refused),
        Case("holdfast-pin-license-change-refused", _license_change_refused_unless_acknowledged),
        Case("holdfast-pin-advance-preserves-history", _advance_pin_record_preserves_history),
    ]

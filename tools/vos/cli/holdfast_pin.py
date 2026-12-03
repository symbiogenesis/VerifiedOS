# SPDX-License-Identifier: Apache-2.0
"""Inspect, check, sync, replay, and publish HoldFast pilot pin updates."""

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path, PureWindowsPath

from vos import holdfast_pin, holdfast_readiness
from vos.corpus import find_root


def _resolve_holdfast_path(root: Path, raw: str | None) -> Path:
    if raw is None:
        return holdfast_pin.default_holdfast_repo(root)
    if sys.platform == "linux":
        win = PureWindowsPath(raw)
        if win.drive and len(win.drive) == 2 and win.drive[1] == ":":
            tail = "/".join(win.parts[1:])
            return Path(f"/mnt/{win.drive[0].lower()}/{tail}")
    return Path(raw)


def _cmd_status(root: Path, args: argparse.Namespace) -> int:
    pin_doc = holdfast_pin.load_pin(root)
    repo = _resolve_holdfast_path(root, args.holdfast)
    info = holdfast_pin.inspect_holdfast(repo, pin_doc, args.revision)
    if args.json:
        print(json.dumps(info, indent=2, sort_keys=True))
    else:
        print(f"current pin:  {info['current_revision']}")
        print(f"target head:  {info['target_revision']} ({info['commits_ahead']} commit(s) ahead)")
        print(f"changed files: {len(info['changed_files'])}")
        print(
            "licenses:     "
            f"REUSE.toml changed={info['reuse_toml_changed']}, "
            f"LICENSES changed={info['licenses_tree_changed']}, "
            f"Menhir changed={info['menhir_fork_changed']}"
        )
        impact = info["impact"]
        print(
            "impact:       "
            f"q35_producers={len(impact['q35_source_producers_changed'])}, "
            f"q25ba={len(impact['q25ba_inputs_changed'])}, "
            f"q25bb={len(impact['q25bb_inputs_changed'])}"
        )
    return 0


def _cmd_check(root: Path) -> int:
    findings = holdfast_pin.check_pin(root)
    if findings:
        for line in findings:
            print(f"FAIL {line}", file=sys.stderr)
        return 1
    pin_doc = holdfast_pin.load_pin(root)
    print(
        f"ok holdfast-pin: {pin_doc['revision'][:7]} across "
        f"{len(pin_doc['pinned_documents'])} document(s) and "
        f"{len(pin_doc['replays'])} active replay bundle(s)"
    )
    return 0


def _cmd_readiness(root: Path, args: argparse.Namespace) -> int:
    scorecard = holdfast_readiness.verify_active_pin(root)
    if args.portable_bundle:
        scorecard["portable_bundle"] = holdfast_readiness.verify_portable_bundle(
            Path(args.portable_bundle),
            expected_revision=scorecard["revision"],
        )
    if args.json:
        print(json.dumps(scorecard, indent=2, sort_keys=True))
    else:
        print(
            f"ok holdfast readiness: {scorecard['revision'][:7]} "
            f"(toolchain consistent={scorecard['cross_bundle_toolchain_consistent']}, "
            f"primetime_ready={scorecard['primetime_ready']})"
        )
        print(f"  ready locally: {', '.join(scorecard['ready_locally'])}")
        print(f"  pending hosted CI: {', '.join(scorecard['pending_verifiedos_hosted_ci'])}")
        print(f"  pending VerifiedOS: {', '.join(scorecard['pending_verifiedos_producers'])}")
        print(f"  pending HoldFast: {', '.join(scorecard['pending_holdfast_producers'])}")
    return 0


def _cmd_sync(root: Path, args: argparse.Namespace) -> int:
    pin_doc = holdfast_pin.load_pin(root)
    target_rev = args.revision
    if target_rev is not None:
        repo = _resolve_holdfast_path(root, args.holdfast)
        info = holdfast_pin.inspect_holdfast(repo, pin_doc, target_rev)
        target_rev = str(info["target_revision"])
        if (
            info["reuse_toml_changed"] or info["licenses_tree_changed"] or info["menhir_fork_changed"]
        ) and not args.acknowledge_license_change:
            raise ValueError(
                "HoldFast license or Menhir fork inputs changed; pass --acknowledge-license-change"
            )
    result = holdfast_pin.sync_documents(
        root, pin_doc, revision=target_rev, dry_run=bool(args.dry_run or args.check),
    )
    if args.check and result["changed"]:
        print("FAIL pinned documents out of sync: " + ", ".join(result["changed"]), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def _cmd_replay(root: Path, args: argparse.Namespace) -> int:
    from vos import holdfast_pin_replay

    repo = _resolve_holdfast_path(root, args.holdfast)
    date_stamp = args.date or datetime.now().astimezone().strftime("%Y%m%d")
    only = tuple(args.only) if args.only else None
    staging_path = Path(args.staging_dir)
    if not staging_path.is_absolute():
        staging_path = root / staging_path
    staged = holdfast_pin_replay.stage_replay(
        root,
        repo,
        target_revision=args.revision,
        only=only,
        date_stamp=date_stamp,
        staging_dir=staging_path,
        lane=Path(args.lane),
        compiler=Path(args.compiler),
        simulator_build_dir=Path(args.simulator_build),
        menhir_cache=Path(args.menhir_cache),
        cc=args.cc,
        acknowledge_license_change=args.acknowledge_license_change,
        allow_gallina_change=args.allow_gallina_change,
        fresh=args.fresh,
    )
    print(json.dumps({
        "previous_revision": staged["previous_revision"],
        "target_revision": staged["target_revision"],
        "staging_manifest": str(staging_path / "staging.json"),
        "replays": staged["results"],
    }, indent=2, sort_keys=True))
    return 0


def _cmd_publish(root: Path, args: argparse.Namespace) -> int:
    from vos import holdfast_pin_replay

    staging = Path(args.staging)
    if not staging.is_absolute():
        staging = root / staging
    summary = holdfast_pin_replay.publish_staged(root, staging, keep_staging=args.keep_staging)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def _cmd_update(root: Path, args: argparse.Namespace) -> int:
    from vos import holdfast_pin_replay

    if args.from_staging is not None:
        staging = Path(args.from_staging)
        if not staging.is_absolute():
            staging = root / staging
        summary = holdfast_pin_replay.publish_staged(root, staging, keep_staging=args.keep_staging)
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0

    date_stamp = args.date or datetime.now().astimezone().strftime("%Y%m%d")
    staging_dir = Path(args.staging_dir)
    if not staging_dir.is_absolute():
        staging_dir = root / staging_dir

    if sys.platform == "win32":
        guest_args = [
            "wsl", "-u", "root", "-e", "python3", "-B", "tools/run.py", "holdfast-pin", "replay",
            "--date", date_stamp,
            "--staging-dir", args.staging_dir,
            "--lane", args.lane,
            "--compiler", args.compiler,
            "--simulator-build", args.simulator_build,
            "--menhir-cache", args.menhir_cache,
            "--cc", args.cc,
        ]
        if args.holdfast is not None:
            guest_args.extend(["--holdfast", args.holdfast])
        if args.revision is not None:
            guest_args.extend(["--revision", args.revision])
        for scope in args.only or ():
            guest_args.extend(["--only", scope])
        if args.acknowledge_license_change:
            guest_args.append("--acknowledge-license-change")
        if args.allow_gallina_change:
            guest_args.append("--allow-gallina-change")
        if args.fresh:
            guest_args.append("--fresh")
        print("== running HoldFast replays in WSL; host will publish retained bundles", file=sys.stderr, flush=True)
        subprocess.run(guest_args, cwd=root, check=True)
        staging_manifest = staging_dir / "staging.json"
        if args.no_retain:
            staged = json.loads(staging_manifest.read_text(encoding="utf-8"))
            print(json.dumps({
                "previous_revision": staged["previous_revision"],
                "target_revision": staged["target_revision"],
                "retained": False,
                "staging_manifest": str(staging_manifest),
                "replays": staged["results"],
                "synced_documents": None,
            }, indent=2, sort_keys=True))
            return 0
        summary = holdfast_pin_replay.publish_staged(root, staging_manifest, keep_staging=args.keep_staging)
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0

    repo = _resolve_holdfast_path(root, args.holdfast)
    only = tuple(args.only) if args.only else None
    summary = holdfast_pin_replay.run_update(
        root,
        repo,
        target_revision=args.revision,
        only=only,
        date_stamp=date_stamp,
        staging_dir=staging_dir,
        lane=Path(args.lane),
        compiler=Path(args.compiler),
        simulator_build_dir=Path(args.simulator_build),
        menhir_cache=Path(args.menhir_cache),
        cc=args.cc,
        retain=not args.no_retain,
        keep_staging=args.keep_staging,
        acknowledge_license_change=args.acknowledge_license_change,
        allow_gallina_change=args.allow_gallina_change,
        fresh=args.fresh,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def _add_replay_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--holdfast", help="path to HoldFast repository (defaults to sibling HoldFast)")
    parser.add_argument("--revision", help="target HoldFast commit/ref (defaults to HEAD)")
    parser.add_argument("--date", help="YYYYMMDD bundle date suffix (defaults to today)")
    parser.add_argument("--only", action="append", choices=holdfast_pin.REPLAY_KINDS)
    parser.add_argument("--staging-dir", default="out/holdfast-pin-staging")
    parser.add_argument("--lane", default="/root/build/holdfast-pin-update")
    parser.add_argument(
        "--compiler",
        default="/root/build/lane-hf-q25ba-85b9462-20261127/ccomp-readonly/compiler/ccomp",
    )
    parser.add_argument("--simulator-build", default="/root/build/q25b-simulator-1125/build")
    parser.add_argument("--menhir-cache", default="/root/build/holdfast-menhir-fork")
    parser.add_argument("--cc", default="/usr/bin/aarch64-linux-gnu-gcc-15")
    parser.add_argument("--acknowledge-license-change", action="store_true")
    parser.add_argument("--allow-gallina-change", action="store_true")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="force full HoldFast replays even when scope inputs are unchanged",
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for `run.py holdfast-pin`."""
    parser = argparse.ArgumentParser(
        prog="run.py holdfast-pin",
        suggest_on_error=True,
        description=__doc__,
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_status = sub.add_parser("status", help="compare current pin against a local HoldFast checkout")
    p_status.add_argument("--holdfast", help="path to HoldFast repository (defaults to sibling HoldFast)")
    p_status.add_argument("--revision", help="target HoldFast commit/ref (defaults to HEAD)")
    p_status.add_argument("--json", action="store_true", help="emit JSON status report")

    sub.add_parser("check", help="validate tools/holdfast-pin.json, retained bundles, and pinned docs")

    p_readiness = sub.add_parser(
        "readiness",
        help="independently verify cross-bundle toolchain consistency and open primetime gates",
    )
    p_readiness.add_argument("--json", action="store_true", help="emit JSON readiness scorecard")
    p_readiness.add_argument(
        "--portable-bundle",
        help="also verify an exported HoldFast portable handoff bundle directory offline",
    )

    p_sync = sub.add_parser("sync", help="rewrite pinned HoldFast URLs and pin lines in pinned docs")
    p_sync.add_argument("--revision", help="override target HoldFast commit/ref")
    p_sync.add_argument("--holdfast", help="path to HoldFast repository when checking --revision")
    p_sync.add_argument("--acknowledge-license-change", action="store_true")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--check", action="store_true", help="exit nonzero if any document would change")

    p_replay = sub.add_parser("replay", help="run Q35, Q25ba, and Q25bb replays in WSL and stage bundles")
    _add_replay_flags(p_replay)

    p_publish = sub.add_parser("publish", help="publish staged replay bundles on the host and sync pin/docs")
    p_publish.add_argument("--staging", required=True, help="path to staging.json from `holdfast-pin replay`")
    p_publish.add_argument("--keep-staging", action="store_true", help="keep staging directory under out/")

    p_update = sub.add_parser(
        "update",
        help="run Q35, Q25ba, and Q25bb replays in WSL, publish bundles on host, and sync pin metadata/docs",
    )
    _add_replay_flags(p_update)
    p_update.add_argument("--no-retain", action="store_true", help="run replays without publishing bundles")
    p_update.add_argument("--keep-staging", action="store_true", help="keep staging directory under out/")
    p_update.add_argument("--from-staging", help="publish an existing staging.json without rerunning WSL")

    args = parser.parse_args(argv)
    root = find_root()
    try:
        if args.subcommand == "status":
            return _cmd_status(root, args)
        if args.subcommand == "check":
            return _cmd_check(root)
        if args.subcommand == "readiness":
            return _cmd_readiness(root, args)
        if args.subcommand == "sync":
            return _cmd_sync(root, args)
        if args.subcommand == "replay":
            return _cmd_replay(root, args)
        if args.subcommand == "publish":
            return _cmd_publish(root, args)
        return _cmd_update(root, args)
    except (OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1

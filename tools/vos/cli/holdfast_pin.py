# SPDX-License-Identifier: Apache-2.0
"""Inspect, check, sync, and replay HoldFast pilot pin updates."""

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path, PureWindowsPath

from vos import holdfast_pin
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


def _cmd_update(root: Path, args: argparse.Namespace) -> int:
    from vos import holdfast_pin_replay

    repo = _resolve_holdfast_path(root, args.holdfast)
    date_stamp = args.date or datetime.now().astimezone().strftime("%Y%m%d")
    only = tuple(args.only) if args.only else None
    summary = holdfast_pin_replay.run_update(
        root,
        repo,
        target_revision=args.revision,
        only=only,
        date_stamp=date_stamp,
        lane=Path(args.lane),
        compiler=Path(args.compiler),
        simulator_build_dir=Path(args.simulator_build),
        menhir_cache=Path(args.menhir_cache),
        cc=args.cc,
        retain=not args.no_retain,
        acknowledge_license_change=args.acknowledge_license_change,
        allow_gallina_change=args.allow_gallina_change,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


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

    p_sync = sub.add_parser("sync", help="rewrite pinned HoldFast URLs and pin lines in pinned docs")
    p_sync.add_argument("--revision", help="override target HoldFast commit/ref")
    p_sync.add_argument("--holdfast", help="path to HoldFast repository when checking --revision")
    p_sync.add_argument("--acknowledge-license-change", action="store_true")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--check", action="store_true", help="exit nonzero if any document would change")

    p_update = sub.add_parser(
        "update",
        help="run Q35, Q25ba, and Q25bb replays in WSL, retain bundles, and sync pin metadata/docs",
    )
    p_update.add_argument("--holdfast", help="path to HoldFast repository (defaults to sibling HoldFast)")
    p_update.add_argument("--revision", help="target HoldFast commit/ref (defaults to HEAD)")
    p_update.add_argument("--date", help="YYYYMMDD bundle date suffix (defaults to today)")
    p_update.add_argument("--only", action="append", choices=holdfast_pin.REPLAY_KINDS)
    p_update.add_argument("--lane", default="/root/build/holdfast-pin-update")
    p_update.add_argument(
        "--compiler",
        default="/root/build/lane-hf-q25ba-85b9462-20261127/ccomp-readonly/compiler/ccomp",
    )
    p_update.add_argument("--simulator-build", default="/root/build/q25b-simulator-1125/build")
    p_update.add_argument("--menhir-cache", default="/root/build/holdfast-menhir-fork")
    p_update.add_argument("--cc", default="/usr/bin/aarch64-linux-gnu-gcc-15")
    p_update.add_argument("--no-retain", action="store_true", help="run replays without publishing bundles")
    p_update.add_argument("--acknowledge-license-change", action="store_true")
    p_update.add_argument("--allow-gallina-change", action="store_true")

    args = parser.parse_args(argv)
    root = find_root()
    try:
        if args.subcommand == "status":
            return _cmd_status(root, args)
        if args.subcommand == "check":
            return _cmd_check(root)
        if args.subcommand == "sync":
            return _cmd_sync(root, args)
        return _cmd_update(root, args)
    except (OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1

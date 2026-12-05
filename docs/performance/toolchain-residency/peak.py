#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Emit one JSON record of peak resident bytes and wall clock for one child process.

Usage: peak.py <label> [--cwd DIR] [--stdin FILE] -- <argv...>

On Linux, os.wait4 reports ru_maxrss in KiB for the child, including peak
usage inherited from descendants it reaped. Convert it to bytes for the record.
To measure the compiler alone, run preprocessing separately and pass the
compiler a preprocessed unit with -S so it stops before invoking the assembler.

wall_s measures elapsed time from fork through wait. user_s and sys_s are
CPU times from the same wait. The JSON exit field records the child's result,
including a negative signal number. A successful wrapper exit means it emitted
the record.
"""
import json
import os
import shlex
import sys
import time


def main(argv: list[str]) -> int:
    if "--" not in argv:
        print(__doc__, file=sys.stderr)
        return 2
    split = argv.index("--")
    head, child = argv[:split], argv[split + 1:]
    if not head or not child:
        print(__doc__, file=sys.stderr)
        return 2
    label, options = head[0], head[1:]
    cwd, stdin_path = None, None
    while options:
        flag = options.pop(0)
        if flag not in {"--cwd", "--stdin"}:
            print(f"unknown option: {flag}", file=sys.stderr)
            return 2
        if not options:
            print(f"{flag} requires a path", file=sys.stderr)
            return 2
        path = options.pop(0)
        if flag == "--cwd":
            cwd = path
        else:
            stdin_path = path

    started = time.monotonic()
    pid = os.fork()
    if pid == 0:
        try:
            if cwd:
                os.chdir(cwd)
            if stdin_path:
                fd = os.open(stdin_path, os.O_RDONLY)
                os.dup2(fd, 0)
            os.execvp(child[0], child)
        except OSError as exc:  # the exec failed; the parent still gets a record
            print(str(exc), file=sys.stderr)
        os._exit(127)
    _, status, usage = os.wait4(pid, 0)
    wall = time.monotonic() - started

    json.dump({
        "label": label,
        "argv": child,
        "command": shlex.join(child),
        "cwd": cwd or os.getcwd(),
        "exit": os.waitstatus_to_exitcode(status),
        "peak_rss_bytes": usage.ru_maxrss * 1024,
        "wall_s": round(wall, 3),
        "user_s": round(usage.ru_utime, 3),
        "sys_s": round(usage.ru_stime, 3),
        "minor_faults": usage.ru_minflt,
        "major_faults": usage.ru_majflt,
        "predicate": "os.wait4 ru_maxrss of the child this process forked, KiB times 1024",
    }, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

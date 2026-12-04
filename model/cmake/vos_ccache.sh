#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Normalize lane-specific source root arguments onto a sibling symlink so
# ccache achieves direct-mode hits across isolated Git worktrees without
# altering CMake's configured paths or Ninja dependency tracking.
depfile=""
expect_mf=0
if [ -n "${VOS_CCACHE_SRC_ROOT:-}" ] && [ -n "${VOS_CCACHE_SRC_LINK:-}" ]; then
    i=1
    n=$#
    while [ "$i" -le "$n" ]; do
        arg=$1
        shift
        if [ "$expect_mf" -eq 1 ]; then
            depfile=$arg
            expect_mf=0
        else
            case "$arg" in
                -MF)
                    expect_mf=1
                    ;;
                -MF*)
                    depfile=${arg#-MF}
                    ;;
            esac
        fi
        case "$arg" in
            *"$VOS_CCACHE_SRC_ROOT"*)
                prefix=${arg%%"$VOS_CCACHE_SRC_ROOT"*}
                suffix=${arg#*"$VOS_CCACHE_SRC_ROOT"}
                arg="${prefix}${VOS_CCACHE_SRC_LINK}${suffix}"
                ;;
        esac
        set -- "$@" "$arg"
        i=$((i + 1))
    done
    ccache "$@"
    rc=$?
    if [ "$rc" -eq 0 ] && [ -n "$depfile" ] && [ -f "$depfile" ]; then
        tmp="${depfile}.vos.$$"
        if VOS_DEP_OLD="$VOS_CCACHE_SRC_LINK" VOS_DEP_REL="../.vos_src" VOS_DEP_NEW="$VOS_CCACHE_SRC_ROOT" awk '
            function repl(s, o, n,    idx, out) {
                if (o == "") return s
                out = ""
                while ((idx = index(s, o)) > 0) {
                    out = out substr(s, 1, idx - 1) n
                    s = substr(s, idx + length(o))
                }
                return out s
            }
            {
                line = repl($0, ENVIRON["VOS_DEP_OLD"], ENVIRON["VOS_DEP_NEW"])
                line = repl(line, ENVIRON["VOS_DEP_REL"], ENVIRON["VOS_DEP_NEW"])
                print line
            }
        ' "$depfile" > "$tmp"; then
            mv -f "$tmp" "$depfile"
        else
            rm -f "$tmp"
            exit 1
        fi
    fi
    exit "$rc"
fi
exec ccache "$@"

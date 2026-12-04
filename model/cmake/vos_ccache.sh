#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Normalize lane-specific source root arguments onto a sibling symlink so
# ccache achieves direct-mode hits across isolated Git worktrees without
# altering CMake's configured paths or Ninja dependency tracking.
if [ -n "${VOS_CCACHE_SRC_ROOT:-}" ] && [ -n "${VOS_CCACHE_SRC_LINK:-}" ]; then
    i=1
    n=$#
    while [ "$i" -le "$n" ]; do
        arg=$1
        shift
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
fi
exec ccache "$@"

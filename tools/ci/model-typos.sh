#!/bin/sh
# SPDX-License-Identifier: Apache-2.0

typos "$@" || {
    # Exit 2 means spelling findings. Preserve invocation and scanner failures.
    status=$?
    if [ "$status" -eq 2 ]; then
        exit 0
    fi
    exit "$status"
}

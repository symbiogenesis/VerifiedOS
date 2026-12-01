#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# This command is sourced by the workflow's independently bounded build step.
/usr/bin/time -f "$GUEST_TIME" python3 tools/run.py model build \
    2>&1 | tee "$VOS_LOG_DIR/model-build-console.log"

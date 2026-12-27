#!/usr/bin/env bash
# Compatibility entry point, including network setup and Scenario 1 handover.
set -Eeuo pipefail
exec bash "$(dirname -- "${BASH_SOURCE[0]}")/../up.sh" secure "$@"

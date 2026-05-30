#!/usr/bin/env bash
# Explicit runner selector. Same as run-all.sh but takes runner as 1st arg.
#
# Usage: ./scripts/run-with-runner.sh <runner> <task-id> <solution-dir> [args...]
#  where <runner> is one of: python | go | java | cpp | rust

set -euo pipefail

RUNNER="${1:?usage: run-with-runner.sh <runner> <task-id> <solution-dir> [args...]}"
shift
export RUNNER
exec "$(dirname "$0")/run-all.sh" "$@"

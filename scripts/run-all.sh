#!/usr/bin/env bash
# Dispatch by $RUNNER (default: python) to the appropriate language runner.
#
# Usage: ./scripts/run-all.sh <task-id> <solution-dir> [extra runner args...]
# Env:   RUNNER=python|go|java|cpp|rust  (default: python)

set -euo pipefail

TASK="${1:?usage: run-all.sh <task-id> <solution-dir> [runner-args...]}"
SOLUTION="${2:?usage: run-all.sh <task-id> <solution-dir> [runner-args...]}"
shift 2 || true

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUNNER="${RUNNER:-python}"

cd "$REPO_ROOT"

case "$RUNNER" in
  python|python3)
    exec python3 runners/python/runner.py \
        --solution "$SOLUTION" --task "$TASK" "$@"
    ;;
  go)
    if [[ ! -x runners/go/runner ]]; then
      echo "[run-all] building Go runner..." >&2
      (cd runners/go && go build -o runner ./...)
    fi
    exec runners/go/runner \
        --solution "$SOLUTION" --task "$TASK" "$@"
    ;;
  java)
    if [[ ! -f runners/java/runner.jar ]]; then
      echo "[run-all] building Java runner..." >&2
      runners/java/build.sh
    fi
    exec java -jar runners/java/runner.jar \
        --solution "$SOLUTION" --task "$TASK" "$@"
    ;;
  cpp)
    if [[ ! -x runners/cpp/runner ]]; then
      echo "[run-all] building C++ runner..." >&2
      make -C runners/cpp
    fi
    exec runners/cpp/runner \
        --solution "$SOLUTION" --task "$TASK" "$@"
    ;;
  rust)
    if [[ ! -x runners/rust/target/release/runner ]]; then
      echo "[run-all] building Rust runner..." >&2
      (cd runners/rust && cargo build --release)
    fi
    exec runners/rust/target/release/runner \
        --solution "$SOLUTION" --task "$TASK" "$@"
    ;;
  *)
    echo "error: unknown RUNNER=$RUNNER (expected python|go|java|cpp|rust)" >&2
    exit 2
    ;;
esac

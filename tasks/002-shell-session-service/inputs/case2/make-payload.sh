#!/usr/bin/env bash
# Generate a ~32 MB digit-free payload.txt for case2 (deterministic, not committed).
set -eu

OUT="$(cd "$(dirname "$0")" && pwd)/payload.txt"
LINE="the quick brown fox jumps over the lazy dog while packing my box with five dozen liquor jugs"

block="$(mktemp)"
trap 'rm -f "$block"' EXIT

# ~11000 lines * ~93 bytes ≈ 1 MB block, appended 32x ≈ 32 MB. awk avoids any pipe/SIGPIPE issues.
awk -v n=11000 -v line="$LINE" 'BEGIN { for (i = 0; i < n; i++) print line }' > "$block"
: > "$OUT"
for _ in $(seq 1 32); do
  cat "$block" >> "$OUT"
done

echo "wrote $OUT ($(wc -c < "$OUT") bytes, digit-free)"

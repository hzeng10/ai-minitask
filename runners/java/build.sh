#!/usr/bin/env bash
# Build the Java runner. Requires JDK 21.
set -euo pipefail
cd "$(dirname "$0")"

# Self-check JDK version
JAVA_FEATURE=$(javac -version 2>&1 | awk '{print $2}' | cut -d'.' -f1)
if [[ "$JAVA_FEATURE" != "21" ]]; then
  echo "warning: this runner is tested against JDK 21, found $JAVA_FEATURE" >&2
fi

rm -rf build
mkdir -p build

# Compile all sources
find src -name '*.java' -print0 | xargs -0 javac --release 21 -d build

# Package as jar
cat > build/manifest.mf <<EOF
Main-Class: com.aiminitask.runner.Main

EOF
jar cfm runner.jar build/manifest.mf -C build com

echo "built: $(pwd)/runner.jar"

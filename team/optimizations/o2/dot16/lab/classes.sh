#!/usr/bin/env bash
# Run on a fresh checkout, under exclusive.py. Exit the Scala compiler before
# elaborating hardware so that the compiler and generator do not share a peak.
set -euo pipefail
cd "$1"
test "$(nproc)" -le 4
test ! -e build
test -f "$RUN/exclusive"
test -z "$(git status --porcelain)"
source team/scripts/activate.sh
export _JAVA_OPTIONS='-XX:ActiveProcessorCount=3 -Xmx2304m -XX:MaxHeapFreeRatio=20 -XX:MinHeapFreeRatio=10'
mill -i xiangshan.test.compile
mill -i xiangshan.test.runClasspath
test -s out/xiangshan/test/compile.dest/classes/top/SimTop.class
test -s out/xiangshan/test/runClasspath.json

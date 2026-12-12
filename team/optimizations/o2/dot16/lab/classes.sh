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
if (( LAB_BUILD_MIB < 2432 )); then
    # For a completed compilation, ask Mill to recheck inputs and emit
    # runClasspath under a smaller lease. Never start a clean tree this way.
    test "$LAB_BUILD_MIB" -ge 1536
    test -s out/xiangshan/test/compile.json
    test -s out/xiangshan/test/compile.dest/classes/top/SimTop.class
    export _JAVA_OPTIONS='-XX:ActiveProcessorCount=2 -Xmx1024m -XX:+UseSerialGC -XX:MaxNewSize=160m'
elif (( LAB_BUILD_MIB < 3072 )); then
    # Leave room for native classes, JIT, a launcher VM and file cache.
    export _JAVA_OPTIONS='-XX:ActiveProcessorCount=2 -Xmx1664m -XX:+UseSerialGC -XX:MaxNewSize=192m -XX:MaxHeapFreeRatio=20 -XX:MinHeapFreeRatio=10'
else
    export _JAVA_OPTIONS='-XX:ActiveProcessorCount=3 -Xmx2304m -XX:MaxHeapFreeRatio=20 -XX:MinHeapFreeRatio=10'
fi
mill -i xiangshan.test.compile
mill -i xiangshan.test.runClasspath
test -s out/xiangshan/test/compile.dest/classes/top/SimTop.class
test -s out/xiangshan/test/runClasspath.json

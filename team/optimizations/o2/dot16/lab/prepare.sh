#!/usr/bin/env bash
# Inside a new WSL (ext4) directory, with the project toolchain activated.
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
src=$lab/../research-20261202
root=$PWD
test "$(nproc)" -le 4 || { echo "Select at most 4 logical CPUs with taskset first" >&2; exit 2; }
test -n "${LAB_ISOLATED:-}" && test "$LAB_ISOLATED" = "$(cat "$root/exclusive")" || {
    echo "Prepare inside the exclusive resource guard" >&2; exit 2;
}
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
release=c0d0a892a8315d34812810445b8d17e32d6050bf
base=102402089ca063fd2e4b59d374505236e78dca08
obj() { git --git-dir="$GITDB" "$@"; }

case "$1" in
    checkout)
        mkdir dot8
        git -C dot8 init -q
        # A detached snapshot of just this release. No additional linked worktree.
        { echo "$release"; obj rev-parse "$release^{tree}"; obj ls-tree -rt "$release" | awk '$2!="commit"{print $3}'; } |
          LC_ALL=C sort -u | obj pack-objects --threads=2 --stdout | git -C dot8 index-pack --stdin
        printf '%s\n' "$release" > dot8/.git/shallow
        git -C dot8 checkout --detach "$release"
        git -C dot8 submodule update --init --recursive --depth 1 --jobs 2
        git -C dot8 submodule status --recursive > dot8-pins.txt
        test "$(wc -l < dot8-pins.txt)" = 126
        if grep -q '^[+U-]' dot8-pins.txt; then exit 1; fi
        ;;
    guests)
        test "$(git -C dot8 rev-parse HEAD)" = "$release"
        (cd dot8; bash submission/reproduce.sh perf build --am "$AM_HOME" --mode full --output "$root/micro"
         bash submission/reproduce.sh c8 "$root/c8")
        export TEAM_NEMU_VDOT_ROOT=$root/ref8 TEAM_EVIDENCE_DIR=$root/ref8-log
        (cd dot8; bash team/scripts/prepare-nemu-vdot.sh reference)
        ;;
    model)
        echo "cd590644d963867a2b6e5a1107f51fad663c41d79c149fbecbbb1f95fa81f49a  $CK" | sha256sum -c -
        mkdir seed reference-tools
        obj show "$base:team/optimizations/o2/dot16/first-forward/w2-np/raw.tar.zst" |
          zstd -dc --long=29 | tar -x --no-same-owner -C seed build-01
        obj show "$base:team/optimizations/o2/dot16/rtl-integration/cost/signed8/prefix/core/build-02/raw.zip" > prefix-raw.zip
        obj show "$base:team/optimizations/o2/r2-config-reuse/caller/runq-q288/forward-host/stages/target/reference_runner.c" > reference-tools/reference_runner.c
        gcc -O2 -DMODE_SYSTEM -D__ISA_riscv64__ -I"$NEMU_SRC/include" -I"$NEMU_SRC/src/isa/riscv64/include" \
          "$root/reference-tools/reference_runner.c" -ldl -o "$root/reference-tools/reference-runner"
        python3 -B "$src/restore_nq.py" "$GITDB" "$root/inputs"
        python3 -B "$src/small_embedding/compact_model.py" "$root/seed/build-01/fixture" "$root/seed-compact"
        python3 -B "$src/build_forward.py" "$root/seed/build-01" "$AM_HOME" "$root/base" --study \
          --compact-model "$root/seed-compact/model.bin" --prompt-prefill --prompt-kv-only --fast-attention --ordered-softmax
        python3 -B "$src/small_layout/final_build.py" "$root/base" "$CK" "$GITDB" "$root/delivery"
        python3 -B "$src/greedy_bound/anchor_forward.py" "$GITDB" "$root" "$CK" "$root/base" "$root/screen" --final
        ;;
    *) echo "Usage: bash prepare.sh {checkout|guests|model}" >&2; exit 2 ;;
esac

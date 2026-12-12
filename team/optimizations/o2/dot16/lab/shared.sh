#!/usr/bin/env bash
# Use a standalone WSL copy (including detached submodule pins). No hard
# links to the source tree: installing the overlay cannot affect the release.
set -euo pipefail
cd "$RUN"
case "${3:-shared}" in
  shared) tree=sharedtree; receipt=shared-src; options=() ;;
  carry) tree=carrytree; receipt=carry-src; options=(--carry) ;;
  *) echo "Expected shared or carry" >&2; exit 1 ;;
esac
test ! -e "$tree"
test ! -e "$receipt"
test -n "$(git -C dot8 rev-parse HEAD)"
test -z "$(git -C dot8 status --porcelain)"
test -f "$RUN/exclusive"
test "$(nproc)" -le 4
mkdir "$tree"
rsync -a --bwlimit=32768 --exclude='/build/' --exclude='/out/' --exclude='/team/out/' dot8/ "$tree/"
python3 -B "$LAB/rtl/overlay.py" "$tree" "$receipt" "${options[@]}"
git -C "$tree" -c user.name="$1" -c user.email="$2" commit -m "Experiment: fold VDOT products at VIMAC writeback ($tree)"
test "$(git -C "$tree" rev-parse HEAD^)" = "$(git -C dot8 rev-parse HEAD)"
test -z "$(git -C dot8 status --porcelain)"
cp -- "$LAB/classes.sh" "$RUN/$receipt/classes.sh"
exec bash "$RUN/$receipt/classes.sh" "$RUN/$tree"

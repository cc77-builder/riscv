#!/usr/bin/env bash
# Isolated XS-specific reference. Exactly the archived patches and one
# platform switch. No DUT values, address lists or compare masks.
set -euo pipefail
cd "$RUN"
test -f exclusive
test "$(nproc)" -le 4
root=$RUN/refxs16
mkdir "$root"
base=$RUN/ref8/base
ver=a48a11f208ff81ad765591d83271d1b339fb3861
test "$(git -C "$base" rev-parse HEAD)" = "$ver"
git clone --quiet --no-hardlinks --no-checkout "$base" "$root/source"
git -C "$root/source" checkout --quiet --detach "$ver"
cd "$root"
cp "$RUN/dot8/team/patches/nemu/vdot-s8x8-r32-v0.1.patch" dot8.patch
git --git-dir="$GITDB" show 102402089ca063fd2e4b59d374505236e78dca08:team/optimizations/o2/dot16/nemu/dot16-s8x16-r32-v0.1.patch > dot16.patch
echo "6c165bf5f94ef0bfb4f894a5f06eb6d620d4a7e0e12f3b1400fa72811f5d24db  dot8.patch" | sha256sum -c -
echo "d803d7bd6c6c89ae759e76477b63e50e680dc6ce56e9e3898259f4e428b91966  dot16.patch" | sha256sum -c -
echo "2b364b1e17defb5809ba64afb24d3b1bdf0ccbd9e69cc41fc65ddcd26ab772c2  $RUN/ref8/reference/.config" | sha256sum -c -
for rel in nanopb LibCheckpoint gcpt_restore softfloat/repo; do
  mkdir -p "source/resource/$rel"
  cp -a "$base/resource/$rel/." "source/resource/$rel/"
done
export NEMU_HOME=$root/source
bash "$RUN/dot8/team/scripts/lock-nemu-extra-deps.sh" "$NEMU_HOME" > deps.txt
cd source
git apply "$root/dot8.patch"
git apply "$root/dot16.patch"
make -j2 __NOT_DEFINED= CPT_CROSS_COMPILE=riscv64-linux-gnu- riscv64-xs-ref_defconfig > ../configure.log 2>&1
cp "$RUN/ref8/reference/.config" .config
printf '\nCONFIG_CUSTOM_VDOT16=y\nCONFIG_CUSTOM_VDOT16_XS_TVAL=y\n' >> .config
tools/kconfig/build/conf --syncconfig Kconfig >> ../configure.log 2>&1
for key in CUSTOM_VDOT CUSTOM_VDOT16 CUSTOM_VDOT_XS_TVAL CUSTOM_VDOT16_XS_TVAL TVAL_EX_II NMIE_INIT; do
  grep -qx "CONFIG_$key=y" .config
  grep -qx "#define CONFIG_$key 1" include/generated/autoconf.h
done
grep -qx '# CONFIG_MDT_INIT is not set' .config
diff -u <(grep '^CONFIG_' "$RUN/ref8/reference/.config"|sort) <(grep '^CONFIG_' .config|grep -v '^CONFIG_CUSTOM_VDOT16'|sort)
make -j2 __NOT_DEFINED= CPT_CROSS_COMPILE=riscv64-linux-gnu- > ../build.log 2>&1
cp .config ../nemu.config
cp build/riscv64-nemu-interpreter-so ../reference.so
cd ..
sha256sum dot8.patch dot16.patch nemu.config deps.txt reference.so > hashes.txt
cat hashes.txt

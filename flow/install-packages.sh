#!/usr/bin/env bash
# Ubuntu 22.04 系统软件包。需要 root：sudo bash flow/install-packages.sh
set -euo pipefail
apt-get update
apt-get install -y --no-install-recommends \
  git make python3 xz-utils curl ca-certificates time file gnupg \
  gcc g++ cmake autoconf flex bison help2man perl libfl-dev libfl2 \
  zlib1g-dev libzstd-dev libsqlite3-dev libreadline-dev libsdl2-dev \
  gcc-riscv64-linux-gnu g++-riscv64-linux-gnu binutils-riscv64-linux-gnu
if ! test -x /usr/lib/llvm-19/bin/clang++; then
  install -d /etc/apt/keyrings
  curl -fsSL https://apt.llvm.org/llvm-snapshot.gpg.key -o /etc/apt/keyrings/llvm.asc
  . /etc/os-release
  echo "deb [signed-by=/etc/apt/keyrings/llvm.asc] https://apt.llvm.org/$VERSION_CODENAME/ llvm-toolchain-$VERSION_CODENAME-19 main" \
    > /etc/apt/sources.list.d/llvm19.list
  apt-get update
  apt-get install -y --no-install-recommends clang-19 llvm-19 lld-19
fi
echo 系统软件包已就绪

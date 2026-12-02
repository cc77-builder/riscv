# dot16 本地优化实验

基线为 `zufan@102402089ca063fd2e4b59d374505236e78dca08`。当前的软件对照是固定六层合成模型的 NQ 与 PQ，模型维度 288、中间维度 768、词表 32,000。历史窗口测量位置 0、token 1，实验运行对应 CPU 的周期和宿主经过时间分别记录。

## 截至 12 月 3 日的重建与测量

- `restore_nq.py` 从冻结 Git 对象选择性恢复原 f149 和 prefix 整核、相同 reference、flash 和原 NQ 目标镜像，逐一验证 SHA-256。运行中的两路比较使用完全相同的 77,125,408 字节目标镜像。
- `build_forward.py` 在独立目录中使用归档的源文件、目标文件、fixture 和当前机器的 AM/klib 重建应用。原共同 BIN 的 SHA-256 精确复现为 `fcc05cf2d1ccd2cc80c74e259d007da86b7758a626f58b7cb63dc6793c698365`，NQ 选择镜像为 `405029c6cbb4303c06f631bb63d8c42528c85256fae7cd4bd9a1e28f90e7b9a2`。本地 ELF 整文件摘要有变化。
- 仅在 NQ 的六层激活＋量化与最终分类器外围插入计数。目标镜像 SHA-256 为 `53a390970d53668467340f8ecd166edec2d4ba7a0fa9ec8fdbaf675cc4778833`。计数窗口含探针边界开销，不能从 NEMU 指令数推算耗时。
- 在同一份 ELF 上切换 UART 和原负控选择，运行原 NEMU 参考。正常例的全部 3,691,424 字节与原始独立 golden 逐字节匹配，异常标志、护栏和成功陷阱通过。负控翻转最后一个 logit 的字节后命中指定的拒绝码 94。运行摘要在 `receipts/`。

## 本机续接

WSL 原生运行根为 `/home/lizufan/vdot-research-20261202`。原完整目标的两路在 `nq-pair-01/{f149,prefix}`，分段计数在 `profile-target-01`。每个运行的 `launch.json` 和 `stdout.log` 可定位进程，`result.json` 只在子进程结束后写出。用 `ps -p <pid> -o pid,etime,comm,args` 核实。

复现使用 Ubuntu、GNU RV64 工具链、Nangate45 和原仓库内 NEMU 适配器。以下命令中的 GIT_DIR 指向原 Git 对象库的 Linux 可读路径，RUN 指向新的 WSL 实验目录，HERE 为本目录。大型归档仅取所需成员。

```sh
python3 -B "$HERE/restore_nq.py" "$GIT_DIR" "$RUN/inputs"
mkdir -p "$RUN/seed"
git --git-dir="$GIT_DIR" show 102402089:team/optimizations/o2/dot16/first-forward/w2-np/raw.tar.zst |
  zstd -dc --long=29 | tar -x --no-same-owner -C "$RUN/seed" build-01
python3 -B "$HERE/build_forward.py" "$RUN/seed/build-01" "$AM_HOME" "$RUN/profile" --profile
gcc -O2 -DMODE_SYSTEM -D__ISA_riscv64__ -I"$NEMU_SRC/include" -I"$NEMU_SRC/src/isa/riscv64/include" \
  "$CHECKOUT/team/optimizations/o2/r2-config-reuse/caller/runq-q288/forward-host/stages/target/reference_runner.c" \
  -ldl -o "$RUN/reference-runner"
python3 -B "$HERE/reference_forward.py" "$RUN/profile" "$RUN/reference-runner" "$RUN/inputs/reference.so" \
  "$RUN/seed/build-01/fixture/host-state-p0.bin" "$RUN/profile-reference"
```

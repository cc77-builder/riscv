# 决赛版的补充记录（2026-12-24）

| 文件 | 内容 |
| --- | --- |
| `hello.txt` | 决赛版整核运行 hello 与向量加法程序的输出，命令为 `flow/vdot run stage1` |
| `bit100-flipped.txt` | 错误检出实验：参考模型的点积结果第 100 位被故意改错，DiffTest 在第一条点积处终止 |
| `bit100-normal.txt` | 对照：同一整核、同一程序（`basic/dot8`），使用正常的参考模型 |
| `chain-commit-intervals.csv` | 依赖链场景中相邻两次计算的提交间隔，由 `flow/vdot run micro` 产生的 `stderr.log` 中的指令提交记录（`T13_RETIRE` 行）统计；RVV 以 `vwmul.vv` 计 |
| `vfex2/final.json`、`vfex2/contest.json` | 决赛版和选拔赛版 VFEX2 的面积、触发器和裕量，以及所用脚本、RTL 和工艺库的 SHA-256 |

**错误检出实验的做法**：把打过 `nemu-dot8.patch` 和 `nemu-dot16.patch`（都在 `flow/patches/`）的 NEMU 复制一份，将 `src/isa/riscv64/instr/rvv/vdot.h` 中的 `cpu.vr[vd]._64[1] = 0;` 改为 `cpu.vr[vd]._64[1] = UINT64_C(1) << 36;`，完整重新编译后作为参考模型运行。两个日志只摘录了关键行，文字没有改动。

**VFEX2 的综合**：使用 `flow/vdot cost` 的同一套综合脚本、工具和工艺库，只把综合对象换成 VFEX2（含 `VFMA` 和 `VIAluFix` 的执行单元）。运行前核对过两版 RTL 与 `flow/results/results.json` 中 VFEX0 所用的一致。

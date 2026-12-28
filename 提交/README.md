# 提交材料（决赛版）

参赛队伍：啊对对对对　　发布标签：`cie2026-final`

官网提交了三份技术分册、三段演示视频和配套证明材料。仓库另提供技术报告合订本。建议先看[证明材料前两页](测试数据与运行结果证明材料/测试数据与运行结果证明材料.pdf)，再按赛题要求查阅原始记录。

| 材料 | 位置 |
| --- | --- |
| 三阶段技术文档 | [技术文档/](技术文档)：第一阶段执行日志与过程、第二阶段设计与基础测试、第三阶段协同仿真与性能分析，共三份分册，另附一份含总览的合订本，合计 4 份 PDF。LaTeX 源码在 [team/submission/latex-v1](../team/submission/latex-v1/README.md) |
| 演示视频 | [项目演示视频/](项目演示视频)：对应三个阶段，共 3 个 MP4 |
| 证明材料 | [测试数据与运行结果证明材料/](测试数据与运行结果证明材料/请先阅读.md)：运行记录、逐项数据表、波形、综合记录和两次独立复现结果 |
| 复现步骤 | [复现操作步骤.pdf](复现操作步骤.pdf)（[网页版](复现操作步骤.md)） |
| 核对脚本 | [核对.py](核对.py)：核对 [manifest.json](manifest.json) 中每个文件的 SHA-256，并从原始运行记录重新算出文档中的周期数据 |

视频直接保存在仓库中，克隆后即可播放，不需要 Git LFS。

## 整体核对

在仓库根目录运行以下命令（Linux 或 WSL，Python 3.10 及以上）。

```bash
python3 提交/核对.py
```

程序先检查提交目录，再调用证明材料的离线核验程序，比对三份技术分册和仓库合订本及 131 个参考文件，最后使用仓库脚本从原始记录重算结果表。全程不联网，也不重新编译或仿真。

同一台开发电脑上新装的 Ubuntu 22.04（WSL2）与另一台队员电脑各通过 60 条用例。两次复现分别核对了 41 项周期，结果均与正式测量相同。其余 50 项涉及语言模型首词或选拔赛版整核，未在这两次复现中重测。详见[审核说明](测试数据与运行结果证明材料/核验/审核说明.md)。

## 测试程序的源码

运行所用的程序镜像在 [flow/guests/](../flow/guests)，每个程序压缩包的 SHA-256 记在其中的 `index.json`。

| 测试 | 源码 |
| --- | --- |
| hello 与向量加法 | [team/workloads/hello-vadd/](../team/workloads/hello-vadd) |
| 三类基础测试 | [flow/tests/basic/](../flow/tests/basic) |
| 四项微基准（含标准 RVV 对照） | [team/workloads/unified-vdot/](../team/workloads/unified-vdot) |
| 合法与非法用例 | [team/workloads/vdot-exceptions/](../team/workloads/vdot-exceptions) |
| 随机向量指令回归 | [flow/tests/vecmix/](../flow/tests/vecmix) |
| 混合指令、8×32 矩阵、数据流、真实权重矩阵、端口混跑、语言模型 | [team/optimizations/o2/dot16/lab/](../team/optimizations/o2/dot16/lab) 中的 `mixed`、`c8`、`stream`、`gemv`、`ports`；语言模型是 `pair_stock`（对应 llm-dot8）和 `forward`（对应 llm-dot16） |

前五行对应的镜像已从源码重新构建，与仓库中的文件逐字节一致；最后一行没有重新构建，镜像由 SHA-256 固定。

## 读日志时的注意事项

- `exceptions` 的日志中，`VDOT_EXTENSION_BEGIN` 之后每个 `VDOT_PACKED` 行是一个用例：编号、是否通过，以及压缩后的诊断数据。之前的几行是测试程序的自检，其中 3 行故意给出错误结果，用来确认检查有效。D00 用例在每个程序中都会运行，统计总数时只算一次。
- 一条用例的 `result.json` 中，`records` 是每个测量窗口的数据，`identity` 是仿真器、参考模型和程序镜像的 SHA-256。
- 选拔赛版的软件、单周期方案和 7 nm 工艺的评估记录在 [team/submission/latex-v1/evidence/](../team/submission/latex-v1/evidence)。

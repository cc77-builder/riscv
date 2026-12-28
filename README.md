# 香山昆明湖 V2 自定义向量点积指令 vdot（决赛版）

2026 CIE 全国 RISC-V 高水平创新及应用大赛 · 香山赛道 · 面向边缘 AI 大语言模型推理的 RISC-V 自定义 vdot 指令设计

参赛队伍：**啊对对对对**

本仓库在香山昆明湖 V2（MinimalConfig，VLEN=128）中加入自定义指令 `vdot.vv`：一条指令完成 8 对有符号 INT8 的点积，32 位结果写入目的寄存器低位，高 96 位清零。决赛版不再另建乘法器，而是**复用处理器原有的向量乘法阵列**，在末端加入归约网络（把多个乘积加成一个数的电路），并优化了三处影响时序的加法器；在此基础上还支持一条一次处理 16 对的扩展指令。下文把两条指令简称为 dot8 和 dot16。

**总决赛版本**  `cie2026-final`（Git 标签）

## 评审导航

### 提交材料

| 材料 | 位置 |
| --- | --- |
| 三阶段技术文档 | [第一阶段](提交/技术文档/第一阶段_执行日志与过程文档.pdf)、[第二阶段](提交/技术文档/第二阶段_设计与基础测试文档.pdf)、[第三阶段](提交/技术文档/第三阶段_协同仿真与性能分析.pdf)；[合订本](提交/技术文档/三阶段技术文档_合订本.pdf)供集中阅读，含九项评审指标与章节对照表 |
| 演示视频 | [提交/项目演示视频/](提交/项目演示视频)：第一阶段环境部署与向量加法、第二阶段解题思路、第三阶段波形仿真与性能分析 |
| 证明材料 | [证明材料 PDF](提交/测试数据与运行结果证明材料/测试数据与运行结果证明材料.pdf) · [数据目录与核验方法](提交/测试数据与运行结果证明材料/请先阅读.md) · [测试程序源码索引](提交/README.md#测试程序的源码) |
| 复现步骤 | [复现操作步骤.pdf](提交/复现操作步骤.pdf)（[网页版](提交/复现操作步骤.md)） |

### 赛题要求与对应位置

| 赛题要求 | 文档章节 | 代码与记录 |
| --- | --- | --- |
| 1.1 环境部署验证 | 1.5 | 程序 [hello-vadd/](team/workloads/hello-vadd)；[决赛版输出](提交/测试数据与运行结果证明材料/6_第一阶段/决赛版输出.txt) |
| 1.2 操作日志 | 1.3、1.4、1.8 | [第一阶段记录](提交/测试数据与运行结果证明材料/6_第一阶段) |
| 1.3 向量加法执行过程 | 1.6 | [vadd 波形](提交/测试数据与运行结果证明材料/3_波形/vadd.vcd)、[事件记录](team/evidence/stage1-20261009) |
| 2.1 设计文档 | 2.2～2.6 | 指令定义见 2.2；[早期规格与设计依据](team/spec/vdot.md) |
| 2.2 RTL 实现 | 2.4～2.6 | 见下方“vdot 源码” |
| 2.3 正数、负数、边界值测试 | 2.7 | [测试源码](flow/tests/basic/main.c)、[运行记录](提交/测试数据与运行结果证明材料/1_运行记录/final/basic) |
| 3.1.1 NEMU 指令扩展 | 3.2 | [nemu-dot8.patch](flow/patches/nemu-dot8.patch)、[nemu-dot16.patch](flow/patches/nemu-dot16.patch) |
| 3.1.2 协同仿真验证 | 3.2～3.4 | [全部运行记录](提交/测试数据与运行结果证明材料/1_运行记录)、[错误检出](提交/测试数据与运行结果证明材料/5_错误检出)、[点积波形](提交/测试数据与运行结果证明材料/3_波形) |
| 3.2 基线功能实现 | 3.5 | [点积与标准 RVV 两种写法](team/workloads/unified-vdot/generate.py)、[测量程序](team/workloads/unified-vdot/main.c) |
| 3.3 延迟加速分析 | 3.5 | [结果表](提交/测试数据与运行结果证明材料/2_汇总数据/RESULTS.md)、[逐窗口记录](提交/测试数据与运行结果证明材料/1_运行记录/final/performance) |

## 主要结果

功能和性能由整核 RTL 仿真测得，仿真时与参考模型 NEMU 比对；面积和时序来自逻辑综合。

| 方面 | 结果 |
| --- | --- |
| 功能 | 正数、负数、边界值全部正确；22 个功能测试程序全部通过 |
| 指令 | 2 个周期得到结果，每个周期可以接收一条 |
| 四项微基准，相对标准 RVV | 独立批量 3.07 倍，依赖链 2.93 倍，单次 1.20 倍，数据流 1.005 倍（基本持平） |
| 真实模型权重矩阵，相对实测最快的 RVV | dot8 为 0.88 倍，dot16 为 1.44～1.46 倍 |
| 语言模型首词计算（不含初始化），相对选拔赛版的 dot8 软件，都在决赛版处理器上测 | 优化后的 dot8 为 1.55 倍，dot16 为 2.36 倍，都包含软件优化的贡献 |
| 两个相关执行单元，相对选拔赛版 | 面积减少 1.80%，触发器减少 4.19% |
| 时序（4 ns 约束） | 点积所在的 VFEX0 由不满足变为满足 |

选拔赛版指 2026 年 11 月提交的版本，源码保留在本分支的历史中。面积和时序是 Nangate45 工艺库、布局布线之前的综合结果，只用来比较两个版本，不代表处理器的实际频率。

## 快速核对与复现

在 Linux 或 WSL 中使用 Python 3.10 或更高版本。以下命令获取总决赛标签对应的版本，核对文件、三份分册和合订本，并从记录重算 91 项周期数据，无需编译或启动仿真。

```bash
git clone --depth 1 -b cie2026-final https://github.com/cc77-builder/riscv.git
cd riscv
python3 提交/核对.py
```

从源码编译整核和参考模型，并重新运行测试（测试程序使用仓库中固定的镜像），全部命令见[复现操作步骤](提交/复现操作步骤.md)：

```bash
sudo bash flow/install-packages.sh && flow/vdot setup --tools
flow/vdot build                # 编译整核，约 25 分钟至 1 小时
flow/vdot run smoke            # 快速验证，几分钟，5 条用例应全部通过
flow/vdot run micro kernels    # 性能测试，约半小时
flow/vdot report --check       # 与仓库记录比较，应有 41 项完全一致
```

请用 `flow/vdot build` 构建，不要直接执行 `make emu`：对子模块 Yunsuan 的修改以补丁形式保存，由构建脚本自动应用。

## vdot 源码

| 内容 | 文件 |
| --- | --- |
| 归约网络与点积数据通路 | [VDotMac.scala](src/main/scala/xiangshan/backend/fu/wrapper/VDotMac.scala) |
| 接入向量乘法单元、检查合法性 | [VIMacU.scala](src/main/scala/xiangshan/backend/fu/wrapper/VIMacU.scala) |
| 乘法的最后一步加法 | [VDotSegmentAdder.scala](src/main/scala/xiangshan/backend/fu/wrapper/VDotSegmentAdder.scala) |
| 整数加法、浮点乘加中的加法 | [yunsuan.patch](flow/patches/yunsuan.patch) |
| 指令编码与译码 | [Instructions.scala](src/main/scala/xiangshan/backend/decode/Instructions.scala)、[VecDecoder.scala](src/main/scala/xiangshan/backend/decode/VecDecoder.scala)、[VecExceptionGen.scala](src/main/scala/xiangshan/backend/decode/VecExceptionGen.scala) |
| NEMU 参考模型 | [nemu-dot8.patch](flow/patches/nemu-dot8.patch)、[nemu-dot16.patch](flow/patches/nemu-dot16.patch) |

`VDot.scala`、`VDotElastic.scala` 等是选拔赛版的独立点积单元，决赛版默认不使用，保留用于对照。

## 目录

```text
提交/          比赛材料：技术文档、演示视频、证明材料、复现步骤
flow/          统一的构建、测试、测量入口 flow/vdot，以及测试程序和实测结果
src/           香山源码，含 vdot 的译码、数据通路和执行单元接入
team/spec/     指令规格与测量方法
team/models/   Python 参考模型和测试数据
team/rtl/      模块级测试顶层
team/workloads/              hello/vadd、微基准、异常测试等裸机程序的源码
team/optimizations/o2/dot16/ 共用乘法阵列、dot16 和矩阵软件的实验记录
team/submission/latex-v1/    技术文档的 LaTeX 源码
其余目录       香山上游工程，结构不变
```

测试所用的语言模型是公开的 TinyStories 15M，许可说明见 [THIRD_PARTY_NOTICES.md](team/optimizations/o2/dot16/research-20261202/release/THIRD_PARTY_NOTICES.md)。以下为香山上游说明。

---

# XiangShan

XiangShan (香山) is an open-source high-performance RISC-V processor project.

中文说明[在此](readme.zh-cn.md)。

## Documentation

XiangShan's documentation is available at [docs.xiangshan.cc](https://docs.xiangshan.cc).

The microarchitecture documentation on [docs.xiangshan.cc](https://docs.xiangshan.cc) is currently outdated for the latest version (Kunminghu). An updated version is in progress.

XiangShan User Guide has been published separately. You can find it at [XiangShan-User-Guide/releases](https://github.com/OpenXiangShan/XiangShan-User-Guide/releases).

## Publications

### MICRO 2022: Towards Developing High Performance RISC-V Processors Using Agile Methodology

Our paper introduces XiangShan and the practice of agile development methodology on high performance RISC-V processors.
It covers some representative tools we have developed and used to accelerate the chip development process, including design, functional verification, debugging, performance validation, etc.
This paper is awarded all three available badges for artifact evaluation (Available, Functional, and Reproduced).

![Artifacts Available](https://github.com/OpenXiangShan/XiangShan-doc/raw/main/publications/images/artifacts_available_dl.jpg)
![Artifacts Evaluated — Functional](https://github.com/OpenXiangShan/XiangShan-doc/raw/main/publications/images/artifacts_evaluated_functional_dl.jpg)
![Results Reproduced](https://github.com/OpenXiangShan/XiangShan-doc/raw/main/publications/images/results_reproduced_dl.jpg)

[Paper PDF](https://github.com/OpenXiangShan/XiangShan-doc/blob/main/publications/micro2022-xiangshan.pdf) | [IEEE Xplore](https://ieeexplore.ieee.org/abstract/document/9923860) | [BibTeX](https://github.com/OpenXiangShan/XiangShan-doc/blob/main/publications/micro2022-xiangshan.bib) | [Presentation Slides](https://github.com/OpenXiangShan/XiangShan-doc/blob/main/publications/micro2022-xiangshan-slides.pdf) | [Presentation Video](https://www.bilibili.com/video/BV1FB4y1j7Jy)

## Follow us

Wechat/微信：香山开源处理器

<div align=left><img width="340" height="117" src="images/wechat.png"/></div>

Zhihu/知乎：[香山开源处理器](https://www.zhihu.com/people/openxiangshan)

Weibo/微博：[香山开源处理器](https://weibo.com/u/7706264932)

You can contact us through [our mailing list](mailto:xiangshan-all@ict.ac.cn). All mails from this list will be archived [here](https://www.mail-archive.com/xiangshan-all@ict.ac.cn/).

## Architecture

The first stable micro-architecture of XiangShan is called Yanqihu (雁栖湖) and is [on the yanqihu branch](https://github.com/OpenXiangShan/XiangShan/tree/yanqihu), which has been developed since June 2020.

The second stable micro-architecture of XiangShan is called Nanhu (南湖) and is [on the nanhu branch](https://github.com/OpenXiangShan/XiangShan/tree/nanhu).

The current version of XiangShan, also known as Kunminghu (昆明湖), is still under development on the master branch.

The micro-architecture overview of Kunminghu (昆明湖) is shown below.

![xs-arch-kunminghu](images/xs-arch-kunminghu.svg)



## Sub-directories Overview

Some of the key directories are shown below.

```
.
├── src
│   └── main/scala         # design files
│       ├── device         # virtual device for simulation
│       ├── system         # SoC wrapper
│       ├── top            # top module
│       ├── utils          # utilization code
│       └── xiangshan      # main design code
│           └── transforms # some useful firrtl transforms
├── scripts                # scripts for agile development
├── fudian                 # floating unit submodule of XiangShan
├── huancun                # L2/L3 cache submodule of XiangShan
├── difftest               # difftest co-simulation framework
└── ready-to-run           # pre-built simulation images
```

## IDE Support

### bsp
```
make bsp
```

### IDEA
```
make idea
```


## Generate Verilog

* Run `make verilog` to generate verilog code. The output file is `build/XSTop.v`.
* Refer to `Makefile` for more information.



## Run Programs by Simulation

### Prepare environment

* Set environment variable `NEMU_HOME` to the **absolute path** of the [NEMU project](https://github.com/OpenXiangShan/NEMU).
* Set environment variable `NOOP_HOME` to the **absolute path** of the XiangShan project.
* Set environment variable `AM_HOME` to the **absolute path** of the [AM project](https://github.com/OpenXiangShan/nexus-am).
* Install `mill`. Refer to [the Manual section in this guide](https://mill-build.org/mill/0.11.11/Scala_Installation_IDE_Support.html#_bootstrap_scripts).
* Clone this project and run `make init` to initialize submodules.

### Run with simulator

* Install [Verilator](https://verilator.org/guide/latest/), the open-source Verilog simulator.
* Run `make emu` to build the C++ simulator `./build/emu` with Verilator.
* Refer to `./build/emu --help` for run-time arguments of the simulator.
* Refer to `Makefile` and `verilator.mk` for more information.

Example:

```bash
make emu CONFIG=MinimalConfig EMU_THREADS=2 -j10
./build/emu -b 0 -e 0 -i ./ready-to-run/coremark-2-iteration.bin --diff ./ready-to-run/riscv64-nemu-interpreter-so
```

## Troubleshooting Guide

[Troubleshooting Guide](https://github.com/OpenXiangShan/XiangShan/wiki/Troubleshooting-Guide)

## Acknowledgement

The implementation of XiangShan is inspired by several key papers. We list these papers in XiangShan document, see: [Acknowledgements](https://docs.xiangshan.cc/zh-cn/latest/acknowledgments/). We very much encourage and expect that more academic innovations can be realised based on XiangShan in the future.

## LICENSE

Copyright © 2020-2025 Institute of Computing Technology, Chinese Academy of Sciences.

Copyright © 2021-2025 Beijing Institute of Open Source Chip

Copyright © 2020-2022 by Peng Cheng Laboratory.

XiangShan is licensed under [Mulan PSL v2](LICENSE).

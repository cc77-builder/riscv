# 香山 vdot 参赛工程（决赛版）

2026 CIE 全国 RISC-V 创新应用大赛香山赛道，参赛队伍：啊对对对对。

本仓库在香山昆明湖 V2（VLEN=128）上实现了自定义向量点积指令：赛题规定的 `vdot.vv`（8 对 INT8，简称 dot8），以及团队自定义的扩展 dot16（16 对 INT8）。决赛版的点积复用处理器原有的向量乘法阵列，不再使用独立的点积单元。

**从这里开始**

| 想做什么 | 看哪里 |
|---|---|
| 在自己的电脑上复现 | [flow/README.md](flow/README.md) |
| 查看全部实测数据 | [flow/results/RESULTS.md](flow/results/RESULTS.md) |
| 阅读三阶段技术文档 | [team/submission/latex-v1/output/](team/submission/latex-v1/output) |
| 录屏 | [flow/录屏步骤.md](flow/录屏步骤.md) |
| 了解开发过程 | [当前开发路线](team/docs/development-route-current.md)、[开发计分板](开发计分板.md)、[历史存档说明](team/docs/历史存档说明.md) |

**主要结果**（整核 RTL 仿真，全部开启 DiffTest）

| 项目 | 决赛版 |
|---|---|
| 规定微基准，相对标准 RVV | 独立批量 3.07×，依赖链 2.93×，单次 1.20×，数据流 1.00×，周期与选拔赛版（11 月 8 日提交）相同 |
| 8×32 矩阵调用，相对标准 RVV | dot8 1.35×，dot16 1.96× |
| 真实模型权重矩阵，相对实测最快的 RVV | dot8 0.88×，dot16 1.44×～1.46× |
| 两个相关执行单元，相对选拔赛版 | 面积少 1.80%，触发器少 4.19%，VFEX0 在 4 ns 下由不满足时序变为满足 |

标准 RVV 没有统一的“最快写法”，倍数只在同一张表内有意义。面积和时序是 Nangate45 库布局前的估算，不代表芯片频率。

**主要源码**：[VDotMac.scala](src/main/scala/xiangshan/backend/fu/wrapper/VDotMac.scala)（归约网络与接入）、[VDotSegmentAdder.scala](src/main/scala/xiangshan/backend/fu/wrapper/VDotSegmentAdder.scala)（分段加法）、[yunsuan.patch](flow/patches/yunsuan.patch)（整数加法与浮点求和）。请用 `flow/vdot build` 构建，不要直接执行 `make emu`。

团队协作资料：[赛题要求与评分总览](赛题要求与评分总览.md) · [Agent 开发指南](AGENTS.md) · [双人协作与 Issue 入口](team/docs/collaboration-current.md) · [团队工程导航](team/README.md)。下方保留香山上游说明。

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

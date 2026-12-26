# 在一台新电脑上复现决赛版

`flow/vdot` 是构建、测试、测量和出报告的唯一入口。它只用 Python 标准库，不含任何个人路径。构建和测试产物都写入 `work/`，仓库源码不会被改动；`setup` 会把子模块切换到仓库记录的提交，补丁只应用在导出的副本上。

实测数字见 [results/RESULTS.md](results/RESULTS.md)。只想核对数据、不编译时，执行 `python3 提交/核对.py`。

## 需要什么

| 项目 | 要求 |
|---|---|
| 系统 | x86_64 的 Ubuntu 22.04，实体机、虚拟机或 WSL2 均可 |
| 内存 | 建议 16 GB 以上。不足时加大交换区也能完成，只是编译更慢，见“内存较小的电脑” |
| 磁盘 | 25 GB 可用空间。实测仓库与子模块约 1 GB，编译和测试产物约 5 GB，每多编译一个硬件变体再加几 GB |
| 网络 | 能访问 Ubuntu 软件源、GitHub、Maven Central、apt.llvm.org、download.oracle.com |

WSL2 用户请把仓库放在 Linux 的 home 目录，不要放在 `/mnt/c` 或 `/mnt/d`。

### 内存较小的电脑

只有编译整核时吃内存，生成 Verilog 那一步的瞬时高峰约 13 GB，可以由交换区分担。实测把编译限制在 6 GB 物理内存、另有 16 GB 交换区时，42 分钟编译完成（10 个线程，带波形的变体）。

WSL2 默认只分到电脑一半的内存。在 Windows 的 `%UserProfile%\.wslconfig` 中写入以下内容，再执行 `wsl --shutdown` 重开即可。这会关闭正在运行的所有 WSL 程序。

```ini
[wsl2]
memory=10GB      # 电脑共 16 GB 时用 10GB，共 24 GB 时用 14GB
swap=16GB        # 占用 C 盘空间
```

## 四步复现

```bash
# 1. 取代码
git clone --depth 1 -b release/cie2026-v1 https://github.com/cc77-builder/riscv.git
cd riscv

# 2. 装工具，拉取固定版本的依赖
sudo bash flow/install-packages.sh
flow/vdot setup --tools
flow/vdot doctor

# 3. 编译整核仿真器和参考模型
flow/vdot build

# 4. 运行并比对
flow/vdot run smoke
flow/vdot run func micro kernels
flow/vdot report --check
```

最后一条命令把本机得到的周期与 [expected.json](expected.json) 逐项比较。仿真是确定性的，相同源码应得到**完全相同的周期数**；测试失败或有任何一项不同时，返回非零并列出问题，没有运行的只统计数量。

大模型首词测试单独运行，适合放在夜间：

```bash
flow/vdot run app
flow/vdot report --check
```

12 月 23 日至 24 日在一份全新的 Ubuntu 22.04 中做过一遍，除首词测试外按以上步骤执行（源码从本地镜像克隆，硬件源码和补丁与现在相同；编译整核时指定了 `--jobs 3`，用时 154 分钟）：功能测试、微基准和计算核共 56 条用例全部通过，41 项周期与仓库记录完全一致。测试部分用时约 1 小时 50 分（20 线程的笔记本，占用受限）。

运行可以随时中断。再次执行同一条命令时，已经通过且仿真器、参考模型、程序镜像和启动代码都没有变化的用例会直接沿用；要强制重跑，加 `--fresh`。`report` 汇总已有的全部结果，不检查它们是否来自当前的仿真器，所以修改硬件后要把准备汇总的测试全部重跑，或换一个 `VDOT_WORK`。

## 命令

| 命令 | 作用 |
|---|---|
| `doctor` | 检查工具版本、内存、磁盘和依赖是否齐全 |
| `setup [--tools]` | 初始化子模块，拉取 NEMU 和 Nexus-AM；加 `--tools` 时把 JDK、mill、firtool、Verilator 装到 `work/tools` |
| `build [变体]` | 导出源码、打补丁、编译 NEMU 参考模型和整核仿真器 |
| `run 套件… [--core 变体]` | 并行运行测试，`--only` 可按名称筛选，`--fresh` 强制重跑 |
| `cost 变体…` | 综合执行单元，给出面积和布局前时序 |
| `report [--check]` | 生成 Markdown、CSV、JSON 三份结果 |
| `demo [--pause]` | 录屏用的短流程 |
| `wave 套件/用例` | 用 `final-wave` 变体重跑一条用例，写出 FST 波形 |
| `env` | 输出环境变量，`eval "$(flow/vdot env)"` 后可手工执行 make |

## 硬件变体

| 名称 | 内容 |
|---|---|
| `final` | 决赛版。点积复用 VFEX0 的向量乘法阵列，支持赛题规定的 dot8 和自定义扩展 dot16 |
| `final-dot8` | 同一份源码，关闭 dot16，只留赛题规定的指令 |
| `contest` | 选拔赛版（与 11 月 8 日提交的预赛版相同，内部编号 0f），用作对照。源码取自比赛分支的提交 `c0d0a892`，本地没有时会自动拉取 |
| `final-wave` | 与 `final` 相同，另可输出 FST 波形，供 `wave` 命令使用 |

## 测试套件

| 组 | 内容 |
|---|---|
| `smoke` | 三类基础测试、微基准自检、点积与标准指令交错、8×32 矩阵 |
| `func` | 正数、负数、边界值三类基础测试，1,304 个合法用例、37 个非法用例、微基准功能镜像、混合指令、4,500 组随机向量指令（其中 340 组含点积） |
| `micro` | 四项微基准（单次、依赖链、独立批量、数据流），3 组数据、每组 4 个正式窗口 |
| `kernels` | 8×32 矩阵调用、流式点积、TinyStories 真实权重矩阵、执行端口混跑 |
| `app` | TinyStories 15M 首词前向，标准 RVV、选拔赛版 dot8、优化后 dot8、dot16 |

所有用例都开启 DiffTest。通过的条件是：正常结束、DiffTest 没有差异、程序输出与参考一致。`selector` 类用例还要求测量窗口内的退休指令数与参考模型相同。

## 目录

```text
flow/
  vdot               入口
  config.json        硬件变体、测试套件、依赖版本，扩展方法见下文
  expected.json      仓库记录的周期数
  lib/               实现，每个文件对应一类命令
  patches/           对第三方源码的修改：Yunsuan 与 NEMU
  guests/            预编译的裸机程序，index.json 记录摘要
  tests/basic/       三类基础测试的源码；修改后要自己编译镜像并登记，见“扩展”
  tests/vecmix/      随机向量指令回归的生成器
  results/           提交时的实测结果
work/                本机产物，不进版本库，可整体删除
```

香山主体的硬件修改直接在 `src/`。Yunsuan 是第三方子模块，修改以补丁形式放在 `flow/patches/yunsuan.patch`，由 `build` 在导出的副本上应用。**因此不要在仓库根目录直接执行 `make emu`**，那样不会应用对 Yunsuan 的修改，也不会采用决赛版的配置，得到的不是决赛版。

## 扩展

- **增加硬件变体**：在 `config.json` 的 `cores` 中复制 `final`，改名后填写说明（`title`）、编译开关（`flags`）、补丁（`patches`）、参考模型（`reference`）和支持的指令（`features`）。改了 `src/` 后直接 `build` 即可，会重新导出工作区内容；新增的文件要先 `git add`。不要复制 `contest`，它的硬件源码取自历史提交，修改 `src/` 对它不起作用。
- **增加测试程序**：参照 `guests/basic.tar.xz`，每个用例一个子目录，里面放 `image.bin` 和它应当打印的 `expected.txt`（首行以大写字母开头时，各行都要用同一个大写前缀，如 `BASIC`），打包放进 `guests/` 并在 `index.json` 登记摘要，再到 `config.json` 的 `suites` 加一项，写明 `kind`（填 `golden`）、`guest` 和 `cases`。只改 `expected.txt` 时要用 `--fresh` 重跑。
- **控制占用**：默认按 80% 的 CPU 和内存安排并行任务数，并以低优先级运行。设置 `VDOT_SHARE=0.5` 可以再减，也可以用 `--jobs` 直接指定并行数。整核编译在生成 Verilog 时有约 13 GB 的瞬时内存高峰，这一步不受并行数控制。
- **换工作目录**：设置环境变量 `VDOT_WORK`。
- **用自己的工具**：不加 `--tools`，设置好 `JAVA_HOME`、`CHISEL_FIRTOOL_PATH`、`VERILATOR_ROOT` 和 `PATH`。`work/tools` 中已安装的工具优先于环境变量，执行过 `setup --tools` 的要先换一个 `VDOT_WORK`。

## 面积与时序

这一步不影响功能和性能复现。需要 Yosys 0.9、Berkeley ABC、OpenSTA、sv2v，以及 Nangate45 typical 库：

```bash
sudo apt-get install -y yosys berkeley-abc opensta
export NANGATE45_LIB=/路径/NangateOpenCellLibrary_typical.lib   # 摘要见 config.json
flow/vdot build contest && flow/vdot cost final contest
```

sv2v 用 [v0.0.13](https://github.com/zachjs/sv2v/releases/download/v0.0.13/sv2v-Linux.zip)，可执行文件放进 `PATH` 或 `work/tools/bin`。工艺库从 [OpenROAD-flow-scripts](https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/bf3f9b344bf7d9d999f199778a722833bccbd33c/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib) 下载，脚本会核对它的 SHA-256。

## 常见问题

| 现象 | 处理 |
|---|---|
| 编译整核要几个小时 | 先执行 `flow/vdot doctor`。Verilator 在用 g++ 时，用 `flow/vdot setup --tools` 重装；已经是 clang++ 时，多半是内存不足、并行任务数少，实测 3 个并行任务用了 154 分钟 |
| 编译被系统终止 | 内存不足。关掉其他程序，或用 `build --jobs 2` |
| `setup` 下载中断 | 重新执行，已完成的部分不会重来 |
| 需要代理 | 设置 `https_proxy`，git 和下载都会使用；mill 需要另设 `JAVA_TOOL_OPTIONS=-Dhttps.proxyHost=… -Dhttps.proxyPort=…` |
| 仿真器的 SHA-256 与结果表不同 | 正常。编译路径、提交号和调试打印的顺序会写进文件，不影响功能。以 `report --check` 的周期比对为准 |
| 某条用例失败 | 看 `work/results/变体/套件/用例/` 下的 `stdout.log`、`stderr.log` 和 `result.json` |

历史实验脚本仍在 `team/` 下，作为过程证据保留。它们依赖当时机器的路径和资源限制，不再是推荐入口。

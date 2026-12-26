> **当前适用范围：** [当前路线](https://github.com/cc77-builder/riscv/blob/0bd4a129a9427506f29d6448e7c4f1d2e4c92087/team/docs/development-route-current.md)决定任务顺序。以下为已验证历史环境及安装参考；新机器按当前工作包所需的实际版本、配置和输入预检。不要因阅读本文就重装环境、修改 WSL 配置或停止其他运行；已有任务使用其固定输入。

# 已验证的环境与安装方法

2026-10-09 在个人电脑完成验证：Windows + WSL2，Ubuntu 22.04.5 x86_64，Ryzen 7 7840H（8 核 / 16 线程），物理内存约 27.7 GiB。WSL 内存上限 20 GB、swap 16 GB。本记录描述实际已验证环境，不代表所有电脑必须使用相同内存或用户名。

## Windows/WSL 原生文件系统与工具分工（工程实践）

此处是工程执行的默认选择，不改变任务包、验证合同或资源预算，也不把原生工具选择本身视为功能、性能或 T17 验收。

| 源码／工作树和任务 | 默认执行位置 | 注意事项 |
| --- | --- | --- |
| Windows NTFS（如 `D:\...`）工作树上的 Git status/diff、完整索引检查、commit/push | **Windows 原生 Git**，直接使用 Windows 路径 | 避免经 `/mnt/d` 跨文件系统遍历大型 Git 工作树；发布仍遵守 Issue 短集成窗口、远端核对和快进规则 |
| Linux/WSL 原生目录（如 `/home/...`）中的 Git | **Linux 原生 Git** | 不因“统一用 Windows Git”而倒置跨文件系统访问 |
| Chisel/Scala、硬件生成、RISC-V 工具链编译、EMU/NEMU、波形／综合时序等重型任务 | **Linux/WSL 原生文件系统**，使用 Linux 工具 | 以当前工作包的固定工具和真实硬件／软件输入为准；受总体 CPU、内存和其他 Agent 的资源保护约束 |
| Windows 工作树与 Linux 运行目录之间的源码、二进制及证据交换 | 独立检出或固定快照，并在目标环境核验 | 记录完整 HEAD、未提交差异／源码快照、外部依赖和关键文件 SHA-256；不可直接把另一个工作树的 PASS 当作本次 PASS |

执行前先确认实际仓库根、工作树位置、分支、完整 HEAD、Git common-dir、未提交改动和正在使用的输入／输出；选择**与工作树所在文件系统一致**的 Git。需要 Linux 构建时在原生目录准备独立源码与输出，核对身份后执行已有合同；不要仅为省一次复制就反复扫描 Windows 挂载目录。回写报告、准备提交时由目标 Windows 工作树使用原生 Git 检查实际落盘字节与索引，必要时按实验合同核对 Linux 运行快照。多个 Agent 不共用可写工作树或 Git index，既有运行和冻结证据保持受保护。

**来源与限制：** 2026-10-24 R4 调用入口发布前，一次从 WSL 跨到 Windows 工作树的最终检查在约 300 秒超时，确认未提交、无残留进程和索引锁后，使用 Windows 原生 Git 完成剩余检查与提交（[原始发布检查](https://github.com/cc77-builder/riscv/blob/0bd4a129a9427506f29d6448e7c4f1d2e4c92087/team/optimizations/o2/r2-select/evidence/entry-runtime-v1/publication-check.json)、[Issue 记录](https://github.com/cc77-builder/riscv/issues/2#issuecomment-6376672788)）。两次执行并非严格的同命令 A/B 基准，不能据此宣称任意 Git 操作有固定加速比例。若某任务实测另一种放置更合理，可保留证据后调整；正确性与可复现性优先。


<a id="native-source-store"></a>

## 固定原生源码供体与新任务检出

新任务可使用 [prepare-native-source.py](../scripts/prepare-native-source.py) 创建固定自包含裸仓，再从它创建独立 `.git`、独立 index 的原生工作区。2026-10-25 已在本机验证固定 `cd4463660686079d365705bfd8f37a86c73161d4` 的供体、12 项真实 Git 用例、实际 T17/R4 源码绑定及后继提交增量接续；具体位置、输入 SHA、命令和边界见[源码供体结果](https://github.com/cc77-builder/riscv/blob/0bd4a129a9427506f29d6448e7c4f1d2e4c92087/team/evidence/native-source-store-20261025/README.md)。

```bash
python3 -B /path/to/current-team-checkout/team/scripts/prepare-native-source.py checkout \
  --store /absolute/native/path/fixed-store \
  --mode shared --output /absolute/native/path/new-task --threads 2
```

输出必须是新目录，源码在 `new-task/source`。`shared`直接依赖固定供体，供体需保留且不更新；`independent`复制完整可达历史，可独立迁移。每个任务直接从固定供体创建，不再从上轮实验检出延长共享链。新检出没有默认远端；需要后继提交时，将经过校验的增量 bundle 显式导入新工作区自身的对象库，另外记录完整 HEAD/tree 和验证结果，不向供体 fetch/push。最初创建状态不覆盖导入后的新源码。

本入口只处理已提交的 superproject 历史，不初始化子模块、不复制脏改动或工具／二进制输入，不转授 T17/EMU/性能资格。原七层供体链及其冻结／失败证据仍保留；本次新能力不授权清理旧目录，也不要求重建已满足当前合同的环境。

## 2026-10-25 空间整理与保全接续

本轮只清理明确结束任务的 1,038 项精确缓存／生成中间文件，原分配量 1.2696 GiB；26,064 项保护文件前后 SHA 相同。T17 生成 C++ 的原字节压缩保存在独立恢复根，原再生成超时证据保留，不记作重建 PASS。最终 EMU、参考、flash、AM 交付库、Git 供体链、冻结输入／波形和失败证据保留。不要直接运行会连最终 EMU 一起删除的官方清理目标。

七个历史审计检出共 5.7577 GiB 已做完整工作树／Git／元数据归档和实际恢复验证；**原七目录尚未退役**。原件清单、独立恢复入口、运行回执、有限 Git 换行状态差异以及 Windows 外部收拢的独立复核，见[空间清理与恢复记录](https://github.com/cc77-builder/riscv/blob/0bd4a129a9427506f29d6448e7c4f1d2e4c92087/team/evidence/environment-space-20261025/README.md)。三个物理恢复根必须保留；仓库证据包不包含其全部大恢复载荷。删除源码副本需要具体保留形式的决定和执行前重新核验，不由 DONE 自动授权。

恢复检查还发现原 `team/** text eol=lf` 会转换一份冻结 gzip 和一份 CRLF CSV。本轮为两份精确证据路径增加 `-text` 规则，工作树和 staged 属性均核对，原载荷／索引 blob 不变；不批量 renormalize 历史证据。

22:59 UTC 实测 Linux 已用 42.2188 GiB，VHDX 长度及宿主 API 报告为 51.4883 GiB；删除 Linux 文件没有自动使 VHDX 长度缩小。当前 `C:\Users\LiZufan\.wslconfig` 不存在，Linux `MemTotal` 16,094,264 KiB、swap 4,194,304 KiB。下节 20 GB／16 GB 是 2026-10-09 历史配置，不能当作现状或未经请求直接重新设置。本轮未 shutdown、改 swap、trim 或压缩 VHDX。

## WSL 内存

在 Windows 的 `%UserProfile%\.wslconfig` 中设置：

```ini
[wsl2]
memory=20GB
swap=16GB
```

保存正在进行的 WSL 工作后，在 PowerShell 执行 `wsl --shutdown`，重新进入 Ubuntu，用 `free -h` 核对。原机器 swap 文件放在 `D:\WSL\wsl-swap.vhdx`，新成员无需照搬该路径。较小内存的机器相应降低 JVM 堆和构建并行度，不能同时把 JVM 堆和构建进程占满可用内存。

## 固定源码

| 组件 | 已验证提交 |
| --- | --- |
| xs-env | `b0b506481e839a5df8a580e76f5aa246dc60fe7c` |
| 香山硬件基线 | `16ae9ddcda54fc9a2fddffad73174cf793ac7814` |
| NEMU | `a48a11f208ff81ad765591d83271d1b339fb3861` |
| nexus-am | `086a238062fdfb3281b745a537b361983d0154b5` |
| DRAMsim3 | `1d2a9bf6da8e050d975ef2669c42faa93943f489` |
| DiffTest | `62e4540c03c03aa947bdb67f4b6bf66f1a29c5d0` |
| yunsuan | `cadd3c2f43096e253d61296b33ac697be8354e29` |

在团队仓库运行 `bash team/scripts/prepare-dependencies.sh`：固定检出 xs-env，仅初始化配套 NEMU、nexus-am、DRAMsim3 及其递归子模块，然后锁定 NEMU 额外依赖。团队仓库自己的香山子模块通过 `git clone --recurse-submodules` 获取。脚本遇到已有依赖版本不同或已跟踪文件修改会停止，不丢弃队友修改。

NEMU 额外依赖的实际提交见 [锁定脚本](../scripts/lock-nemu-extra-deps.sh)。SimPoint 是 NEMU 已记录的子模块，通过递归初始化固定；其他额外下载仓库不能依赖当天默认分支，构建前必须执行锁定脚本。

## 已验证工具

| 工具 | 版本 |
| --- | --- |
| Oracle GraalVM JDK / javac | 21.0.12 |
| LLVM / Clang | 19.1.7 |
| Mill 项目版本 | 0.12.3 |
| Scala / Chisel | 2.13.15 / 6.6.0，由项目解析 |
| firtool | 1.62.1，由本次项目依赖解析 |
| Verilator | 5.052，提交 `ea338be98e1e838d3518809ce8899f85a009963c` |
| RISC-V GCC | 11.4.0，`riscv64-linux-gnu-` 前缀 |
| GNU binutils | 2.38 |
| 宿主 GCC / G++ | 11.4.0 |
| Make / CMake / Ninja | 4.3 / 3.22.1 / 1.10.1 |
| Python / GTKWave | 3.10.12 / 3.3.104 |

完整工具输出见 [tool-versions.txt](../evidence/stage1-20261009/tool-versions.txt)。Ubuntu 软件包版本清单提供历史来源信息，不建议无差别恢复整台主机的软件包。

## 新机器安装

先完成配套源码检出，然后加载路径。在团队仓库根目录执行：

```bash
source team/scripts/activate.sh
sudo bash "$TEAM_XS_ENV_ROOT/setup-tools.sh" --target base
sudo bash "$TEAM_XS_ENV_ROOT/setup-tools.sh" --target llvm
sudo bash "$TEAM_XS_ENV_ROOT/setup-tools.sh" --target mill
sudo apt-get install -y cmake ninja-build gtkwave
```

以上安装入口来自固定 xs-env 的 [setup-tools.sh](https://github.com/OpenXiangShan/xs-env/blob/b0b506481e839a5df8a580e76f5aa246dc60fe7c/setup-tools.sh)。软件源提供的补丁版本可能变化，因此安装后必须运行团队环境检查。

JDK 原安装脚本使用 Oracle `21/latest` URL；它会随时间变化，不能据此保证重装仍是 21.0.12。本队提供 [固定 GraalVM 安装脚本](../scripts/install-graalvm.sh)，使用已核对可下载的官方 21.0.12 Linux x64 归档和官方 SHA-256，安装到用户目录，不需要 sudo：

```bash
export JAVA_HOME="$HOME/.local/share/graalvm-jdk-21.0.12"
bash team/scripts/install-graalvm.sh
source team/scripts/activate.sh
```

新终端中继续导出相同的 `JAVA_HOME`；已安装原本机 `/opt/graalvm-jdk-21` 的成员可使用默认路径，无需重装。脚本遇到已有 JDK 版本不同会停止，不能覆盖现有安装。新版本需要单独验证后更新团队记录。安装方法参考 [Oracle GraalVM 安装说明](https://docs.oracle.com/en/graalvm/jdk/21/docs/getting-started/installation-linux/)；固定归档为 [21.0.12 Linux x64](https://download.oracle.com/graalvm/21/archive/graalvm-jdk-21.0.12_linux-x64_bin.tar.gz)，校验来源为 [官方 SHA-256](https://download.oracle.com/graalvm/21/archive/graalvm-jdk-21.0.12_linux-x64_bin.tar.gz.sha256)。

Verilator 在用户目录源码编译，避免官方脚本默认 `-j$(nproc)` 导致个人电脑资源不足。先安装依赖，再使用已安装的 Clang：

```bash
sudo apt-get install -y help2man perl autoconf flex bison libgoogle-perftools-dev \
  libjemalloc-dev numactl perl-doc zlib1g-dev liblz4-dev libfl2 libfl-dev
mkdir -p "$HOME/riscv-tools"
git clone https://github.com/verilator/verilator.git "$HOME/riscv-tools/verilator"
cd "$HOME/riscv-tools/verilator"
git checkout ea338be98e1e838d3518809ce8899f85a009963c
unset VERILATOR_ROOT
autoconf
./configure CC=/usr/local/llvm/bin/clang CXX=/usr/local/llvm/bin/clang++ LINK=/usr/local/llvm/bin/clang++
make -j2
sudo make install
```

回到团队仓库根目录：

```bash
source team/scripts/activate.sh
bash team/scripts/check-environment.sh
```

此检查核对配套源码提交、香山递归子模块与关键工具版本；香山 `HEAD` 可以包含本队新增文档提交，但必须保留硬件基线祖先。检查通过不等于新硬件改动已通过仿真。不要手动升级全局 Scala；项目 Mill 会读取仓库 `.mill-version`，启动器来源版本不等于项目版本。

## 使用现有环境

现有主机只需从 `/home/riscv/riscv-lab/xs-env/XiangShan` 运行脚本。`activate.sh` 会设置当前团队仓库为 `NOOP_HOME`，按 `TEAM_XS_ENV_ROOT` 指定 NEMU 和 AM，设置 `LINUX_GNU_TOOLCHAIN=1`。AM 默认不会自动启用向量 ISA，因此构建 workload 仍需显式设置 `MARCH=rv64gcv`。

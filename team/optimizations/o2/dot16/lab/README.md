# 同输入整核评测与点积实验

[赛题与设计取舍](赛题与设计取舍.md)列出各项要求、选择实验的依据和不能从结果推出的结论。这里保留 11 月稳定版 0f 和历史候选 SP1 两个参照。SP1 的 256 次依赖链为 1,601.25 周期，已比 0f 少 13.77%，其余三项差距较小。改进是否超过此前结果要分别回答。

[同输入评测总表](总表.md)按硬件、软件与输出要求区分结果，附[可机读明细](evidence/comparisons.json)。同一硬件、同一 ELF 通过选择字切换算法。只换硬件时要求同一选择字、相同退休数。改变硬件和软件的实验另列，绑定加前向没有独立的退休数核对时不作纯硬件比较。五次 NEMU 前向单独列出，不计为整核周期。

这套实验把三个问题分开量。比赛要求的指令在低 8 个有符号字节上能快多少，扩展到 16 字节能改变多少应用周期，付出的硬件成本有多大。保持 11 月的比赛交付不变。

| 对照 | 身份 | 可以说明什么 |
|---|---|---|
| 比赛提交版 | `c0d0a892a8315d34812810445b8d17e32d6050bf`，生产 `src` 树 `78a0c9385` | 规定的 dot8，8×32 库和等价 RVV |
| 最初的 dot16 | `102402089` 归档的 f149 和 NQ/PQ | 扩展指令及当时的软件。该提交的默认源码不等于归档候选 |
| 上一轮交付 | `798be1bbe` 的发布库、prefix 整核及实际权重 | 共享整数行、紧凑布局、精确上界剪枝的组合 |
| 本轮实验 | 同目录源码和[验收数据](evidence/) | 单项先测正确性、周期及代价，再决定是否进入组合 |

## 如何判读

- 赛题的 dot8 保持 e8、m1、VL=8、vstart=0、非掩码。低 32 位是符号扩展的内积，位 127 到 32 清零。dot16 用独立编码和 VL=16，是额外探索。比赛的四类窗口、负例、等价 RVV、应用和实现代价各列结果，不用应用成绩代替规定测试。评分项目见[赛题总览](../../../../../赛题要求与评分总览.md)。
- [micro.py](micro.py) 直接读提交版 16 个镜像及其计划，调用原检查器验证 UART，按原规则汇总。无观察器的核只提供 UART 和 DiffTest 证据。独立签收观察器需要额外关联 ROB、CSR 和 FU 事件。
- [c8.py](c8.py) 在同一个 ELF 内选原库、RVV 和[本轮内核](c8.S)。输入布局、调用方、输出槽和 CSR 后置条件不变。一次首次调用单列。三类输入各四个稳态窗口，每窗 16 次，主数取总周期除以 192，另报窗口中位数和范围。窗口包含相同的间接调用和循环成本。
- [gemv.py](gemv.py) 固定同一组训练权重、真实激活、288 行输出及 GS32 分组，分别覆盖分类器和最后一层 W2。按原 FP32 顺序逐组计算，并对上游结果、缓冲区、末组槽位和向量状态复核。离线重排和在线计算分开。单次调用只能说明该形状和初始状态。
- [forward.py](forward.py) 把旧 TA/FR、NQ/PQ、上一轮发布库和可选候选链接到同一程序。每次启动只改变选择字，使用真实 TinyStories 15M 的 BOS=1、位置 0。全词表路径比对 156,092 字节，包括 32,000 个 FP32 分数和有效 KV。贪心路径比对 28,092 字节、原词 ID 和分数位型。贪心收益只与取最大值的需求对应。绑定和前向分别计时，两窗之和不含会话初始化、结果检查和 UART。
- [guest.h](guest.h) 把两次 `rdcycle` 放在两次 `rdinstret` 内侧，每次读数两侧都紧邻 `fence rw,rw`。退休窗多含 4 条指令。独立 NEMU 的计数用于检查退休窗，所有性能周期来自香山。初测把未单独围栏的 `rdinstret` 放在内侧，出现读数偏差，初测不进入严格表。
- [audit.py](audit.py) 由反汇编回查计数点，重构各选择字、负控及 UART 开关后的镜像摘要，检查独立 NEMU 输出、原始日志、退出码、DiffTest、唯一预期陷阱和全部窗口。任何计数差异均保留为 `COUNTER_MISMATCH`，严格报告会拒绝该组。
- 降幅统一为 `(旧值 − 新值) / 旧值`，加速倍数为 `旧周期 / 新周期`。同核换内核、同软件换核和跨代整体变化分别标注。综合面积、时序和整核目标周期分开，不由面积推算功耗、主频或比赛得分。

## 11 月规定负载复测

基线取提交版 `submission/reports/evidence/sp1-4ns-comparison-20261108/performance-reference/METRICS.json` 的 `baseline`，即 0f 历史均值。表内没有用 SP1 实验值替换当时默认版本。两颗扩展核均执行相同的 dot8 程序。

| 窗口 | 11 月 0f | 最初 dot16 核 f149 | 12 月 prefix | 三者的 RVV | 两次复测相对 0f 的变化 |
|---|---:|---:|---:|---:|---:|
| 单次 | 71 | 71 | 71 | 85.25 | 0% |
| 256 次依赖链 | 1857 | 1857 | 1857 | 5440.5 | 0% |
| 128 次独立点积 | 221 | 221 | 221 | 678 | 0% |
| 64 对输入的加载、点积、存储 | 1127.5 | 1127.5 | 1127.5 | 1133 | 0% |

单位为周期。每颗扩展核跑 16 个程序，含功能、校准、预热等共 215 个窗口。主表用每种方法 3 组输入各 4 个正式窗口，共 96 个。两颗核的全部 215 条记录相同。对照 11 月公布的 24 个分组均值也没有差异。各个窗口的指令数另由 ELF 循环路径复算。没有新建 0f 观察核的退休事件，不能把历史均值称作本轮新跑的结果。

可查阅[比较明细](evidence/micro-history.json)、[f149 记录](evidence/micro-f149.zip)和[prefix 记录](evidence/micro-prefix.zip)。重算使用 [audit_micro.py](audit_micro.py) 与 [compare_micro.py](compare_micro.py)。扩展核另测了[混合指令与异常](共享乘法器.md)，其中保留了旧参考模型的失败。

## 同一输入的流式优化

原题必须在连续的 128 个 16 字节向量中，每两个向量取低八个有符号字节做点积，写出 64 个 16 字节结果。原题固定程序的结果在上表。下面另建同一 ELF，在三组原输入上比较不同循环。旧函数按原汇编逐字引入。每组首次执行和一次预热另记，其余每组四次计入均值。

| 每轮处理 | 退休指令 | 平均周期 | 正式窗口范围 |
|---|---:|---:|---:|
| 原始 dot8 | 648 | 1,126.00 | 1,126–1,126 |
| dot8，一次加载两个寄存器 | 520 | 1,124.08 | 1,124–1,125 |
| dot8，四对 | 193 | 489.67 | 489–493 |
| dot8，八对 | 156 | 482.92 | 482–487 |
| 原始 RVV | 904 | 1,139.25 | 1,139–1,140 |
| RVV，四对 | 356 | 747.33 | 747–748 |

在 prefix 核上，仅合并输入加载减少 19.75% 的指令，周期仅少 0.17%。实际的大幅变化来自一次装入多对输入，把独立的结果写回已用完的输入寄存器，再整组存入连续的输出槽。四对相对原程序少 56.51% 的周期，八对少 57.11%，加速 2.332 倍。八对相对四对只再减少 1.38%。此对照同时改变访存组织、可并行的点积数和循环次数，不能只归因于其中一项。四对 RVV 也比旧 RVV 快，八对 dot8 相对四对 RVV 少 35.38%。

[汇编生成器](stream.py)从原数据的原始字节独立复算标量答案。额外向量寄存器的保存、恢复和栈空间管理都在计时窗内。每窗检查 1,024 字节输出、哨兵、计数及向量状态，原始 RVV 沿用自身的暂存器约定。每组结束检查输入未被改写。走查 ELF 确认每条自定义路径都执行 64 条 dot8，RVV 路径不含 dot8。六条路径、108 个窗口、四个负控的[摘要](evidence/stream-prefix.json)和[原始程序与日志](evidence/stream-prefix.zip)均已保存。这里原函数的均值与前表有细小差异，因整套调用方和前序执行不同，降幅只在相同 ELF 内计算。

## 已签收的 C8 对照

在同一颗 prefix 核上用相同的调用程序，输入矩阵仍按行连续存放。每行两半各做一次 dot16，将前半和后半结果分别写入两组向量寄存器，借一次 LMUL=8 加法和一次整组存储生成八个 16 字节槽。无额外输入打包，函数返回时恢复 VL=8、vtype=0、vcsr=7 和 vstart=0。

| 内核 | 首次调用周期 | 192 次总周期 | 平均周期/次 | 每窗退休指令 |
|---|---:|---:|---:|---:|
| 原库 dot8 | 488 | 38,325 | 199.61 | 2,713 |
| 原库 RVV | 449 | 43,685 | 227.53 | 1,881 |
| 新 dot16 | 303 | 22,346 | 116.39 | 553 |

相对原库 dot8，首次调用少 37.91%，稳态少 41.69%。相对等价 RVV，稳态少 48.85%。三路共 39 个窗口的退休计数全匹配。这里先隔离同一硬件上的软件路径差异。[逐项摘要](evidence/c8-prefix.json)和[原始证据](evidence/c8-prefix.zip)可供离线复核。

### 只用原题 dot8 的候选

第二个 [C8 镜像](evidence/c8-expanded.json)加入了两条只用原指令的[行主序路径](c8_dot8.S)。每四行一次加载，低八字节直接使用。再从偏移 8 字节处整组读取，得到各段原来的高八字节。最后一次加载止于整个输入对象的第 263 字节，仍在调用者提供的 288 字节范围内。备选路径用组内滑动得到高八字节。两者均返回八个原尺寸的结果槽，没有额外打包。

| 同一镜像、同一 prefix 核 | 首次周期 | 192 次合计 | 相对原 dot8 的周期变化 |
|---|---:|---:|---:|
| 原 dot8 | 488 | 38,327 | 基准 |
| 原 RVV | 456 | 43,684 | 多 13.98% |
| 偏移加载 dot8 | 408 | 33,742 | 少 11.96% |
| 组内滑动 dot8 | 480 | 49,800 | 多 29.93% |
| 扩展 dot16 | 307 | 22,344 | 少 41.70% |

两个 dot8 候选每窗分别退休 1,081 和 1,097 条，性能差距明显。保留偏移加载，排除组内滑动。这里测量的输入和输出是原 C8 接口，位移读取的末端会接触后面的激活区域，不能将其直接移植到只分配 256 字节的独立权重对象。五条路径均经 13 窗口复核。[镜像和原始日志](evidence/c8-expanded.zip)可供复验。

## 真实权重与解码

[两参考词解码](两参考词解码.md)给出数学上界、全词表与贪心的区别以及复核命令。五次交错解码中，在前次发布库基础上，精算行合计减少 29.84%，贪心前向退休指令合计减少 11.13%，模型去掉 373,248 字节填充。独立 NEMU 和上游结果逐位一致。整核测量使用 [BOS 统一镜像的 8 个选择和 6 个负控](evidence/bos-04.json)。

## 复现

TRACE=0 时要求标准错误为空并核对 UART、镜像、ELF 和独立执行的退休数。选择 `carryT` 会在无独立点积单元的候选中关闭原 O2 专用观察器，仅打开原版 `VDOT_T13_TRACE`。这种构建要求标准错误完全由三类 T13 事件组成。原题和另建的流式程序都保留了起止标记，使用未改动的提交版 `check.py`，按实际 ELF 路径逐条检查窗口内的退休指令、计数器的 ROB 身份、围栏次序、CSR 采样和计数。矩阵、模型和混合程序没有起止标记，只核对计数指令的入队、采样、写回与退休数据，并要求全局时钟差与 UART 一致。实现见[观察记录检查](observer.py)。

建好两个流式镜像后，在实验根运行 `python3 -B "$LAB/test_stream_trace.py"`。测试从两个真实 ELF 各六个函数的指令路径构造模拟事件，覆盖循环、完全展开、RVV 与自定义指令。两条代表路径各检查本地文件和归档字节两种读入方式，并拒绝错误方法、错周期、错 PC、错指令、退休计数错误、嵌套标记、缺围栏、CSR 写入、额外消息和截断。测试生成的记录只用于检查解析器，不参与周期统计。

在 WSL 实验根运行 `python3 -B "$LAB/test_observer.py" fixtures-local.json` 可用 10 月归档检查上述两种 T13 读取逻辑。只有测试时才从旧的混合日志中提取对应事件，线上检查不滤掉其它输出。原始结果和脚本按提交版哈希核验。[读回测试](evidence/t13-fixtures.json)覆盖 16 份日志、215 个窗口、88,978 条退休事件和 860 次 CSR 采样。混入别的输出、截断、少事件、未知事件、读变写、错周期、错 ROB、错 PC 八项都被拒绝。旧日志只用来验证检查器。

独立复算总表时，在包含干净提交版 `dot8/` 的 WSL 实验根执行 `python3 -B "$LAB/report.py" . totals-local`。输出目录须为新目录。`LAB` 指向本目录。脚本读取 Git 内的归档和 `dot8/` 中的历史指标，检查归档摘要、数据组、退休窗口、镜像和输出约定，输出 `总表.md` 与 `comparisons.json`。发布时把前者放在此目录，后者放在 `evidence/`，使相对链接生效。新增回执时应保留历史原件并重新生成。对大模型，离线复核限于归档内的回执和摘要，完整权重需在原生目录执行 `audit.py` 检查。

在原先的 WSL Ubuntu 22.04 环境中，使用 Ubuntu 原生空目录，先激活比赛工具链。令 `LAB` 指向此目录，`GITDB` 指向持有上述提交的主仓库的 Git 对象库根目录，`CK` 指向训练好的 stories15M.bin，`NEMU_SRC` 指向已配置 SHARE ABI 的 dot16 参考代码。依赖版本及旧发布库复现见[上一轮说明](../research-20261202/release/复现.md)。只复核 C8 证据可直接运行 `python3 -B "$LAB/test_lab.py"`，不需重建整核。

```bash
# 在最多四核的同一个 taskset 环境下依次运行。以下为示例逻辑核编号。
taskset -pc 12-15 $$
export RUN=$PWD OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export SRC="$(cd "$LAB/../research-20261202" && pwd)"
python3 -B "$LAB/budget.py" . --init 4 --engine cost8/cwd/build/emu --engine share01/cwd/build/emu
# 按下文启动 Windows 端内存采样后，再启动这里的控制器。
python3 -B "$LAB/budget.py" . >jobs/controller.log 2>&1 &
controller=$!
exclusive_build() {
    local mib=$1
    shift
    LAB_BUILD_MIB=$mib python3 -B "$LAB/exclusive.py" "$@"
}
exclusive_build 1536 bash "$LAB/prepare.sh" checkout
exclusive_build 2048 bash "$LAB/prepare.sh" guests
exclusive_build 2048 bash "$LAB/prepare.sh" model
exclusive_build 512 python3 -B "$LAB/c8.py" . c8-02
exclusive_build 512 python3 -B "$LAB/c8.py" . c8-04 --dot8-designs
exclusive_build 512 python3 -B "$LAB/stream.py" . stream-01
exclusive_build 512 python3 -B "$LAB/stream.py" . stream-02 --wide
exclusive_build 1536 python3 -B "$LAB/forward.py" . "$CK" bos
exclusive_build 1024 python3 -B "$LAB/gemv.py" . gemv --weights bos/weights.bin
for m in dot16 dot8 rvv; do
    python3 -B "$LAB/run.py" . c8-02 "$m" prefix "c8b-prefix-$m" || exit 1
done
python3 -B "$LAB/audit.py" c8-02 c8-check.json c8b-prefix-{dot16,dot8,rvv}
for method in dot8 rvv pair quad oct rvv4; do
    python3 -B "$LAB/run.py" . stream-01 "$method" prefix "pair-prefix-$method" || exit 1
done
mkdir -p evidence
python3 -B "$LAB/bundle.py" evidence/stream-prefix stream-01 pair-prefix-*
python3 -B "$LAB/bundle.py" evidence/stream-prefix
for method in dot8 rvv dot16 offset slide; do
    python3 -B "$LAB/run.py" . c8-04 "$method" prefix "c8c-prefix-$method" || exit 1
done
python3 -B "$LAB/bundle.py" evidence/c8-expanded c8-04 c8c-prefix-*
python3 -B "$LAB/micro.py" . prefix micro-prefix
python3 -B "$LAB/audit_micro.py" prefix micro-prefix evidence/micro-prefix
# 其余实验也已结束时再停止两端监控。
touch host.stop
wait "$controller"
```

开始前把上述路径以及指向上一轮 WSL 原生目录的 `OLD` 导出。Windows 端用 [host-memory.ps1](host-memory.ps1) 的 `-RunDir` 指向同一目录的 WSL UNC 路径，`-MaxMinutes` 设为实验允许的分钟数。重新部署时选用新的空目录，并据主机情况选择至多 4 个逻辑核。控制器只管理这个目录内明确登记的模拟器。

仿真恢复要求 Windows 至少 7.5 GiB 可用、WSL 至多 6.25 GiB。Windows 低于 6 GiB、WSL 超过 7 GiB 或宿主采样失效时暂停。编译另用 [exclusive.py](exclusive.py) 独占，在所有受管仿真确已停止后才进入具有 CPU 亲和性、内存和交换空间上限的临时服务。启动时可用量须覆盖任务限额另加 7 GiB。1 至 3 GiB 任务先检查连续四次采样，超过 3 GiB 的先检查七次采样。大任务还有 WSL 总占用和虚拟盘写入保护。各项结果由实际输出和退出记录签收，资源中断留下的目录不能充当完成凭证。

[bundle.py](bundle.py) 在原生目录重算正式指标并收集回执，离线时再检查每个文件摘要、启动信息、参考模型、UART、退休数与汇总。小程序另附 ELF 和镜像，可离线反汇编和重新构造选择字。大模型权重与大镜像留在原生实验目录，复核二进制身份时需要原始文件。执行 `python3 -B "$LAB/test_lab.py"` 可测试日志破坏、归档破坏、摘要篡改和内存保护等失败情形。

# dot16 本地优化实验

基线为 `zufan@102402089ca063fd2e4b59d374505236e78dca08`。当前的软件对照是固定六层合成模型的 NQ 与 PQ，模型维度 288、中间维度 768、词表 32,000。历史窗口测量位置 0、token 1，实验运行对应 CPU 的周期和宿主经过时间分别记录。

## 五项验证进度

**贪心分类器。** 温度为零时，上游只需要最高分及其下标。先计算八行块的前三组点积，再用六组剩余权重的范数上界判定是否可能超过当前最高分。首位置的 96 行样本从 14,930 降至 11,636 周期，288 行从 43,676 降至 29,103 周期。另一个 96 行片段没有任何块能提前结束，耗时从 15,137 增至 19,660 周期。三个样本的胜出下标、分数位模式和标志均一致。在 NEMU 上，32,000 词完整贪心首 token 由 3,005,956 降至 2,283,057 条前向指令（24.05%），三个位置的胜出词及分数均逐位相同。整核周期对照已启动。[完整贪心验证](receipts/greedy-full01.json)。[适用范围和舍入余量](greedy_bound/README.md) · [实测及五个位置的上界统计](receipts/greedy-screen01.json)。

**重复提示词的前缀复用。** 对共享开头 `[1,7]` 的两个独立请求，只保存六层已经写入的 K、V 行、模型绑定和 token ID。实测条目 27,672 字节。两个后续 token 分别取 19 和词表末项 31,999，恢复后的全部 3,691,424 字节状态分别匹配从头计算的结果。模型绑定或 token ID 不匹配，或缓冲区容量不足时拒绝恢复。此方案要求缓存命中同一模型上的确切前缀，活动请求仍使用原尺寸工作区。

在 f149 上，冷读已驻留数据，创建条目用 19,315 周期，恢复用 18,548 周期。完整三 token 请求已经采用仅末步计算 logits 的基线。后续 token 为 31,999 时，无缓存、首次未命中并填充、命中三条路径在 NEMU 分别退休 5,606,075、5,616,051、2,875,342 条请求指令。命中少 48.71%，首次填充多 9,976 条。已启动同一 f149、同一 ELF 的无缓存与命中对照，计时包含恢复和后续 token 的计算。[输入身份与正负控](receipts/prefix-fork01.json) · [实际轨迹](receipts/prefix-fork01.zip)。

**连续提示词。** 同一紧凑 ELF 从空 KV 状态依次处理输入。已知提示词只在最后一个位置计算 logits，加权求和从首个位置启用 RVV，QK 打分在已有实测收益的第 12 个位置开始切换。首位置的 f149 单头 QK 若用 RVV，耗时会从 578 增至 1,368 周期，加权求和则从 764 降至 303 周期。

| 已知提示词长度 | 逐位置计算 logits 的原版 | 最后输出 logits 并启用向量注意力 | 总前向退休指令降幅 |
|---:|---:|---:|---:|
| 12 | 35,983,142 | 18,725,938 | 47.96% |
| 256 | 1,676,013,886 | 491,764,078 | 70.66% |

这两行是 NEMU 对每一步前向指令的计数之和。256 步的浮点标志逐步通过，末步全部 3,691,424 字节与独立上游状态相同。单 token 核对了正常 logits，12 步另测了两项优化各自的贡献，并通过末 logit 翻转负控。`--compact-model MODEL --fast-attention --reuse-oracle RECEIPT` 编入连续路径，方法码 `0x41544c31` 逐位置交付 logits，`0x41545031` 只交付提示词末步的 logits。[各路径测量](receipts/attention-live01.json) · [完整参考输出](receipts/attention-live01.zip)。

**长上下文注意力。** 在这个六层模型中，每个头有 48 个维度。保持 KV 缓存格式和浮点运算顺序，分别沿时间并行计算 QK 分数、沿维度并行累加值向量。f149 实测最后一层最后一个头得到以下周期数。输出逐位一致，浮点标志相同，翻转参考值一位的负控均触发失败。

| 已见 token 数 | QK 原版 → RVV | 值向量加权求和原版 → RVV |
|---:|---:|---:|
| 12 | 4,288 → 3,047 | 4,564 → 1,217 |
| 256 | 85,179 → 43,458 | 87,558 → 20,584 |

另测了按八个位置连续存放键的布局，同时保留原键数组，计时包含写入当前键及维护副本。与已有向量实现相比，12 个位置的单头耗时从 3,309 降至 2,527 周期，256 个位置从 43,696 降至 29,485 周期。六层完整副本要多占 1,769,472 字节。本轮保留小样本结果，等整核给出 QK 的实际占比再决定是否采用。[小样本](receipts/blocked-scores01.json)。

将两项一起接入 36 个头，从上游程序实际生成的位置 254 状态继续执行第 256 个 token。NEMU 中，基线、仅优化值向量及两项组合分别退休 10,260,592、6,793,357、3,933,703 条前向指令。组合少 **61.66%**，三路均匹配全部 3,691,424 字节终态。原核只扩大到原版与组合版这一对，二者从相同的冷缓存检查点开始，前向周期待签收。[镜像身份与结果](receipts/attention-small01.json) · [原始记录](receipts/attention-small01.zip)。

从原始定形量化权重单文件导出紧凑模型，可运行 `python3 -B small_embedding/pack_raw.py weights.bin NEW_DIR`。17,101,440 字节原始输入即可生成与五文件转换逐字节相同的紧凑模型。此路径省去 52,592,256 字节中间输入。紧凑文件比原始单份权重多 456,256 字节（2.67%）；下文的 74.81% 节省对应原程序同时携带五份输入的部署方式。43 个张量中的 86 个边界权重和特殊尺度位模式经过额外改动核对，输出其余字节保持一致。[单文件导出与筛选数据](receipts/small-screens02.json)。

另外三项小实验已停止扩展。双输入完整输出共 576 项，32 行分块只省 1.73% 周期。四行点积紧凑结果的乐观与串行发射代理分别省 7.41% 与 3.72%，只对应受限输入上的现有指令调度。无损 INT5 软件解包让 96 行权重少占 37.5%，计算却从 14,174 增到 16,769 周期。[试验镜像及日志](receipts/small-screens02.zip)。

**模型体积。** 固定六层模型原有五份输入合计 69,693,696 字节。紧凑格式用一份 17,557,696 字节的只读数据保存归一化权重、两种形状的 INT8 权重及尺度，体积减少 **74.81%**。导出时核对 43 个张量及整张词嵌入表的 9,216,000 个 FP32 位模式。f149 上，冷读词表末项并恢复 288 个 FP32，查原表用 974 周期，按需解码用 1,029 周期。正负控也核对了浮点和向量状态。完整程序的 NQ 首 token、NQ 连续三个 token 与 RVV 首 token 在 NEMU 上均通过 3,691,424 字节状态核对。零拷贝原尺寸布局的一对首 token 和紧凑格式的两 token 对照正在原核运行。[小实验及模型文件大小](receipts/direct-and-embedding01.json) · [完整程序身份及正确性](receipts/compact-full01.json)。

**已知提示词。** 上游 `generate()` 在提示词中间位置直接读取下一个输入 token。紧凑程序提供 `research_compact_prompt_step`，中间步更新状态，最后一步交付 logits。对两个真实输入位置，96 行分类器从 21,960 降至 14,135 周期。完整两 token 在相同 ELF 的 NEMU 前向窗口中少退休 1,459,634 条指令（25.54%），末状态逐字节相同。单 token 仍执行分类器。整核的两 token 总周期待签收。[小实验、参考及错误格式负控](receipts/prompt-small01.json)。

复现时，`python3 -B small_embedding/compact_model.py FIXTURE NEW_DIR` 导出 `model.bin`。使用 `build_forward.py SEED AM OUT --study --compact-model NEW_DIR/model.bin` 链接紧凑客机，可加 `--prompt-prefill` 编入上述提示词入口。两种前向的方法码分别为 `0x434d5031` 和 `0x50464c31`，均沿用原全状态参考和 `study_emu.py`。保留原五个文件尺寸的尺度布局可用 `small_layout/model_layout.py FIXTURE NEW_DIR` 导出，用 `--inverse` 恢复两个原尺度文件。

12 月 3 日起优先验证能显著改善整个前向的方案。分类器裁尾、激活融合及仅 W2 打包的十个低收益整核任务已暂停。连续 token 的全量打包和 prefix 硬件复验仍在运行。

**离线尺度布局。** 在已加载模型上，让 f149 从冷缓存直接读取离线排好的尺度。保留相同的 INT8 权重、模型字段地址、文件大小和计算顺序。

| 真实输入片段 | 原行序周期 | 现场打包加计算 | 离线布局直接计算 | 相对原行序节省 |
|---|---:|---:|---:|---:|
| 分类器 8 行，K=288 | 1,850 | 2,037 | 1,675 | 9.46% |
| 第 0 层 W2 8 行，K=768 | 4,231 | 4,431 | 3,699 | 12.57% |
| 分类器 96 行，K=288 | 16,933 | 17,094 | 14,186 | 16.22% |

所有输出逐位一致，每组浮点标志相同。翻转一位 golden 的负控均触发失败陷阱。完整文件格式经正反转换，17,101,440 字节权重和 134,784 字节尾块均逐字节还原。离线字段按原面板顺序读取后与独立参考的 1,949,184 字节尺度完全一致。计时从客机已能访问模型开始，外存读取时间另计。小实验通过后进入一对完整首 token 验证。[分组结果及暂停清单](receipts/offline-small01.json) · [原始退休日志与镜像](receipts/offline-small01.zip)。

| 方向 | 已取得的结果 | 下一项判定 |
|---|---|---|
| packed-Ws | 同 ELF 原核打包从标量的 10,004,319 降至 RVV 的 2,873,610 周期。尺度缓存 1,949,184 字节，其中填充行占 50,688 字节。两颗核的 16 个面板窗口逐项相同，四条路径在 NEMU 均通过十二 token 最终状态比对。[计时与空间](receipts/packed-scale-cost02.json) | 同一分段 ELF 首 token 前向省 1,836,651 周期，加上 2,815,885 周期打包后仍多用 979,234 周期。两条路径的整核全状态与成功陷阱均通过。连续 token 的累计回本点仍在测。[首 token 完整结果](receipts/packed-forward-final02.json) |
| prefix 硬件 | 实际整核生成边界下，FU 面积减少 26.97%，VFEX4 减少 2.13%。4 ns 下父级最差裕量从 0.517061 ns 降至 0.465545 ns，真实异步复位接口已证明 727 位等价。原 dot16 与 prefix 的冻结 NQ 均为 **13,485,355 周期、2,848,037 条指令**。[综合](receipts/integrated-ppa01.json) · [同程序窗口](receipts/nq-prefix-window01.json) | 两核均通过 3,691,424 字节终态、浮点标志及成功陷阱。前向周期数和退休指令数相同。包括核对与退出的客机总周期为 20,068,095 / 20,068,400。[双核终态](receipts/prefix-pair-final01.json)。 |
| 分类器 | 原 NQ 首 token 的分类器占前向 **57.52% 周期**，完整状态通过。在独立整核分类器中，仅裁尾块省 50,530 周期，再连续遍历省 38,779 周期。三路全部 32,000 个 logits、浮点标志、护栏与成功陷阱通过。[原核占比](receipts/nq-baselines-signed01.json) · [三路终态](receipts/classifier-terminal02.json) | 嵌入完整前向后，分类器少用 84,258 周期，整个前向少用 83,251 周期（0.634%）。本轮搁置该改动及其组合。[应用窗口](receipts/classifier-forward-window01.json) |
| SwiGLU＋量化 | 分组 RVV 在完整首 token 内使六层激活与量化少用 16,789 周期，整个前向少用 **14,226 周期（0.1083%）**。首版标量融合使整个前向多用 54,165 周期。另有六层独立片段及 36 组特殊输入通过原核检查。[成对应用窗口](receipts/fusion-forward-observed01.json) · [逐层对照](分组激活与量化.md) | 四个完整程序均已逐字节核对 3,691,424 字节并通过成功陷阱。已停止扩展组合。[终态](receipts/fusion-forward-final02.json) |
| 四结果点积 | **当前原型已否决。** 三种操作共存的 FU 面积增加 6.45%。原核上，16 个连续面板共享一次激活展开的等价调度仍多用 24.53% 和 23.60% 周期。真实新指令的参考模型与独立 RTL 已验收。[连续面板实测](receipts/stream-target01.json) | 本轮关闭此布局，保留可执行参考、八行内核和否决依据。 |

位置 0 的内核计数见 [退休 PC 记录](receipts/kernel-paths01.json)，逐层周期见[激活与量化](分组激活与量化.md)，局部面积、关键路径及四结果成本见[硬件与内核](硬件与内核.md)。

位置 0 的真实退休轨迹显示，原 NQ 及打包 NQ 各执行 974,592 条 dot16；全量和仅 W2 打包的四个 RVV 对照均执行零条自定义指令。全量打包将 NQ 的 60,912 条跨步向量加载改为单位步长加载，向量访存指令总数仍是 252,443。仅打包 W2 时替换其中 5,184 条。这里统计的是指令条数，缓存命中和总线事务另需硬件计数。[逐指令分类](receipts/retired-isa01.json) · [原始 PC 及位置计数](receipts/retired-isa01.zip)。

在未改动的三 token 对照 ELF 上单独运行第一个 token，逐条记录全部 60,912 次尺度加载的真实客机地址、步长与有效向量配置。同布局的 NQ 和 RVV 产生相同的地址序列。按 64 字节对齐地址分块，K=288 原布局的 55,728 次加载中，6,192 次跨四块、49,536 次跨五块；K=768 原布局每次跨八块。打包后每次加载均落在一块内。

| 尺度布局 | 逐次加载覆盖块数之和 | 整个前向的不同块数 |
|---|---:|---:|
| 原布局 | 313,920 | 30,500 |
| 仅 W2 打包 | 277,632 | 30,494 |
| 全量打包 | 60,912 | 30,456 |

全量打包的收益与单条加载的数据集中程度一致。这里按访问地址统计；缓存命中率及总线传输次数还没有测量。[八路地址统计](receipts/scale-addresses01.json) · [完整访问序列](receipts/scale-addresses01.zip)。

## 截至 12 月 3 日的重建与测量

- `restore_nq.py` 从冻结 Git 对象选择性恢复原 f149 和 prefix 整核、相同 reference、flash 和原 NQ 目标镜像，逐一验证 SHA-256。运行中的两路比较使用完全相同的 77,125,408 字节目标镜像。
- `build_forward.py` 在独立目录中使用归档的源文件、目标文件、fixture 和当前机器的 AM/klib 重建应用。原共同 BIN 的 SHA-256 精确复现为 `fcc05cf2d1ccd2cc80c74e259d007da86b7758a626f58b7cb63dc6793c698365`，NQ 选择镜像为 `405029c6cbb4303c06f631bb63d8c42528c85256fae7cd4bd9a1e28f90e7b9a2`。本地 ELF 整文件摘要有变化。
- 仅在 NQ 的六层激活＋量化与最终分类器外围插入计数。目标镜像 SHA-256 为 `53a390970d53668467340f8ecd166edec2d4ba7a0fa9ec8fdbaf675cc4778833`。计数窗口含探针边界开销，不能从 NEMU 指令数推算耗时。
- 在同一份 ELF 上切换 UART 和原负控选择，运行原 NEMU 参考。正常例的全部 3,691,424 字节与原始独立 golden 逐字节匹配，异常标志、护栏和成功陷阱通过。负控翻转最后一个 logit 的字节后命中指定的拒绝码 94。运行摘要在 `receipts/`。

## 本机续接

全量打包的分段 ELF 在 f149 实测，原 NQ 与打包路径从客机启动到首次 logits 的区间分别为 13,142,997～13,145,273 和 14,122,480～14,124,756 周期。两次使用同一计数起点，两者相差 979,483 周期。独立的 prefix 复验位于 `prefix-packed-target-01/run`，与 `segments-target-01-packed_nq/run` 共用同一个已校验的选路镜像。两路结束后，执行 `summarize_segments.py "$RUN/segments-target-01-packed_nq" "$RUN/prefix-packed-target-01" --candidate-hardware prefix` 可比对完全相同的程序、方法和控制字。[首 token 两个终态及跨核作业](receipts/packed-forward-final02.json) · [打包路径原始记录](receipts/packed-forward-final02.zip)。

已结束的完整融合程序可按原 ELF 恢复选路镜像。例如运行 `python3 -B "$HERE/archive_study_runs.py" "$RUN" "$HERE/receipts/fusion-rvv-final02.zip" segments-target-02-nq segments-target-02-vec --restore`。脚本核对三处选路控制、镜像摘要、归档和原核终态。标量对照已实际恢复并再清理一次。[标量空间记录](receipts/disk-pass20.json) · [分组 RVV 空间记录](receipts/disk-pass22.json)。

`summarize_nq_pair.py "$RUN" --arm f149` 核对冻结 ELF 的控制字和内嵌 gold、完整状态检查、四个原始 CSR 读数、DiffTest 及陷阱。原核本次前向退休 2,848,037 条，完整运行至成功陷阱共 20,068,095 客机周期。两颗核都结束后，去掉 `--arm f149` 可直接生成各项差值。[两个 NQ 基线的原始终态日志](receipts/nq-baselines-signed01.zip)。

分类器的三路独立对照使用冻结位置 0 的 288 个 INT8 激活和 9 个 FP32 尺度。三路均以原始尺度布局读取全部分类器权重。窗口外按位核对全部 32,000 个 logits、输入和两端共 32 字节护栏；另将第 31,999 行反转一位，参考模拟器和独立导出比对均检出该差异。三路 `fcsr` 均为 1。

| 路径 | 内核调用 | 八行输出存储 | 临时向量写回 | 窗口退休指令 | f149 周期 | 分类器峰值栈深 |
|---|---:|---:|---:|---:|---:|---:|
| 原分块 | 112 | 4,032 | 896 | 1,459,157 | 6,486,031 | 1,504 字节 |
| 仅裁最后 256 个填充行 | 112 | 4,000 | 896 | 1,447,458 | 6,435,501 | 1,504 字节 |
| 连续遍历且裁尾 | 1 | 4,000 | 8 | 1,440,089 | 6,396,722 | 208 字节 |

三路使用相同的分类器独立 ELF、原核及位置 0 输入。完整输出均通过，连续遍历且裁尾共减少 89,309 周期（1.377%）。[带终态的原始日志及两步差值](receipts/classifier-terminal02.json)。

在分类器入口记录栈指针后，对每条退休指令取最低值并核对返回时已恢复。原分块和仅裁尾块各含调用方的 32 字节和分块函数的 1,472 字节。连续路径在进入专用函数前已释放调用方栈帧，峰值少 1,296 字节。三次采样的退休 PC 直方图与此前的逐字节一致。[栈指针与反汇编](receipts/classifier-stack01.json)。

在完整程序中，分块和连续裁尾的分类器分别用 7,549,313 和 7,465,055 周期。前向分别用 13,137,227 和 13,053,976 周期，分类器之外合计多用 1,007 周期。与打包合用的作业在 `segments-target-01-packedclass/run`，参照同一 ELF 的 `segments-target-01-packed_nq/run`。[应用窗口与运行编号](receipts/classifier-forward-window01.json)。

完整程序的栈峰值由其余矩阵内核决定。编译器把连续分类器的临时数据放进前向函数的固定栈帧，使其从 544 增至 736 字节。分类器窗口内追加的栈深从 1,472 降到 0，但整次前向仍会调用其他矩阵内核，峰值从 2,352 增至 2,544 字节。[完整栈轨迹和反汇编](receipts/classifier-combinations01.zip)。

同一组合 ELF 还验证了普通尺度、全量打包两种布局各自的连续分类器与分组激活。四路均通过位置 0、1、2 的全部状态比对，两个融合版本的末 logit 负控检出预期差异。每次前向的 dot16 从 974,592 减至 969,984，恰好省去 256 个填充行的 4,608 条；六层激活另外加速多少，以组合原核周期为准。[四路参考结果](receipts/classifier-combinations01.json)。

内核调用及访存次数由 NEMU 退休 PC 复算，周期取自 f149。完整原核分段对照位于 `segments-target-01-{nq,class}/run`；分类器独立周期位于 `classifier-target-01-{panel,tail,stream}`。用 `build_forward.py --study --classifier-probe` 生成共同 ELF，`layer_run.py` 的三个方法为 `class_panel`、`class_tail`、`class_stream`。参考运行可加 `--bad-last-logit` 复现负控。`audit_classifier.py` 使用原 NEMU 参考源码树中的已配置头文件和三次正例的输入镜像，导出调用、输出和槽位存储计数。[原始日志及镜像还原参数](receipts/classifier-ablation01.zip) · [本轮空间核验](receipts/disk-pass15.json)

WSL 原生运行根为 `/home/lizufan/vdot-research-20261202`。原完整目标的两路在 `nq-pair-01/{f149,prefix}`，分段计数在 `profile-target-01`。每个运行的 `launch.json` 和 `stdout.log` 可定位进程，`result.json` 只在子进程结束后写出。用 `ps -p <pid> -o pid,etime,comm,args` 核实。

本机已完成的独立 NQ 和标量融合仿真速度为每秒约 495～498 个客机周期。历史单 token 的 PQ 运行耗费 22,713,500 个客机周期，按此速度约需 12.7 小时。因此后续完整前向默认由客机周期上限和终态陷阱控制；需要限制宿主墙钟时间时可给 `run_nq.py` 加 `--wall-seconds`。早已启动的运行继续沿用各自启动时的设置。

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

## 完整前向的尺度、分类器与激活候选

在 `build_forward.py` 加 `--study` 可以生成同一个 ELF。七条路径包括 NQ、PQ、两者对应的 packed-Ws、连续分类器、连续分类器与 packed-Ws 的组合，以及 SwiGLU 与 GS32 量化融合。分类器一次调用处理 4,000 组八行，最后一块处理 32 个有效输出。融合保留原始 FP32 运算次序，在产生激活时记录组内最大绝对值，量化沿用相同的转换、异常标志恢复和标量后备路径。

研究镜像 `forward-study-02` 支持原参考导出程序的 token 序列 1、7、19，初始状态为零。对七条路径分别运行长度 1、2、3 共 21 次。每次都检查末位置全部 3,691,424 字节、全部 logits、护栏、异常标志和终态陷阱；三个位置各有独立 gold。七条路径全部通过。前向计时结束后才输出 UART 和比较整个状态。尺度缓存为 1,949,184 字节，首次按量程 9 或 24 用 RVV 按步长读取八行，随后各 token 共用同一缓存。旧逐字节打包器保留在同一镜像，供独立比较。

实测周期从 `reuse-target-02-{nq,pq,packed_nq,packed_pq}/run/result.json` 读取。四项共用 f149、同一 ELF、相同三 token 序列和 DiffTest。每次装载镜像前，`study_emu.py` 还核对关闭 UART 后的镜像与已通过的参考试验 SHA-256 相同。单项的首 token 成本为准备时间加位置 0 前向；后两项位置分别记录复用后的周期。可用以下命令复现其中一组。

```sh
python3 -B "$HERE/build_forward.py" "$RUN/seed/build-01" "$AM_HOME" "$RUN/study" --study
python3 -B "$HERE/reference_forward.py" "$RUN/study" "$RUN/reference-runner" "$RUN/inputs/reference.so" \
  "$RUN/seed/build-01/fixture/host-state-p2.bin" "$RUN/ref-packed" --method 0x4e575331 --tokens 3
python3 -B "$HERE/study_emu.py" "$RUN/inputs" "$RUN/study" "$RUN/ref-packed/validation.json" "$RUN/emu-packed" --cpu 11
```

本轮清理 555,441,731 字节，包含与冻结输入逐字节一致的镜像、可重建目标文件以及已与独立 gold 核对的重复状态转储。清理前后 D 卷均为 92.71 GiB 可用；WSL 文件系统回收了约 530 MiB。原始日志、收据、工作树、冻结输入和运行中的镜像均保留。记录见 `receipts/disk-pass01.json`。

### 打包时间与首 token 成本

**只打包 K=768 的短序列对照。** 在固定面板测量中，原 NQ 与 packed-NQ 的 K=768 均值分别为 125,509.5、108,648.5 周期。若完整模型的六次 W2 调用保持这个差值，每个 token 可少用 101,166 周期，一次 227,315 周期的准备成本约需 2.25 个 token 才能覆盖。这是待整核验证的预测。

`build_forward.py --study --w2-scale-reuse` 生成四条路径共用的 ELF。NQ、PQ 均保留原有 172 次 K=288 面板调用，另两条只替换六次 W2；退休 PC 已验证每条路径。链接映像仅预留 165,888 字节 W2 尺度，较全打包少 1,783,296 字节。四种方法在位置 0、1、2 共 12 次完整状态比对通过，第 31,999 个 logit 的负控被拒绝。两种 W2 打包路径在第三个位置还逐字节核对了全部尺度。四个 f149 三 token 目标位于 `w2-scale-target-01-{nq,pq,w2_packed_nq,w2_packed_pq}`，结束后用 `summarize_reuse.py "$RUN" --w2-only` 计算四路逐 token 回本，单独比较两路可用 `--pair 候选目录 基线目录`。每个位置同时核对 f149 和 NEMU 退休数，按单 token 窗口和含打包的累计成本分别选择最快 RVV，出现并列时保留两个结果。[逐位置参考计数](receipts/reuse-retirement-pins01.json)。[四路证据及运行编号](receipts/w2-scale-reuse01.json) · [退休轨迹和参考原始记录](receipts/w2-scale-reuse01.zip)。

两种打包器均在同一 f149 和 ELF 通过 DiffTest、243,648 个 64 位字比较和成功陷阱。下表为只含转换的客机周期。模型绑定另计，标量和 RVV 两路分别为 1,439 和 1,427 周期。

| 尺度转换 | 输入面板数 | 标量 | RVV |
|---|---:|---:|---:|
| K=288 | 172 | 9,215,811 | 2,646,295 |
| K=768 | 6 | 788,508 | 227,315 |
| 合计 | 178 | 10,004,319 | 2,873,610 |

使用 RVV 一次少用 7,130,709 周期。缓存中有效行尺度占 1,898,496 字节，填充行尺度占 50,688 字节。12 个 W1、W3 矩阵各有 96 行填充，分类器有 256 行填充。对应的冻结 INT8 权重合计 405,504 字节，逐字节均为零；填充尺度的 12,672 个 FP32 值均为 1.0。[两条路径与布局核对](receipts/packed-scale-cost02.json) · [标量终态](receipts/pack-scalar-terminal02.zip) · [RVV 终态](receipts/focus-terminal01.zip)。

五项结束后的候选之一是将 W1、W3 的最后一块缩至实际 192 行。按当前八行内核，每个位置可少执行 20,736 条 dot16，另可直接写出最后 192 行。先测这 12 次调用的实际周期占比，再用真实六层输入对照裁尾前后的周期、激活和异常标志，随后决定是否接入完整前向。

`forward-study-02` 的 ELF 符号表中，`panel_scales` 位于 `0x8509cc00`，占 1,783,296 字节；`w2_scales` 位于 `0x85250240`，占 165,888 字节。两者合计 1,949,184 字节，原尺度仍保留。同 ELF 的四个方法都预留这两段静态内存，packed 两路在绑定后填写。两段在 ELF 中属于 NOBITS 的 `.bss`，本工程的 objcopy 使用 `--set-section-flags .bss=alloc,contents`，因此 86,477,424 字节的共同 BIN 中实际含有同样长度的初始零字节。客机计时从处理器启动起算，宿主读取 BIN 的时间另计。

`build_forward.py --study --pack-only` 生成一份专测镜像，沿用原模型绑定函数及两种打包器。计时分为绑定、172 个 K=288 面板以及 6 个 K=768 面板。三个窗口结束后，客机逐个核对 243,648 个 64 位字。参考结果中，标量打包的两个窗口分别退休 13,522,908 和 1,255,987 条指令，RVV 分别退休 371,100 和 32,317 条。收据在 `receipts/pack-reference01.json`。f149 的周期取自两项 `pack-target-01-*/validation.json` 终态。

完整前向使用同一 ELF 的四条三 token 运行。`summarize_reuse.py "$RUN"` 按同一程序测得的一次性打包周期加首个前向周期，给出模型已绑定时的首 token 成本。两个复用位置分别报告前向周期。回本比较和最快合格 RVV 的筛选均按各自累计成本计算，超出实测位置的预测单列。

`summarize_segments.py "$RUN/profile-target-01"` 从已签收的 UART 计算分类器及六层激活量化占前向的周期比例。比较两个候选时传入同一分段 ELF 的运行根目录，例如 `segments-target-01-nq` 与 `segments-target-01-class`。程序检查共同 ELF、状态摘要及原日志哈希，分开列出分类器、六层激活和完整前向的节省。

### 实际执行的内核

在原 NEMU 的宿主适配器中观察退休 PC，客机和参考库与原功能签收使用相同字节。四条路径均执行 172 个 K=288 面板及 6 个 K=768 面板，两种 PQ 的 178 次 RVV 调用均进入快速内核。未打包的 NQ、PQ 各执行 55,728＋5,184 次跨行尺度读取，打包后全部变为连续读取。对应两种 K 的内核内退休指令数在各自打包前后相同。由此，尺度访存是否改善须用整核周期判定。

原 NQ 的 112 个分类器面板在内核中合计退休 1,454,880 条指令，占观测到的 2,848,039 条前向指令的 51.08%，未计外层调用和末块复制。前向标记与 `rdinstret` 的边界相差 4 条。完整计数、二进制身份与每个运行的 PC 直方图索引见 `receipts/kernel-paths01.json`。

### 原版与 prefix 整核的同镜像面板计时

K=288 的两份原始记录均已冻结并核对。K=768 复用了冻结的 prefix 记录，在 f149 上使用同一镜像、参考库、启动固件、种子和原检查器补齐对照。每个 K 按 P、N、packed P、packed N 的顺序执行，再逆序执行一次。每个 K 的八个窗口在两颗核上逐项同周期、同退休指令、同结果摘要与异常标志。下表取同一方法两个窗口的平均周期。

| K | RVV P | dot16 N | packed P | packed N | N 路径节省 | P 路径节省 |
|---:|---:|---:|---:|---:|---:|---:|
| 288 | 45,639.5 | 27,353.5 | 45,047.5 | 25,655.5 | 6.21% | 1.30% |
| 768 | 164,607.5 | 125,509.5 | 162,987.0 | 108,648.5 | 13.43% | 0.98% |

每个窗口是一块 288 行面板的完整调用，打包在计时外。两种 K 共 16 个配对窗口的周期差均为零；首 token 总成本、权重复用及完整前向仍取三 token 应用运行。原始窗口、镜像与日志校验见 [两颗核的配对记录](receipts/packed-core-pairs01.json)。补测入口为 `replay_k768.py GIT_DIR INPUTS OUT --cpu CPU`，汇总入口为 `summarize_packed_pairs.py GIT_DIR OUT`。

### 超过三个 token 的复用窗口

若三 token 的整核实测尚未覆盖回本点，可使用同一组权重连续输入 1、7、19 四遍。宿主参考直接执行冻结版本的原始 `forward`，保留 KV 状态。权重、嵌入和前三个完整状态均与冻结文件逐字节相同。第十二个位置的完整状态包括全部 32,000 个 logits，由独立宿主导出。原 NQ、原 PQ、packed-NQ、packed-PQ 在同一 ELF 的 NEMU 运行均达到该状态，11 个热窗口的浮点标志均为 1。末个 logit 单字节注错触发预期拒绝。当前十二 token 提供正确性和计时入口，实际交点须取整核周期。[宿主、目标和原日志索引](receipts/reuse-horizon12.json)。

`reuse_oracle.py GIT_DIR FIXTURE OUT --tokens N` 可生成 4～256 个连续位置的参考，每个位置留状态摘要，磁盘只保存最终状态。构建使用 `build_forward.py SEED AM OUT --study --reuse-oracle ORACLE/result.json`。恢复本轮已验证的十二 token ELF 时，在 WSL 实验根目录执行以下命令。数据段有独立的热窗口计数区，避免覆盖打包计数。两条运行均成功后，以候选目录在前、基线在后的顺序比较。

```sh
unzip -n reuse-12-evidence-01.zip reuse-build-12-01/first-forward-w2np.elf reuse-build-12-01/first-forward-w2np.bin
python3 -B "$TOOLS/study_emu.py" inputs reuse-build-12-01 reuse-ref-12-packed_nq/validation.json reuse-long-packed-nq --cpu "$CPU_CANDIDATE"
python3 -B "$TOOLS/study_emu.py" inputs reuse-build-12-01 reuse-ref-12-nq/validation.json reuse-long-nq --cpu "$CPU_BASELINE"
python3 -B "$TOOLS/summarize_reuse.py" . --pair reuse-long-packed-nq reuse-long-nq
```

### RVV 打包的整核成本

原 f149 的独立打包程序已通过 DiffTest 和成功陷阱。模型绑定用 1,427 周期。随后 K=288 的 172 块耗时 2,646,295 周期，退休 371,100 条指令。K=768 的 6 块耗时 227,315 周期，退休 32,317 条指令。两项转换合计 **2,873,610 周期、403,417 条指令、1,949,184 字节尺度表**。在窗口外逐项比对 243,648 个 64 位字，结果全部相符。

按这笔一次性转换成本计算，三个 token 要求平均每次前向节省 957,870 周期才能回本，十二个 token 要求平均节省 239,467.5 周期。完整应用的实际回本点按同一 ELF 中的打包和前向窗口计算。[目标验收与周期](receipts/focus-terminal01.json)。[原始 UART、运行配置和客机重建数据](receipts/focus-terminal01.zip)。


### 冷启动计时原点

f149 的机器周期寄存器以仿真随机种子初始化。在原配置中，`rdcycle` 的绝对值不能直接充当经过周期。汇总工具用 64 位差值计算前向及打包成本，原始 CSR 值以十六进制保留。另一项口径包含客机启动、模型绑定、开始标记和打包。为恢复该口径，16 字节短程序在第一条 RAM 指令读取 `rdcycle`。种子 1 的原核在保留实际前向镜像其余字节时，仍然读到相同值 `cd2e1879d1561a87`，均在第 2,276 个客机周期前完成核对并进入成功陷阱。种子 2 的读数不同。

设某条完整前向的首个 logits 读数与校准读数之差为 Δ。该 logits 对应的客机时间位于 [Δ, Δ + 2,276] 周期内。同一硬件、闪存和种子的配对差值会抵消共同的计时原点。原冻结 NQ 的前向窗口仍为 13,485,355 周期，从客机开始到首个 logits 的区间为 13,491,175～13,493,451 周期。三个 token 的新实验单独计数。程序核对 128 MiB 内存、种子和无快照启动，并检查实际 ELF 对机器周期、计数禁止和调试控制寄存器的写入。[校准、时钟连线及四条冻结运行复核](receipts/f149-clock-origin01.json)。

在 WSL 上可用 `calibrate_cold_clock.py INPUTS FULL_GUEST_BIN OUT --cpu CPU` 重测。运行 `python3 -B test_reuse_clock.py` 可复核冻结读数、64 位回绕和错误种子拒绝。


### 分类器的首 token 占比

原 NQ 在 f149 的分段 ELF 中，完整前向用 13,482,075 周期。分类器用 7,754,822 周期，占 57.5195%。六层激活与量化合计 268,884 周期，占 1.9944%。其余前向和计数边界合计 5,458,369 周期。此前的 51.08% 只对应分类器面板内核的退休指令占比。

`summarize_segments.py RUN --observe` 可读出已经完整输出的窗口，记录当时 UART 前缀的字节数和 SHA-256。前三项检查包括同核同参考、前向方法和六层窗口齐全。后续的 3,691,424 字节全状态比较及成功陷阱由正式结果签收。独立分类器对照为 `segments-target-01-{nq,class}/run`。[实测窗口和基线身份](receipts/profile-baseline-observed01.json)。[原始 UART 前缀与单项启动记录](receipts/profile-baseline-observed01.zip)。

### 长上下文 softmax 的逐位等价向量化

同一已链接的 RISC-V libm 中，普通范围的 `expf` 用 32 项表及双精度融合乘加计算。本实现并行处理不同的输入，沿用其常数、运算顺序和 FP32 输出。求和使用有序归约，最后每项仍直接做浮点除法。在非最近偶数舍入、非有限输入或分数绝对值超过 32 时，交回原标量函数。这个范围让进入向量分支的最大值减法及指数参数都落入已核对的常规路径。

| 一头的实际输入 | 标量 f149 周期 | 向量 f149 周期 |
|---|---:|---:|
| 合成模型，12 个位置 | 1,189 | 606 |
| 合成模型，256 个位置 | 13,646 | 5,062 |
| TinyStories 15M，12 个连续生成位置 | 1,159 | 657 |

每项逐位比对全部归一化系数和浮点标志。另有 54 组标量对照，覆盖 3,145 个输入、变长尾块、范围边界、NaN、无穷以及五种舍入模式。第 255 位置从上游已到达的 KV 状态开始，在同一 ELF 的优化 QK 和 V 路径上，仅改 softmax，36 个头的 softmax 退休指令由 508,554 降到 50,004，完整前向由 3,933,821 降到 3,475,273，少 11.66%。3,691,424 字节状态通过核对，单字节负控被拒绝。完整前向的实际周期取决于原核上 softmax 的周期占比，等待原有阶段计数。

复现使用 `attention/softmax_pilot.py`、`attention/softmax_controls.py` 和 `attention/trained_softmax.py`。完整位置用 `build_forward.py --study --compact-model MODEL --attention-state ORACLE/result.json --ordered-softmax` 构建。方法 `0x41544231` 和 `0x41545331` 分别使用原标量及有序向量 softmax。[微测试及完整功能记录](receipts/ordered-softmax01.json) · [原始日志和固定输入](receipts/ordered-softmax01.zip)。

### 三 token 观察到 packed-NQ 在第二个位置回本

原 f149 的同一 ELF 执行 1、7、19 三个输入。原 NQ 的三个前向窗口分别为 13,140,866、13,107,178、13,150,635 周期。packed-NQ 为 11,297,405、11,307,937、11,347,362 周期，另付打包 2,812,164 周期和 1,949,184 字节。计入打包后，首 token 多花 968,703 周期，第二个累计省 830,538，第三个累计省 2,633,811（6.69%）。两路所有退休计数都与各自 NEMU 窗口一致。本记录截取自原 UART，采样当时两路都还未抵达终态。RVV 对照另行计数。[已输出的窗口和共同 ELF](receipts/reuse-nq-three-roi01.json) · [原始 UART 前缀](receipts/reuse-nq-three-roi01.zip)。

### 已知提示词的最后一层

提示的非末位置只须为后续 token 写入各层的 key 和 value。最后一层完成这两项后就能返回，省去该层的 query、注意力、输出投影、FFN 及最终量化。最后一个位置走原来的完整计算，产生全部 32,000 个 logits。该入口用于一段已知提示，中间调用交给下一位置的是 KV 缓存；需要查看中间激活或调用贪心分类器的代码仍使用其原入口。

和已经省略中间 logits 的同 ELF 基线相比，首个中间位置的前向退休指令由 1,384,247 降至 1,188,587（少 14.13%）。包括完整末位置，两 token 合计从 4,232,790 降至 4,037,143，少 4.62%。12-token 提示从 18,850,594 降至 16,555,802，少 12.17%。TinyStories 15M 的真实轨迹 1、9,038、2,501 也执行了同一指令段，两路最终的 3,691,424 个状态字节、三个位置的标志和上游一致。最后一个 logit 的单字节错误触发预期失败。这些数字为 NEMU 退休指令，另在 f149 上配对运行最短两 token 以测周期。

构建使用 `--fast-attention --prompt-kv-only`，方法 `0x41545031` 为原有末位置才出 logits 的基线，`0x4b565031` 为最后一层仅写 KV 的已知提示。训练权重复现入口为 `small_embedding/trained_prompt.py`。[两 token、12 token 与训练权重证据](receipts/prompt-last-layer01.json) · [原始运行记录](receipts/prompt-last-layer01.zip)。

### 两路完整输出共用向量寄存器内的权重

每次读取四行的 128 字节权重，保存在 v16 至 v23 中，让两个各自独立的激活都使用它。32 行共两组 32 项输出，权重加载请求从 18,432 减为 9,216 字节。保持原矩阵及尺度布局，所有输出和浮点标志均相同。增加的双路激活、尺度装配和半块循环使 f149 周期由 7,959 增至 8,870，慢 11.45%。该方案止于小实验。[原核结果](receipts/register-pair32-01.json) · [镜像及原始轨迹](receipts/register-pair32-01.zip)。

### 训练权重上的 256-token 已知提示

从 TinyStories 15M 的 BOS 生成连续 256 个 token，记录上游轨迹，再将这些 token 作为已知提示送入三条 RV64 路径。12 和 256 个位置均复核所有浮点标志、最终 3,691,424 字节状态、32,000 个 logits，以及翻转一个 logit 字节的负例。两段序列均未经过 EOS。

| 提示长度 | 常规逐位置输出 | 已有的向量 QK/V、仅末位置输出 | 再加入末层仅写 KV 和有序 softmax | 较已有优化减少 |
|---:|---:|---:|---:|---:|
| 12 | 36,096,879 | 18,840,011 | 16,524,661 | 12.29% |
| 256 | 1,677,332,424 | 494,318,812 | 372,107,190 | 24.72% |

表中为 NEMU 前向窗口退休指令总数。各路线在同一长度的同一 ELF 中选择，测试时互换数据段中的权重、输入和上游终态。真实周期按香山计时窗口单独签收。构建使用 `--fast-attention --ordered-softmax --prompt-kv-only`，训练轨迹入口为 `small_embedding/trained_prompt.py`。[分母、权重来源及状态哈希](receipts/combined-prompt01.json) · [每个位置的原始计数和负控](receipts/combined-prompt01.zip)。

### 两个短会话共享一个工作区

在一个顺次处理请求的工作线程上保留两份独立 KV，容量分别为 2 和 3。本方案将 148,388 字节的工作区复用，两份 KV 分别使用 27,648 和 41,472 字节，两个描述符各 24 字节。与每个会话固定分配一份 3,691,424 字节状态相比，总状态由 7,382,848 降至 217,556 字节，少 97.05%。一并计入共享的 17,557,696 字节权重，权重与状态之和少 28.73%。并行执行的工作线程各须拥有工作区，调用方应在下一次调用前消费或复制 logits。

同一个 RV64 客机轮流执行两个会话的五次调用，共核对 835,852 字节，包括每步全部 32,000 个 logits、有效 KV、注意力和中间激活。每步浮点标志为 1，翻转首个期望字节的负例触发 BAD。链接映射中的 BSS 各节合计 252,292 字节，包含 32 KiB 栈。主机上的两份独立上游状态提供期望结果。裸机复现入口为 `session_kv/rv64.py`。[精确大小与运行结果](receipts/session-kv01.json) · [ELF 节表、映射和原始运行记录](receipts/session-kv01.zip)。

调用方也可从容量 1 开始，取得更大的缓冲区后调用 `session_grow`。同址扩张时从最后一个 KV 分块向前移动，异址时仅复制已经写入的位置。五步训练轨迹中，两次同址扩容（1→2、2→3）各退休 5,120、20,178 条指令，一次异址扩容（1→2）退休 5,575 条。异址交接短暂多持有 13,824 字节旧存储。全部有效字段、32,000 个 logits 和浮点标志仍与上游相同。地址与未定义行为检查覆盖了 42 种容量和使用率组合，最大容量为 256。[扩容窗口](receipts/session-kv-growth01.json) · [客机与带消毒器的边界测试记录](receipts/session-kv-growth01.zip)。

另一种 QK 微内核将 48 维查询常驻寄存器，连续读取单个 key，通过两次有序归约保持乘加顺序。f149 同镜像上，1 个位置由 578 增至 677 周期，12 个位置由 3,052 增至 3,511 周期。两个样本的结果和标志一致，均在负控下触发 BAD。该路线止于小实验。[两个实测窗口](receipts/row-qk-small01.json) · [原始退休记录](receipts/row-qk-small01.zip)。

### 真实权重词表的分块上界

TinyStories 15M 的 32,000 行量化权重都不同，但不少行彼此接近。仅使用权重的固定抽样选出参考行 27,869，按每行与它的欧氏距离从远到近排列。对于任意输入，参考行的实际分数加上输入范数与块内最大距离的乘积，再计入 FP32 舍入余量，即为整块分数上界。一旦上界严格小于已经算出的最好分数，其余连续块都可跳过。相等时继续求值，按原始词 ID 决定并列第一。

八个真实连续位置，每一行的原始 GS32 分数都与上游逐位核对。按 288 行分块，原顺序每步只可略过 1,760 行，排序后各步可略过 21,056 至 22,208 行。在线扫描只从参考行与此前实际算出的候选取得当前最高分。真实 f149 的两个小样本包含参考行求值、输入范数、所有候选分数和词 ID 还原。第 0 位置 96 行从 15,181 到 9,534 周期；第 5 位置 288 行从 44,039 到 20,646 周期。两次均通过正确分数、原始词 ID、浮点标志及单字节损坏对照。此入口仅向调用方返回贪心选词。[原核小样本与全词表筛查](receipts/trained-anchor-screen01.json) · [原始退休轨迹与筛查输入](receipts/trained-anchor-screen01.zip)。

离线重排尺度的完整首 token 已输出两路 f149 计时窗口。在同一 ELF 上，原 NQ 为 13,486,314 周期，直接读取面板尺度为 11,110,793 周期，节省 2,375,521 周期（17.61%）。两路前向退休指令各自与 NEMU 一致。模型在测量前已驻留，范围包括分类器的 32,000 个 logits。原始 UART 截取时，终态检查仍在运行。[两个窗口及公共镜像身份](receipts/direct-layout-window01.json) · [原始 UART](receipts/direct-layout-window01.zip)。

### 两个真实会话的全词表贪心前向

独立格式 `XSANCH01` 仅存一份重新排列的共享嵌入和分类矩阵。原始词 ID 与物理行号的两张表各 64,000 字节，112 个距离上界占 448 字节，加上头部共多 128,512 字节。导出时逆向检查全部 9,216,000 个整数权重及对应 FP32 尺度。每次装入时核对两张映射互逆和分块上界单调。参考模型绑定开销从 1,870 增至 292,333 条退休指令。

两个独立会话轮流执行五步，每步从 32,000 行中返回最高分及原始词 ID。原始词序完整计算使用现有打包连续内核和原版贪心扫描。五次前向共 15,116,945 条退休指令，采用分块上界后为 9,959,632，少 34.12%。计入一次绑定，首个 token 少 24.63%，五步合计少 32.19%。两种布局的稠密模式和有界模式都通过上游逐步核对，包括选词、FP32 分数、各步浮点标志及有效激活/KV。改坏首步胜出分数和输入逆映射分别触发预期失败。CPU 周期另在 f149 上使用最短首 token 入口签收。复现入口为 `greedy_bound/anchor_forward.py` 和 `greedy_bound/anchor_native.py`。[含绑定和不含绑定的对比](receipts/trained-anchor-forward01.json) · [原始参考窗口与负控](receipts/trained-anchor-forward01.zip)。

# 浮点乘加中一处 107 位求和的验证

## 为什么要单独研究浮点单元

在共享乘加与整数进位改造后，VFEX0 的输入路径已有 +0.778301 ns 裕量。4 ns 下的最差路径在同一个父模块的浮点乘加单元，裕量 −0.544637 ns。从 `Vfma.vfmas_0.U_CSAnto2.U_CSA4to2_io_in_b_r[2]` 到 `Vfma.vfmas_0.lzd_adder_inv_mask_reg1[36]`，它跨过了压缩树后的求和与符号选择。该单元与点积没有乘法共享关系，保留不改动浮点的 `unitlook` 作独立对照，防止把旁路改造的收益记到点积本身。

## 改动

[生成脚本](rtl/wide_overlay.py)核对上游 Scala 摘要，在专用输出目录中只替换 `VectorFloatFMA` 内部的一个表达式。原来的 `out_sum + out_car` 保留低 107 位，两个操作数均是整数位串。FP16、FP32、FP64 都复用这个结果。局部符号选择落在第 22、48、80、106 位，所以[新的加法器](rtl/VDotWideSum.scala)以这些位为部分分组的起点，尽早得到高半部的选择信号。分组界限由格式和局部进位长度确定，没有增加流水级。

对每段同时计算无输入进位时的和、该段的进位 G 以及各位或值的与 P。对相邻高低段，合并后的产生信号为 `G高 | (P高 & G低)`，传播信号为 `P高 & P低`。P 与 G 可以同时成立，最高有效的产生位已决定这时的进位。14 组经过步长 1、2、4、8 四轮合并，按前一段的进位选本段的和或和加一。**所有组间进位都要保留**，包括跨过窄浮点格式取位点的进位。最后只丢弃第 107 位的溢出。

## 验收边界

1. [无约束整数等价](evidence/wide-proof.zip)。[SAT 检查](rtl/prove_wide.py)对任意 214 位输入证明 107 位输出等于模 2¹⁰⁷ 加法。将进位行的第 80 位翻转会得到反例。
2. [接线和上下文](evidence/wide-proof.json)。对两套配置各核对发出的 RTL。删去被替换的一行与新实例，恢复信号名后，原模块的其余 13,388 个词法片段和 208 处引用均一致，另行核对注释和预处理语句。将两个输入都连接到和行会被拒绝。除仿真打印顺序外，所有其他模块须保持原样。
3. [两条完整浮点流水线](evidence/wide-fp.zip)。[逐拍测试](rtl/WideCheck.cpp)覆盖 3 种格式、16 个操作码取值、8 个舍入字段取值和 4 种扩宽与分片选择组合，每组 128 个样本。包括保留编码、零、次正规、小数边界、无穷、NaN、随机数与空泡。196,608 个输入槽内有 178,358 个有效。连同复位与排空共 196,621 拍，每拍在低高两相比较 64 位结果和 20 位异常标志。异常标志非零的拍数含无效周期，不能视为异常指令数。这里核验二值 RTL 在替换前后的行为，不独立验证 IEEE 浮点标准。
4. [离线核验](wide_review.py)重新检查 SAT 记录、接线、测试输入和[浮点签名](evidence/wide-fp.json)。另在真实 VFEX0 复跑两组点积、乘加、非法输入和冲刷，双模式 189,640 次、仅 dot8 123,793 次发射，签名与前一版相同。该层测试不含整核调度竞争。

## 双模式父层实测

| 单一典型角，4 ns | 11 月 0f | 共享乘加和整数前缀 | 再改浮点求和 |
|---|---:|---:|---:|
| VFEX0 面积 μm² | 327,427.912 | 329,480.368 | 329,612.038 |
| VFEX0 输入至寄存器裕量 ns | −0.658843 | +0.778301 | +0.910541 |
| VFEX0 寄存器间裕量 ns | −0.539673 | −0.544637 | +0.648508 |
| VFEX4 裕量 ns | +0.458831 | +0.483659 | +0.483659 |
| 两单元合计 μm² | 614,524.372 | 602,275.870 | 602,407.540 |

更改浮点求和后，VFEX0 增加 131.670 μm²，寄存器间最差裕量提高 1.193145 ns。最差路径现从 `is_fp32_reg0` 出发。两单元合计仍比 0f 小 1.97%，触发器由 32,008 减到 30,666。第二、三列复用同一未再改动的 VFEX4。原始 0f 只支持 dot8，后两种均同时支持 dot8 和 dot16。重映射会同时影响许多网名和局部延迟，裕量变化指整组最差端点，不能解释为同一条物理路径的延迟变化。

关闭 dot16 后再独立生成和映射 VFEX0。此时 VFEX0 为 328,188.938 μm²，最差裕量 +0.712266 ns。与同一 VFEX4 合计 600,984.440 μm²，相对功能相同的 11 月版少 2.20%。在此基础上开启 dot16，两个单元增加 1,423.100 μm²，即 0.237%，未增加触发器。只有这最后一步对照可以回答可选指令在这一范围内的成本。

这里的正裕量限定于 Nangate45 布局前、指定输入转换和输出负载下的 setup。没有布线寄生、时钟树、保持时间、多角、动态功耗或跨模块路径结果。面积没有包含两个执行单元之外的译码与调度变化。

## 重建顺序

沿用[评测说明](README.md)中的单次独占函数与内存守卫。先重建 [m4](双进位路径.md) 并验证对应回执。命令中的输出名均要求目录不存在。`wide-proof` 和 `wide-fp` 的新 JSON 与 ZIP 逐对核验后，在实验副本的 `lab/evidence` 中使用对应的新回执。不同绝对路径和构建日志会改变摘要。

```bash
for name in wide wide8; do
  exclusive_build 1152 python3 -B "$LAB/rtl/emit.py" "$RUN/carrytree" "$RUN/unit$name" "$name" VFEX0
  exclusive_build 1152 python3 -B "$LAB/rtl/check_exu.py" "unit$name" "exu$name"
done
exclusive_build 384 python3 -B "$LAB/rtl/prove_wide.py" widecheck-01 evidence/wide-proof
# 复核并放入实验副本后再执行下一步。
exclusive_build 1024 python3 -B "$LAB/rtl/check_wide.py" widefp-01 evidence/wide-fp
exclusive_build 3072 python3 -B "$LAB/rtl/cost.py" unitwide ex0 map-unitwide-ex0
exclusive_build 3072 python3 -B "$LAB/rtl/cost.py" unitwide8 ex0 map-unitwide8-ex0
exclusive_build 2048 python3 -B "$LAB/rtl/collect.py" evidence/parents --parents --arms unitlook unitwide unitwide8
```

整核生成选项 `wideT` 额外检查两种配置的字节码、浮点对照与 FIR 模块名。能展开执行单元不代表已通过整核 DiffTest。父层面积和最差路径只采用[总表](总表.md)中实际完成映射的行。

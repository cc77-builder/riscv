# 香山点积实验源码包

适用于 11 月 `c0d0a892` 与其固定的 Yunsuan `cadd3c2f`。把此目录解压在仓库外。使用已初始化全部子模块、工作区和暂存区均干净的**独立副本**。不要在仍有仿真运行的目录安装。脚本只读检查，补丁由下面两条 `git apply` 施加。预检和应用后检查之间不要暂存、提交或生成文件。

```bash
set -euo pipefail
kit="$PWD"
: "${TREE:?请设为独立副本的绝对路径}"
python3 -B "$kit/verify.py" "$TREE"
git -C "$TREE" apply "$kit/xiangshan.patch"
git -C "$TREE/yunsuan" apply "$kit/yunsuan.patch"
python3 -B "$kit/verify.py" "$TREE" --applied
```

第一份补丁把点积路由到 VFEX0，复用两个 64 位乘法切片，保留逐元素乘加和固定的写回时序。第二份在 Yunsuan 内替换整数加法器进位网络与浮点乘加中的一个 107 位模加法。生成前先重编 Scala。`VDOT_DOT16=0` 为默认，保留原题 dot8。`VDOT_DOT16=1` 额外开启独立的 dot16 编码。选项在展开时生效，切换时使用新的生成目录。共享版不使用原专用点积队列的内部观测，关闭 `VDOT_O2_TRACE` 和 `VDOT_O2_ELASTIC`。复核比赛计数可启用 `VDOT_T13_TRACE`。

原题指令只取两个源寄存器各自的低八个有符号字节。结果低 32 位为有符号点积，其余 96 位清零。VL=8，SEW=8，LMUL=1，vstart=0，无掩码。dot16 需改用 VL=16 及支持扩展的参考模型。包内两份 NEMU 补丁来自已有归档，供 `a48a11f208ff81ad765591d83271d1b339fb3861` 的另一个独立副本使用。先应用 `dot8.patch`，仅在启用扩展时再应用 `dot16.patch`。按原工程固定依赖和参考模型配置构建。香山非法指令 tval 检查需与 DUT 的平台选项匹配，见实验目录 `ref16.sh`。不要对已经带补丁的 NEMU 重复应用。

`manifest.json` 提供补丁、脚本与修改后源文件的 SHA-256。它可定位误用或损坏，不能替代对压缩包来源的确认。包内不含工具链、权重、EDA 库或整核可执行文件。执行单元验收与整核验收分开，实际完成范围见同版本实验总表。

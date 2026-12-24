# 两条点积指令的波形

从决赛版整核运行三类基础测试的完整波形中截取，只含乘法单元和 DiffTest 提交观察口的信号，可直接用 GTKWave 打开。一个时间单位等于一个时钟周期。

| 文件 | 内容 | 输入 | 结果 | 提交 |
|---|---|---:|---:|---:|
| `basic-dot8.vcd` | 正数用例 dot8，结果 204 | 14434 | 14436 | 14441 |
| `basic-dot16.vcd` | 正数用例 dot16，结果 1496 | 22124 | 22126 | 22133 |

`fullProducts` 是乘法切片算出的 8 个 16 位乘积，`vimacs_0` 对应低 8 对，`vimacs_1` 对应高 8 对。完整波形约 550 MB，用 `flow/vdot build final-wave` 和 `flow/vdot wave basic/dot8` 重新生成。

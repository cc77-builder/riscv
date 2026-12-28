# 预编译的裸机程序

`flow/vdot run` 使用这里的程序镜像和参考输出，`index.json` 记录每个压缩包的大小与 SHA-256，首次展开时自动核对 SHA-256。

| 文件 | 内容 |
|---|---|
| `basic` | 三类基础测试，源码在 [../tests/basic/](../tests/basic) |
| `micro` | 四项微基准及其功能检查 |
| `exceptions`、`mixed`、`vecmix` | 算术边界与非法配置、混合指令、随机向量指令回归 |
| `c8`、`stream`、`gemv`、`ports` | 8×32 矩阵、流式点积、真实权重矩阵、端口混跑 |
| `llm-dot8`、`llm-dot16` | TinyStories 15M 首词，只用规定指令和加入 dot16 扩展各一份 |

## 第三方模型

`gemv`、`llm-dot8`、`llm-dot16` 含有 Andrej Karpathy 发布的 TinyStories 15M 模型权重（[karpathy/tinyllamas](https://huggingface.co/karpathy/tinyllamas)，模型卡标注 MIT 许可），已由本项目量化为 INT8 并重新排列。量化规则和前向计算顺序参考 [llama2.c](https://github.com/karpathy/llama2.c)，许可原文见 [THIRD_PARTY_NOTICES.md](../../team/optimizations/o2/dot16/research-20261202/release/THIRD_PARTY_NOTICES.md)。

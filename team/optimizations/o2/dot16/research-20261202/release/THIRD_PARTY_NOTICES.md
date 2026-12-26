# 第三方声明 · TinyStories 15M

本声明随 [vdot-final.zip](vdot-final.zip) 分发，覆盖 `vdot.elf` 内的量化模型及从中提取的模型。单独转发归档、示例或模型时，请一并保留本声明。原压缩包按历史摘要保留。

## 来源和转换

上游为 Andrej Karpathy 发布的 [karpathy/tinyllamas · stories15M.bin](https://huggingface.co/karpathy/tinyllamas/blob/58e1696980dcbdf80b2dfe876819104a174f5e78/stories15M.bin)。[同版本模型卡](https://huggingface.co/karpathy/tinyllamas/blob/58e1696980dcbdf80b2dfe876819104a174f5e78/README.md)标明 MIT 许可。本项目对权重做了量化和布局转换，提取和重建方法见[复现说明](复现.md)。

| 文件 | SHA-256 |
| --- | --- |
| 上游 FP32 权重 | `cd590644d963867a2b6e5a1107f51fad663c41d79c149fbecbbb1f95fa81f49a` |
| 归档内 `XSQRB001` 模型，12,744,196 字节 | `daaa7f9c93d71e90aa58cc62ab1b77ff3e938e3e614de95f7177305be21f4b4b` |
| 12 月 4 日归档 `vdot-final.zip` | `ee2ff818b52140eadd3a5da955955a3cce3d877cff4c1140e85d4346fb91ae17` |

历史提交 `933324d1b`、`a33002b8f`、`2739e5ad1` 和 `798be1bbe` 的归档内模型摘要一致。12 月 13 日的 [model-kit.zip](../../lab/evidence/model-kit.zip) 另需 `XSQRS001` 模型，该包不含权重。

## MIT 许可

以下保留项目引入的 [llama2.c 许可原文](../../../r2-config-reuse/caller/runq-q288/LICENSE.llama2-c)。其中的版权行来自该代码许可。模型的许可标识以所引模型卡为据，模型卡未另列版权年份。其他组件沿用各自的许可。

```text
MIT License

Copyright (c) 2023 Andrej

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

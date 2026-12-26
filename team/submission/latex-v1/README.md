# 香山昆明湖 V2 自定义向量点积指令技术报告

本文件夹是决赛版报告的 LaTeX 工程，2026 年 12 月更新。报告分三个阶段：环境部署与向量执行过程、指令设计与基础测试、协同仿真与性能评估。比赛按阶段提交三份 PDF；合订本内容相同，多一页总览。

编好的 PDF 在 `output/`：

| 文件 | 内容 |
| --- | --- |
| `第一阶段_执行日志与过程文档.pdf` | 第一阶段 |
| `第二阶段_设计与基础测试文档.pdf` | 第二阶段 |
| `第三阶段_协同仿真与性能分析.pdf` | 第三阶段 |
| `三阶段技术文档_合订本.pdf` | 合订本，与三个阶段共用正文 |
| `build-receipt.json` | 本次编译的时间、编译器和各 PDF 的 SHA-256 |

## 决赛版的主要内容

- **总览**：只在合订本中，一页，列出主要结果和九项评审指标对应的章节。
- **第一阶段**：环境部署、操作日志、启动代码不一致的定位，以及向量加法从译码到提交的执行过程。运行日期为 10 月 9 日、10 月 25 日和 12 月 24 日（决赛版整核）。
- **第二阶段**：指令定义、三个硬件方案的取舍、数据通路、接入流水线、加法器优化、功能验证和扩展能力。
- **第三阶段**：NEMU 扩展与协同仿真、功能测试、波形、四项微基准、矩阵、语言模型首词、面积与时序。选拔赛版与决赛版用相同程序逐项对照，标准 RVV 以实测最快的写法为基准。

第三阶段的数字来自 `flow/results/`；VFEX2 的综合结果、依赖链的指令提交间隔和决赛版的错误检出日志在 `evidence/final-20261224/`。

## 编译

**环境**

- Python 3.9 或更新版本，只用标准库。
- 完整的 TeX Live（推荐 2026），需要包含 `xelatex`、ctex，以及 Fandol、TeX Gyre、Latin Modern 字体，以及 fvextra、float、needspace、seqsplit、placeins 等常用宏包。安装 scheme-full 即可。
- 所用字体都随 TeX Live 提供，不依赖 Windows 字体，Windows、Linux、macOS 都能编译。
- 全部图片都是预先生成好的 PDF 或 PNG，编译时不需要 Inkscape，也不需要联网。

**命令**（在本文件夹中执行）

```
python -X utf8 build.py                          # 编译全部 4 份 PDF
python -X utf8 build.py --documents stage2       # 只编译某一份：main、stage1、stage2、stage3
python -X utf8 build.py --compiler "C:\texlive\2026\bin\windows\xelatex.exe"   # xelatex 不在 PATH 中时指定路径
python -X utf8 build.py --output-dir 其他目录     # 输出到别处，不覆盖 output/ 中的 PDF
```

每份文档排版三轮：前两轮更新目录和交叉引用，第三轮生成 PDF。结果写到 `output/`，同时生成 `build-receipt.json`，记录各文件的 SHA-256。各轮日志和中间文件（`*.aux`、`*.log`、`*-pass*.txt` 等）也会留在输出目录，提交前可以删掉，只保留 4 份 PDF。

`-X utf8` 用于避免 Windows 中文控制台的编码错误；在 Linux 和 macOS 上可以省略。

**检查编译是否正常**：输出目录下各 `*.log` 中不应出现 `Missing character`、`Overfull`、`undefined`，也不应出现 `multiply defined`。

## 文件组织

本文件夹只保留编译所需的文件、图片生成脚本和正文引用的证据。

| 路径 | 内容 |
| --- | --- |
| `main.tex`、`stage1.tex`～`stage3.tex` | 合订本与三份分阶段文档的入口 |
| `preamble.tex` | 版式、字体、图表宏 `\reportfigure` 与浮动参数 |
| `sections/` | 正文 |
| `report-figure-overrides.tex` | 每个图号实际使用的图片文件 |
| `figures/refined-20261224/`、`figures/refined-20261224-src/` | 正文的 14 张技术图及其生成脚本 |
| `figures/unified-20261107/` | 截图组图，报告实际使用；其余为 11 月版本的技术图，保留备查 |
| `figures/unified-20261107-src/` | 上述图片的生成脚本、SVG 和截图原图，改图时使用，说明见其中的 README |
| `figures/S2-TEST-*.png`、`figures/S3-WAVE-*.png`、`figures/source-screenshots/` | 直接引用的测试截图和波形截图 |
| `evidence/` | 正文摘录的日志，决赛版的补充记录（`final-20261224/`），以及选拔赛版综合、单周期方案对比和双工艺库参考的数据 |
| `build.py` | 编译脚本 |

## 修改时的注意事项

- **正文**：在 `sections/` 中修改，然后重新编译。图表都写成“图\ref{fig:…}”“表\ref{tab:…}”的形式，编号由 LaTeX 自动生成，不要手写编号。三个阶段分别编译，阶段之间不要用 `\ref` 互相引用，写“见第三阶段”即可。
- **插图**：用 `\reportfigure{图号}{图题}{最大高度}{备注}{来源}` 插入。第 4、5 个参数只留在源码里供自己查看，不会排版到图下；图的解释写在正文中。
- **图片文件**：在 `report-figure-overrides.tex` 中修改图号对应的文件。如需重画技术图，运行 `figures/refined-20261224-src/build_figs.py 图号`。
- **等宽字体**：短代码用 `\texttt{}`，文件路径用 `\fpath{}`（自动在 `/` 和 `.` 处换行），提交号和摘要用 `\hash{}`，含中文的文件名用 `\cfile{}`。不要用 `\seqsplit` 直接排路径，否则会变成正文字体。
- **空格**：汉字与代码、`\ref` 之间留一个空格，写成“表~\ref{tab:…} 列出”。
- **排版方式**：图和带表题的表格是浮动体，当前页放不下时会移到下一页顶部，由后续正文填满本页，因此图可能出现在引用它的段落之后一页。不要在图前加强制换页。

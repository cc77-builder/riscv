# 技术文档插图源码

以原版插图为底稿重画的 14 张图：配色取自原版，画法参照体系结构论文的数据通路图。原版保留在 `../unified-20261107/`，没有改动。

- `paper.py`：画图工具，规定配色、字号和线宽。
- `stage1.py`、`stage2.py`、`stage3.py`：每个函数画一张图，注释写明数据来源。
- `build_figs.py`：生成 `svg/` 和 `../refined-20261224/*.pdf`。

```bash
python -X utf8 build_figs.py              # 全部
python -X utf8 build_figs.py S2-DP --png out   # 单张，并输出预览
```

依赖 Inkscape、TeX Live（取字体）、Python 的 fontTools 和 PyMuPDF。图中文字已转为轮廓，查看时不需要安装字体。

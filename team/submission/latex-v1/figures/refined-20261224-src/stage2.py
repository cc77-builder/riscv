"""第二阶段的 6 张图。"""
from paper import *


def pipe():
    f = Fig("S2-PIPE", 84, "vdot 在昆明湖 V2 流水线中的位置"); W, H = 24, 7.6
    v, y = 5.6, {}
    for t in ("取指", "译码", "重命名", "派发", "执行", "写回", "提交"): y[t] = v; v += (11.6 if t == "译码" else H) + 2.55
    e = y["执行"]
    f.poly([(W, e), (41, 0.6), (41, 77.4), (W, e + H)], "#F1F5F9", None); f.grp(41, .3, 118.7, 77.4, "panel", "(b) 执行单元", "其余执行单元不变，未画出"); f.text(W / 2, 2.6, "(a) 流水线", c=SUB)
    for t, v in y.items(): f.mod(0, v, W, 11.6 if t == "译码" else H, "orange" if t in ("译码", "执行") else "white", *((t, "识别点积编码") if t == "译码" else (t,)), gap=.8); t != "取指" and f.line((W / 2, v - 2.55), (W / 2, v))
    # VFEX0
    f.grp(45, 7, 111, 43, "white", "VFEX0"); f.text(102.4, 10.6, "vs1、vs2、旧 vd、v0、vl", S, c=SUB, a="start"); k = "blue"
    f.shape([(54, 13.6), (147, 13.6), (152, 18.4), (49, 18.4)], "gray"); f.text(100.5, 16, "操作数分发", S, c=SUB); f.shape([(49, 39.6), (152, 39.6), (147, 44.4), (54, 44.4)], "gray"); f.text(100.5, 42, "结果选择", S, c=SUB)
    f.line((100.5, 9), (100.5, 13.6)); f.line((100.5, 44.4), (100.5, 48.8)); f.text(102.2, 47.1, "128", S, c=SUB, a="start")
    for x, w, t, L in ((49, 41, "整数乘法 VIMac", ("末级加法", "归约网络")), (92.5, 19.5, "整数运算", ("加法",)), (114.5, 19.5, "浮点乘加", ("加法",)), (136.5, 15.5, "置换", ())):
        c = x + w / 2; f.line((c, 18.4), (c, 22)); f.rect(x, 22, w, 14, k); f.text(c, 25.4 if L else 29, t, c=C[k][3]); f.line((c, 36), (c, 39.6)); n = len(L)
        for i, u in enumerate(L): q = (w - 3 - (n - 1) * 2) / n; f.box(x + 1.5 + i * (q + 2), 29, q, 5.4, "orange", (u, S))
    # VFEX2、VFEX4（重做的加法器在 VFEX2 的同名单元中同样生效）
    f.grp(45, 52.6, 43, 23, "white", "VFEX2"); f.grp(91, 52.6, 65, 23, "white", "VFEX4")
    for x, t in ((94.7, "整数除法"), (114.7, "浮点除法")): f.mod(x, 59.6, 17.6, 13.4, k, t)
    f.rect(134.7, 59.6, 17.6, 13.4, "white", dash=".9 .7"); f.lines(143.5, 66.3, [("独立点积", S), ("已移除", S)], gap=.9)
    for x, t in ((47.9, "整数运算"), (67.5, "浮点乘加")): f.rect(x, 59.6, 17.6, 13.4, k); f.text(x + 8.8, 62.8, t, c=C[k][3]); f.box(x + 1.5, 66.2, 14.6, 5.4, "orange", ("加法", S))
    f.legend(81.8, [("blue", "原有单元"), ("orange", "新增或重做"), ("white?", "已移除")], cx=100)
    return f


def dp():
    f = Fig("S2-DP", 140, "复用 VFEX0 乘法阵列的点积数据通路")
    # 流水级
    for y, t in ((8.4, "E0"), (36, "E1"), (74.4, "E2")): f.line((8, y), (160, y), c=MID, dash="1 .9", sw=.2, head=False, chk=False); f.text(0, y, t, S, c=C["purple"][3], a="start")
    for y, t in ((22, "第 0 拍"), (55, "第 1 拍"), (108, "第 2 拍")): f.text(0, y, t, S, c=SUB, a="start")
    for x0, n, hi in ((14, 1, True), (89, 0, False)):
        r = "[127:64]" if hi else "[63:0]"; w = 71; m = x0 + w / 2; f.grp(x0, 11, w, 68, "panel", f"乘法切片 {n}", "高 8 对" if hi else "低 8 对", c=C["blue"][3])
        for i, v in enumerate(("vs2", "vs1")): c = m + (i * 2 - 1) * 12; f.box(c - 12, .3, 24, 5.8, "white", (v + r, S)); f.bus((c, 6.1), (c, 19), n="64", at=.62, side=1)
        f.shape([(m - 30, 19), (m + 30, 19), (m + 24, 28), (m - 24, 28)], "blue"); f.text(m, 23.5, "Booth 编码与部分积压缩", c=C["blue"][3])
        f.bus((m, 28), (m, 33.4), n="6×128", at=.45); f.reg(m - 30, 33.4, 60, 5.2, L=["6 行中间结果"]); f.line((m, 38.6), (m, 42))
        f.shape([(m - 30, 42), (m + 30, 42), (m + 24, 48.6), (m - 24, 48.6)], "blue"); f.text(m, 45.3, "末三级压缩，6→2 行", c=C["blue"][3])
        for i in (-1, 1): f.line((m + i * 15, 48.6), (m + i * 15, 52.2))
        f.rect(m - 32, 52.2, 64, 13.6, "orange"); f.text(m - 30, 55.7, "135 位分段加法", c=C["orange"][3], a="start"); f.text(m + 30, 55.7, "8 段，7 个分界位", S, c=SUB, a="end")
        for i in range(8): f.rect(m - 30 + i * 7.6, 58.8, 6.8, 5, "white", r=0, edge=False); i < 7 and f.rect(m - 30 + i * 7.6 + 6.8, 58.8, .8, 5, "orange", r=0, solid=True, edge=False)
        f.poly([(m - 30, 58.8), (m + 30, 58.8), (m + 30, 63.8), (m - 30, 63.8)], c=C["orange"][1], sw=.2)
        for i in range(8): f.text(m - 30 + i * 7.6 + 3.4, 61.3, "16", S, c=SUB)
        f.bus((m, 65.8), (m, 71.8), n="128", at=.42); f.reg(m - 32, 71.8, 64, 5.2, L=[f"$p_{{{i + 8 * hi}}}$" for i in range(7, -1, -1)])
    a, b = 49.5, 124.5; Y = 84
    f.bus((a, 77), (a, Y), n="128", at=.56, head=False); f.bus((b, 77), (b, Y), n="128", at=.56, head=False); f.line((a, Y), (b, Y), head=False); f.bus((87, Y), (87, Y + 5), n="256", head=False); Y += 5; f.line((87, Y), (34, Y), (34, 95)); f.dot(72, Y)
    # 原有处理
    f.mod(14, 95, 40, 20, "blue", "原有处理", "截断、舍入", "饱和、掩码")
    # 归约网络
    f.grp(60, 92.4, 100, 22.6, "orange"); f.text(158, 96, "归约网络 VDotFold", c=C["orange"][3], a="end"); f.line((72, Y), (72, 99.6)); y, h = 99.6, 11.4; c = y + h / 2
    def cell(x, w, *t): f.rect(x, y, w, h, "white"); f.lines(x + w / 2, c, [(u, S) for u in t], (x, y, x + w, y + h), gap=1)
    cell(63, 18, "高 8 项", "dot8 置零"); cell(85, 13.4, "符号位", "取反"); f.shape([(102.4, y), (122, y + 1.6), (122, y + h - 1.6), (102.4, y + h)], "white"); f.lines(112, c, [("3:2 压缩", S), ("16→2 行", S)], gap=1); f.op(128.4, c, "+", 2.2, "orange"); cell(139, 18, "最高位取反", "符号扩展")
    f.line((81, c), (85, c)); f.line((98.4, c), (102.4, c)); f.line((122, c - 2), (126.4, c - 1)); f.line((122, c + 2), (126.4, c + 1)); f.bus((130.6, c), (139, c), n="20", at=.45)
    # 结果选择
    f.rect(114, 120.4, 26, 5.4, "gray", r=0); f.rect(140, 120.4, 18, 5.4, "teal", r=0); f.text(127, 123.1, "96 位零", S, c=SUB); f.text(149, 123.1, "$S$[31:0]", S, c=C["teal"][3]); f.line((149, 111), (149, 120.4)); f.poly([(148.2, 118.2), (149.8, 116.6)], c=LINE, close=False); f.text(147.3, 117.6, "32", S, c=SUB, a="end")
    f.mux(74, 127, 26, 5.4, "orange"); f.bus((34, 115), (34, 123.1), (81, 123.1), (81, 127), n="128", at=.5); f.bus((114, 123.1), (93, 123.1), (93, 127), n="128", at=.45)
    f.line((58, 129.7), (75.2, 129.7), c=C["purple"][1], dash="1 .8"); f.text(56.6, 129.7, "点积标记", S, c=C["purple"][3], a="end"); f.line((87, 132.4), (87, 136)); f.text(87, 138, "vd[127:0]，经原有写回通路写入向量寄存器堆", S)
    for i, (k, t) in enumerate((("blue", "香山原有逻辑"), ("orange", "新增或重做"), ("gray", "流水线寄存器"))): f.rect(126, 128 + i * 4.3, 5.4, 3, k, r=.3, solid=k == "gray"); f.text(133, 129.5 + i * 4.3, t, S, c=SUB, a="start")
    return f


def unit():
    f = Fig("S2-02", 79.5, "选拔赛版的独立点积单元"); Y = [17 + 5.7 * i for i in range(8)]; b, o, t, p = "blue", "orange", "teal", "purple"; mid = (Y[3] + Y[4]) / 2
    for x, s, u, k in ((9.5, "vs1、vs2", "低 64 位", "white"), (29, "乘法", "8×8 位", b), (46, "P 乘积槽", "8×16 位", b), (130, "R 结果槽", "32 位", t), (151, "输出", "128 位", t)): f.text(x, 2.4, s, c=C[k][3]); f.text(x, 7.2, u, S, c=SUB)
    f.text(77, 2.4, "归约树", c=C[b][3]); [f.text(x, 7.2, u + " 位", S, c=SUB) for x, u in ((66, "17"), (77, "18"), (88, "19"))]
    f.rect(36, 11, 20, 68.2, b, r=.8); f.rect(59, 11, 34, 49, "panel", r=.8); f.rect(121, 11, 18, 68.2, t, r=.8)
    for i, y in enumerate(Y): f.box(1.5, y - 2.15, 16, 4.3, "white", (f"$a_{i}$，$b_{i}$", S)); f.line((17.5, y), (27.1, y)); f.op(29, y, "x"); f.line((30.9, y), (38, y)); f.box(38, y - 2.15, 16, 4.3, "white", (f"$p_{i}$[15:0]", S))
    L1 = [(Y[2 * i] + Y[2 * i + 1]) / 2 for i in range(4)]; L2 = [(L1[0] + L1[1]) / 2, (L1[2] + L1[3]) / 2]; r = 1.9
    def to(x0, y0, x, y): d = math.hypot(x - x0, y - y0); f.line((x0, y0), (x - (x - x0) * r / d, y - (y - y0) * r / d))
    for i, y in enumerate(Y): f.line((54, y), (59.5, y), head=False); to(59.5, y, 66, L1[i // 2])
    for i, y in enumerate(L1): f.op(66, y, "+"); to(66 + r, y, 77, L2[i // 2])
    for i, y in enumerate(L2): f.op(77, y, "+"); to(77 + r, y, 88, mid)
    f.op(88, mid, "+"); f.line((89.9, mid), (95.5, mid)); f.mod(95.5, mid - 5, 15.4, 10, "white", "符号扩展", "19→32", gap=.9); f.line((110.9, mid), (113.6, mid))
    f.shape([(113.6, mid - 4), (117.8, mid - 1.6), (117.8, mid + 11.4), (113.6, mid + 13.8)], o); f.text(115.6, mid + .3, "0", S, c=C[o][3]); f.text(115.6, mid + 9.6, "1", S, c=C[o][3]); f.box(95.5, mid + 6.8, 15.4, 5.6, "white", ("32 位零", S)); f.line((110.9, mid + 9.6), (113.6, mid + 9.6))
    m = mid + 4.9; f.line((117.8, m), (123, m)); f.box(123, m - 3, 14, 6, "white", ("$S$[31:0]", S)); f.line((137, m), (143, m))
    f.rect(143, m - 17, 16.7, 14, "gray", r=0); f.rect(143, m - 3, 16.7, 6, t, r=0); f.text(151.3, m - 10, "96 位零", S, c=SUB); f.text(151.3, m, "$S$[31:0]", S, c=C[t][3])
    y = 67; h = 9; f.rect(0, y, 30, h, p); f.lines(15, y + h / 2, [("ROB 编号、", S), ("目的寄存器、控制", S)], (0, y, 30, y + h), gap=.6)
    for x, w, s in ((38, 16, "控制信息"), (123, 14, "控制"), (143, 16.7, "写使能")): f.box(x, y, w, h, p, (s, S))
    for x0, x1 in ((30, 38), (54, 123), (137, 143)): f.line((x0, y + h / 2), (x1, y + h / 2), c=C[p][1], dash="1 .8")
    f.text(88, y + h / 2 + 2.8, "与数据同步推进", S, c=C[p][3]); f.line((50, y), (50, 63.4), (115.7, 63.4), (115.7, mid + 12.6), c=C[o][1], dash="1 .8"); f.text(80, 65.8, "非法指令标记，结果选零", S, c=C[o][3])
    return f


def encode():
    f = Fig("S2-01", 89, "dot8 指令字段与完整结果布局"); X, W = 11, 148.6; b, o, t, g = "blue", "orange", "teal", "gray"
    f.text(0, 2.4, "(a) 指令编码", c=C[b][3], a="start"); f.text(159.6, 2.4, "例：vdot.vv v10, v9, v8 编码为 0x0294050b", S, c=SUB, a="end"); x = X
    for w, n, v, hi, lo, k in ((27, "funct6", "000000", 31, 26, g), (8, "vm", "1", 25, None, g), (23, "vs2", "源寄存器 2", 24, 20, b), (23, "vs1", "源寄存器 1", 19, 15, b), (16.6, "funct3", "000", 14, 12, g), (23, "vd", "目的寄存器", 11, 7, t), (28, "opcode", "0001011", 6, 0, o)):
        f.rect(x, 11.4, w, 11, k, r=0); f.lines(x + w / 2, 16.9, [(n, T), (v, S)], (x, 11.4, x + w, 22.4), gap=.9)
        if lo is None: f.text(x + w / 2, 8.6, str(hi), S, c=SUB)
        else: f.text(x + .9, 8.6, str(hi), S, c=SUB, a="start"); f.text(x + w - .9, 8.6, str(lo), S, c=SUB, a="end")
        x += w
    f.text(0, 30.4, "(b) 源操作数、运算与结果", c=C[b][3], a="start"); u = W / 16; m = X + W / 2; y = 39.4
    for v, z, a in ((127, X, "start"), (64, m, "end"), (63, m, "start"), (0, X + W, "end")): f.text(z + (.9 if a == "start" else -.9), y - 2.8, str(v), S, c=SUB, a=a)
    for i, (n, e) in enumerate((("vs1", "a"), ("vs2", "b"))): q = y + i * 6.8; f.text(X - 2, q + 3.4, n, a="end"); f.rect(X, q, W / 2, 6.8, g, r=0); f.text(X + W / 4, q + 3.4, "高 64 位不参与运算", S, c=SUB); f.strip(m, q, W / 2, 6.8, 8, b, [f"${e}_{j}$" for j in range(7, -1, -1)])
    f.poly([(m + .3, y + 6.8), (X + W - .3, y + 6.8)], c=SOFT, sw=.3, close=False); q = y + 13.6; r = X + W; f.text(X, q + 8, "$S$ =", 10.5, a="start"); f.text(X + 7.6, q + 8, "Σ", 15, a="start"); f.text(X + 9.8, q + 3.8, "7", S); f.text(X + 9.8, q + 12.4, "$i$ = 0", S); f.text(X + 14, q + 8, "$a_i$ × $b_i$", 10.5, a="start"); f.text(X + 30, q + 8, "$a_i$、$b_i$ 为有符号 INT8", S, c=SUB, a="start")
    for j in range(8): c = m + (j + .5) * u; f.line((c, q), (c, q + 3)); f.op(c, q + 4.9, "x"); f.line((c, q + 6.8), (c, q + 10))
    f.rect(m, q + 10, W / 2, 6.6, t); f.text(m + W / 4, q + 13.3, "8 项求和", c=C[t][3]); c = r - 2 * u; f.line((c, q + 16.6), (c, q + 23)); v = q + 23
    for n, z, a in ((127, X, "start"), (32, r - 4 * u, "end"), (31, r - 4 * u, "start"), (0, r, "end")): f.text(z + (.9 if a == "start" else -.9), v - 2.6, str(n), S, c=SUB, a=a)
    f.text(X - 2, v + 3.4, "vd", a="end"); f.rect(X, v, 12 * u, 6.8, g, r=0); f.text(X + 6 * u, v + 3.4, "96 位写零", S, c=SUB); f.rect(r - 4 * u, v, 4 * u, 6.8, t, r=0); f.text(c, v + 3.4, "$S$（32 位补码）", c=C[t][3])
    f.text(X, v + 11, "例：$S$ = −8 时，vd = 0x00000000_00000000_00000000_FFFFFFF8", S, c=SUB, a="start"); return f


def time():
    f = Fig("S2-TIME", 45, "连续三条独立点积的执行过程"); X, U, h = 20.6, 27, 7.4; x = lambda c: X + c * U; p = [(x(0) - 5, 13), (x(0), 13)]
    for c in range(6): f.line((x(c), 5), (x(c), 44.6), c=SOFT, sw=.2, head=False, chk=False); f.text(x(c), 2.2, f"E{c}", S, c=C["purple"][3]); p += [(x(c), 9.6), (x(c) + (U / 2 if c < 5 else 1.6), 9.6)] + ([(x(c) + U / 2, 13), (x(c + 1), 13)] if c < 5 else [])
    for c in range(5): f.text(x(c + .5), 6, f"第 {c} 拍", S, c=SUB)
    f.poly(p, c=C["purple"][1], sw=.28, close=False); f.text(X - 8, 11.3, "时钟", a="end")
    for k in range(3):
        y = 17 + k * 9.8; f.text(X - 8, y + h / 2, f"点积 {k}", a="end")
        for c, (t, q) in enumerate((("乘法与压缩", "blue"), ("压缩与加法", "orange"), ("归约与输出", "orange"))): f.rect(x(k + c), y, U, h, q, r=0); f.text(x(k + c + .5), y + h / 2, t)
        for c in (1, 2): f.rect(x(k + c) - .7, y, 1.4, h, "gray", r=0, solid=True)
    return f


ALL = [pipe, encode, dp, time, unit]

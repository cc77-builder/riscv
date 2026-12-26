"""第三阶段的 5 张图。图表数值来自 flow/results/。"""
from paper import *


def cosim():
    """来源：stage3 3.2.1 节。香山每提交一组指令，DiffTest 让 NEMU 依次执行这一组，再比较两端状态。"""
    f = Fig("S3-01", 92, "RTL 与独立参考模型的协同仿真"); b, t, p = "blue", "teal", "purple"; W = 63; R = 97; Y = [30.6 + i * 8.2 for i in range(5)]
    f.mod(57, .3, 46, 7.6, "white", "同一程序与启动文件"); f.line((57, 4.1), (31.5, 4.1), (31.5, 13)); f.line((103, 4.1), (128.5, 4.1), (128.5, 13))
    f.grp(.2, 13, W, 58, "panel", "香山整核（DUT）", c=C[b][3]); f.grp(R - .2, 13, W, 58, "panel"); f.text(157.4, 16.6, "NEMU（参考模型）", c=C[t][3], a="end"); f.grp(69, 13, 22, 58, p); f.text(80, 16.6, "DiffTest", c=C[p][3])
    # 执行过程
    for x, k, L in ((2.6, b, ("译码", "执行（VFEX0）", "写回", "ROB 提交")), (132.4, t, ("取指", "译码", "执行（C 循环）", "更新状态"))):
        n = len(L); h = 8; g = (47.4 - n * h) / (n - 1)
        for i, s in enumerate(L): y = 20.6 + i * (h + g); f.box(x, y, 25, h, k if "执行" in s else "white", (s, T if len(s) < 7 else S)); i and f.line((x + 12.5, y - g), (x + 12.5, y))
    # 架构状态
    for x in (34.4, 98.2): f.text(x + 13.7, 22.4, "提交一组指令" if x < 80 else "依次执行这一组", S, c=C[p][3])
    f.line((61.8, 22.4), (98.2, 22.4), c=C[p][1], dash="1 .8")
    for y, s in zip(Y, ("PC", "通用寄存器", "128 位向量寄存器", "向量配置", "异常状态")):
        for x, k in ((34.4, b), (98.2, t)): f.box(x, y - 3.1, 27.4, 6.2, k, (s, S), r=0)
        f.line((61.8, y), (78.1, y)); f.line((98.2, y), (81.9, y)); f.op(80, y, "=", k=p)
    v = Y[4]
    for x0, x1, x2 in ((27.6, 30.6, 34.4), (132.4, 129.4, 125.6)): f.line((x0, v), (x1, v), (x1, Y[0]), (x2, Y[0])); [f.line((x1, y), (x2, y)) for y in Y[1:]]; [f.dot(x1, y, .4) for y in Y[1:]]
    f.line((80, 71), (80, 78)); f.mod(43, 78, 74, 13, "white", "比较结果", "一致则继续，不一致则停机并报告首次差异"); return f


def nemu():
    """来源：stage3 3.2.2 节与 NEMU 补丁。"""
    f = Fig("S3-02", 62, "参考模型执行 dot8 的流程"); b, o, t = "blue", "orange", "teal"; m = 31
    for x, w, s in ((.2, 43, "译码"), (51, 47, "检查"), (105.8, 54, "执行")): f.grp(x, .3, w, 61.4, "panel", s, c=C[t][3])
    f.box(6.7, 8, 30, 8, "white", "32 位指令字"); f.line((21.7, 16), (21.7, m - 8)); f.dia(21.7, m, 37, 16, "white", "编码匹配？"); f.line((21.7, m + 8), (21.7, 48)); f.text(23.4, 43.4, "否", S, c=SUB, a="start"); f.box(6.7, 48, 30, 9, "white", "其他指令译码")
    f.line((40.2, m), (56, m)); f.text(47.2, m - 2.7, "是", S, c=SUB); f.lines(74.5, 13.4, [(s, S) for s in ("向量功能已启用", "SEW = 8，LMUL = 1", "VL = 8，vstart = 0")], gap=1.2); f.dia(74.5, m, 37, 16, "white", "状态合法？")
    f.line((74.5, m + 8), (74.5, 48), c=C[o][1]); f.text(76.2, 43.4, "否", S, c=C[o][3], a="start"); f.mod(57.5, 47.4 + .6, 34, 10.6, o, "非法指令异常", "不写 vd", gap=.7)
    x, w = 109.2, 47.2; c = x + w / 2; f.line((93, m), (102, m), (102, 13.7), (x, 13.7)); f.text(102, m + 2.9, "是", S, c=SUB)
    for y, h, s in ((7.4, 12.6, "先保存源操作数"), (23.8, 12.6, "$i$ 从 0 到 7 逐项累加"), (40.2, 19.4, "写回 vd 的全部 128 位")):
        f.rect(x, y, w, h, "white"); f.text(c, y + 3.6, s, S, c=SUB); y > 8 and f.line((c, y - 3.8), (c, y))
    f.text(c, 16.4, "$a$ = vs1[63:0]，$b$ = vs2[63:0]", S); f.text(c, 32.7, "$S$ = $S$ + $a_i$ × $b_i$"); z = x + 2.4
    for n, q, a in ((127, z, "start"), (32, z + 27, "end"), (31, z + 27, "start"), (0, z + 42.4, "end")): f.text(q + (.7 if a == "start" else -.7), 49, str(n), S, c=SUB, a=a)
    f.rect(z, 51.2, 27, 6.2, "gray", r=0); f.text(z + 13.5, 54.3, "写零", S, c=SUB); f.rect(z + 27, 51.2, 15.4, 6.2, t, r=0); f.text(z + 34.7, 54.3, "$S$", c=C[t][3]); return f


def window():
    """来源：观察器记录 sample_ticks [36710, 36744, 36815, 36849]，t0 = 36679；其余事件见旧图 s3_04.py。被测的 5 条指令依次为 li、vdot、addi、addi、bnez（kernels.S 的 t13_kernel_0）。"""
    f = Fig("S3-04", 66, "计数器读取与计时窗口的对应关系"); X, U = 24, 131 / 206; x = lambda t: X + t * U; b, o, t, p = "blue", "orange", "teal", "purple"; L = (23, 33, 43); Z = 49.6
    f.rect(x(65), 11.4, 71 * U, Z - 11.4, t, r=0, edge=False)
    for y, n in zip(L, ("进入 ROB", "读取计数器", "退休")): f.text(0, y, n, a="start"); f.line((X - 2, y), (158, y), c=SOFT, sw=.24, head=False, chk=False)
    f.line((X - 2, Z), (158.5, Z), c=MID)
    for a in (0, 17, 51, 85, 122, 156, 190, 206): f.line((x(a), Z - 1), (x(a), Z), c=MID, head=False, chk=False); f.text(x(a), Z + 2.8, str(a), S, c=SUB)
    for a in (17, 51, 85, 122, 156, 190): f.rect(x(a) - .55, L[2] - 2.4, 1.1, 4.8, "gray", r=.2, solid=True)
    for a, k, n in ((28, p, "instret"), (62, t, "cycle"), (133, t, "cycle"), (167, p, "instret")):
        q = [(x(a + 3 * i), L[i]) for i in range(3)]; f.poly(q, c=C[k][1], sw=.3, close=False)
        for i, (u, v) in enumerate(q): f.circ(u, v, .95, k, solid=i == 1, sw=.3); s = 1 if a > 100 and i else -1; f.text(u + s * 1.9, v - 2.5, str(a + 3 * i), S, c=C[k][3], a="end" if s < 0 else "start")
    for a, b_, y, k, s in ((31, 170, 4.6, p, "instret 差 = 12"), (65, 136, 11.4, t, "cycle 差 = 136 − 65 = 71")):
        for u in (a, b_): f.line((x(u), y), (x(u), L[1] - 1), c=C[k][1], sw=.2, dash="1 .8", head=False, chk=False)
        f.line((x(a), y), (x(b_), y), c=C[k][3], tail=True); f.text((x(a) + x(b_)) / 2, y - 2.6, s, c=C[k][3])
    f.rect(x(101) - .9, L[2] - .85, 1.8, 1.7, "white", r=.2)   # li 在第 101 周期退休，其余 4 条同在第 105 周期
    for i in range(4): f.rect(x(105) - .9, L[2] - 3.93 + i * 2.05, 1.8, 1.7, "white" if i else o, r=.2, solid=i == 0)
    f.text(x(103.5), L[2] - 6.6, "被测 5 条指令", S); f.text((X + 158) / 2, Z + 7.6, "相对开始时刻的周期", S, c=SUB); q = 14; y = 63.4
    for w, s, d in ((1.1, "fence", lambda q: f.rect(q, y - 1.9, 1.1, 3.8, "gray", r=.2, solid=True)), (1.9, "读计数器指令，实心为采样时刻", lambda q: f.circ(q + .9, y, .95, p, solid=True, sw=.3)), (1.8, "点积", lambda q: f.rect(q, y - 1.5, 1.8, 3, o, r=.2, solid=True)), (1.8, "其他被测指令", lambda q: f.rect(q, y - 1.5, 1.8, 3, "white", r=.2))): d(q); f.text(q + w + 1.6, y, s, S, c=SUB, a="start"); q += w + 9 + width(s, S)
    return f


def micro():
    """来源：表 tab:3-micro-results。"""
    f = Fig("S3-05", 68, "四类微基准的归一化性能与周期数"); X, W, Y0, P, h = 35, 88, 14, 11, 6; g, t = "blue", "mint"; x = lambda v: X + v / 100 * W; B = Y0 + 4 * P - 1.6
    f.legend(2, [("mint*", "dot8 平均周期"), ("blue", "标准 RVV 平均周期 = 100%")], cx=X + W / 2)
    for v in (0, 25, 50, 75, 100): f.line((x(v), 9.6), (x(v), B), c=SOFT, sw=.2, head=False, chk=False); f.text(x(v), B + 2.8, f"{v}%", S, c=SUB)
    f.text(X + W / 2, B + 8, "相对标准 RVV 的周期数，越短越好", S, c=SUB); f.text(133.6, 7.2, "RVV 周期", S, c=SUB); f.text(151.4, 7.2, "加速比", S, c=SUB); f.poly([(125.6, 9.6), (159.6, 9.6)], c=MID, close=False)
    for i, (n, s, v, r) in enumerate((("单次", "1 次", 71, 85.25), ("依赖链", "256 次", 1857, 5440.5), ("独立批量", "128 次", 221, 678), ("数据流", "64 次", 1127.5, 1133))):
        y = Y0 + i * P; c = y + h / 2; z = lambda q: f"{q:,.2f}".rstrip("0").rstrip("."); f.text(0, c, n, a="start"); f.text(X - 2.4, c, s, S, c=SUB, a="end"); f.rect(X, y, W, h, g, r=0); f.rect(X, y, W * v / r, h, t, r=0, solid=True); f.text(X + 2, c, z(v), S, a="start")
        f.text(x(100 * v / r) - 1.6, c, f"{100 * v / r:.2f}%", S, a="end") if v / r > .5 else f.text(x(100 * v / r) + 1.6, c, f"{100 * v / r:.2f}%", S, a="start"); f.text(140, c, z(r), S, c=SUB, a="end"); f.text(151.4, c, f"{r / v:.3f}×", c=C[t][3])
    f.poly([(125.6, B), (159.6, B)], c=MID, close=False); return f


def gemv():
    """来源：表 tab:3-gemv。"""
    f = Fig("S3-GEMV", 65, "真实权重矩阵上相对最快 RVV 的性能"); W, Y0, P, h = 56, 9.8, 6.9, 4.9; B = Y0 + 6 * P + 3.4; U = W / 1.6
    L = (("RVV", "逐段归约", "gray"), ("RVV", "两段合并", "gray"), ("RVV", "同布局", "gray"), ("dot8", "选拔赛版", "teal"), ("dot8", "优化后", "teal"), ("dot16", "优化后", "orange")); ys = [Y0 + i * P + 1.7 * ((i > 2) + (i > 4)) for i in range(6)]
    for y, (a, b, k) in zip(ys, L): f.text(28.2, y + h / 2, b, S, c=SUB, a="end")
    for i, j, s in ((0, 2, "RVV"), (3, 4, "dot8"), (5, 5, "dot16")): f.text(0, (ys[i] + ys[j] + h) / 2, s, a="start"); i < j and f.poly([(11, ys[i] + .4), (11, ys[j] + h - .4)], c=MID, close=False)
    for X, t, V in ((31, "(a) 每行 288 列", (.707, 1, .988, .814, .885, 1.464)), (99, "(b) 每行 768 列", (.717, .992, 1, .799, .876, 1.44))):
        f.text(X + .75 * U, 2.4, t, c=C["blue"][3])
        for v in (0, .5, 1, 1.5): f.line((X + v * U, 7), (X + v * U, B), c=MID if v == 1 else SOFT, sw=.2, dash="1 .8" if v == 1 else None, head=False, chk=False); f.text(X + v * U, B + 2.8, f"{v:.1f}×", S, c=SUB)
        for y, (a, b, k), v in zip(ys, L, V): f.rect(X, y, v * U, h, k, r=0, solid=True); f.text(X + v * U - 1.4, y + h / 2, f"{v:.3f}", S, a="end")
    f.text(90, B + 8, "相对最快标准 RVV 的速度，越长越快", S, c=SUB); return f


ALL = [cosim, nemu, window, micro, gemv]

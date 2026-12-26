"""第一阶段的 4 张图。"""
from paper import *


def env():
    f = Fig("S1-01", 101, "开发环境与软硬件协同验证框架"); X = (4, 56, 108); W = 48; b, t, p = "blue", "teal", "purple"; cx = [x + W / 2 for x in X]
    f.grp(0, .3, 160, 41.4, "panel", "(a) 编译", "WSL2，Ubuntu 22.04"); f.grp(0, 48, 160, 52.7, "panel", "(b) 运行")
    for i, (s, u, tool, d, e, k) in enumerate((("香山源码", "Chisel", ("Mill、firtool", "Verilator"), "整核仿真程序", "EMU", b), ("测试程序", "hello、vadd", ("RISC-V GCC", "nexus-am"), "程序镜像", "BIN", "white"), ("NEMU 源码", "C", ("GCC",), "参考动态库", "SO", t))):
        c = cx[i]; f.mod(X[i], 7.4, W, 10, "white", s, u, gap=.7); f.line((c, 17.4), (c, 28.4)); [f.text(c + 2, 22.9 + (j - (len(tool) - 1) / 2) * 3.9, q, S, c=SUB, a="start") for j, q in enumerate(tool)]
        f.mod(X[i], 28.4, W, 10, k, d, e, gap=.7); f.line((c, 38.4), (c, 55.4))
    f.mod(X[0], 55.4, W, 11.4, b, "香山整核（DUT）", "单核，VLEN = 128"); f.mod(X[2], 55.4, W, 11.4, t, "NEMU（参考模型）", "独立的指令语义实现"); f.mod(61, 55.4, 38, 11.4, "white", "共同输入", "启动文件、程序镜像")
    f.line((61, 61.1), (52, 61.1)); f.line((99, 61.1), (108, 61.1)); f.mod(56, 73.4, W, 11.4, p, "DiffTest", "比较架构状态")
    f.line((28, 66.8), (28, 79.1), (56, 79.1)); f.text(42, 76.6, "提交状态", S, c=SUB); f.line((104, 76), (124, 76), (124, 66.8), c=C[p][1], dash="1 .8"); f.text(114, 73.6, "推进", S, c=C[p][3]); f.line((140, 66.8), (140, 82), (104, 82)); f.text(122, 84.6, "对应状态", S, c=SUB)
    f.line((80, 84.8), (80, 90.6)); f.line((14, 66.8), (14, 94.1), (48, 94.1)); f.text(31, 91.6, "串口、波形", S, c=SUB); f.box(48, 90.6, 64, 7, "white", ("日志、波形、退出状态、文件校验值", S)); return f


def flow():
    f = Fig("S1-02", 64, "环境部署与验证执行流程"); b, o, t, p = "blue", "orange", "teal", "purple"; Y = (8, 18.6, 29.2); h = 7.8; m = Y[1] + h / 2
    f.grp(.2, .3, 31, 40.6, "panel", "环境准备", c=C[b][3]); f.grp(41, .3, 34, 40.6, "panel", "按序构建", c=C[b][3])
    for i, (y, s) in enumerate(zip(Y, ("配置 WSL2", "锁定仓库版本", "检查工具链"))): f.box(3, y, 25.4, h, "white", s); i and f.line((15.7, y - 2.8), (15.7, y))
    for i, (y, s, k) in enumerate(zip(Y, ("NEMU 参考库", "香山 EMU", "hello、vadd"), (t, b, "white"))): f.box(45, y, 26.4, h, k, s); i and f.line((58.2, y - 2.8), (58.2, y)); f.line((71.4, y + h / 2), (79.5, y + h / 2), head=False)
    f.line((79.5, Y[0] + h / 2), (79.5, Y[2] + h / 2), head=False); f.dot(79.5, m, .45); f.line((31.2, m), (41, m)); f.line((79.5, m), (85, m)); f.mod(85, m - 8, 24, 16, p, "DiffTest", "状态比较"); f.line((109, m), (113.5, m)); f.dia(125.5, m, 24, 16, "white", "通过？"); f.line((137.5, m), (143.6, m)); f.text(140.2, m - 2.8, "是", S, c=SUB)
    f.rect(143.6, m - 13, 16.2, 26, "white"); f.text(151.7, m - 9, "归档", T); f.poly([(145.6, m - 5.6), (157.8, m - 5.6)], c=SOFT, close=False); [f.text(151.7, m - 2 + i * 5, s, S, c=SUB) for i, s in enumerate(("日志", "波形", "校验值"))]
    for x, w, s, d, u, y0 in ((.2, 31, "核对路径与依赖", 9, 22.4, 40.9), (41, 34, "查看构建日志", 51, 65, 40.9), (85, 52.5, "定位首次差异", 125.5, 97, m + 8)):
        f.box(x, 55, w, 8.6, o, (s, T)); f.line((d, y0), (d, 55), c=C[o][1], dash="1 .8"); f.line((u, 55), (u, y0), c=C[o][1], dash="1 .8"); f.text(d - 1.4, 48, "失败", S, c=C[o][3], a="end"); f.text(u + 1.4, 48, "修正", S, c=C[o][3], a="start")
    return f


def boot():
    f = Fig("S1-07", 97, "共用启动代码与修复结果"); X, U = 17, 11.9; b, o, t, g = "blue", "orange", "teal", "gray"
    f.text(0, 2.4, "(a) 共用的启动代码", c=C[b][3], a="start"); f.text(159.8, 2.4, "boot-flash.bin，12 字节，小端存放", S, c=SUB, a="end"); f.text(X - 2, 13.4, "字节", S, c=SUB, a="end"); f.text(X - 2, 26.4, "指令", S, c=SUB, a="end"); f.text(X - 2, 33.8, "效果", S, c=SUB, a="end")
    for i, h in enumerate("9b 02 10 00 93 92 f2 01 67 80 02 00".split()): f.rect(X + i * U, 10, U, 6.8, b if i // 4 % 2 == 0 else "white", r=0); f.text(X + (i + .5) * U, 13.4, h)
    for i in range(3):
        x = X + i * 4 * U; c = x + 2 * U; f.text(x + .8, 7.6, str(4 * i), S, c=SUB, a="start"); f.text(x + 4 * U - .8, 7.6, str(4 * i + 3), S, c=SUB, a="end"); f.poly([(x + 1, 17.8), (x + 1, 19), (x + 4 * U - 1, 19), (x + 4 * U - 1, 17.8)], c=MID, close=False); f.line((c, 19), (c, 22.6))
        f.rect(x + 1, 22.6, 4 * U - 2, 14.8, "white"); f.text(c, 26.4, ("addiw t0, zero, 1", "slli t0, t0, 31", "jr t0")[i]); f.text(c, 33.8, ("t0 = 1", "t0 = 0x80000000", "跳转到 0x80000000")[i], S, c=SUB); f.poly([(x + 3, 30), (x + 4 * U - 3, 30)], c=SOFT, close=False)
    for x0, k, n, L in ((0, o, "(b) 修正前：各用默认启动代码", (3, 6)), (81.5, t, "(c) 修正后：加载同一启动文件", (3, 3))):
        f.grp(x0 + .1, 43, 78.3, 53.7, k, n); u = 5.9; z = x0 + 27.4
        for r, (d, m) in enumerate(zip(("香山", "NEMU"), L)):
            y = 52 + r * 19; f.box(x0 + 3, y, 19, 7, "white", d); f.line((x0 + 22, y + 3.5), (z, y + 3.5)); [f.box(z + i * u, y, u, 7, "white", (str(i + 1), S), r=0) for i in range(m) if i != 1]; f.text(x0 + 75.6, y + 3.5, f"共 {m} 条", S, c=SUB, a="end")
        c = z + 1.5 * u; f.rect(z + u, 52, u, 7, k, r=0, solid=True); f.text(c, 55.5, "2", S); f.rect(z + u, 71, u, 7, k, r=0, solid=True); f.text(c, 74.5, "2", S); f.line((c, 59), (c, 62.9)); f.line((c, 71), (c, 67.1)); f.op(c, 65, "!" if k == o else "=", 2.1, k)
        f.text(c + 4, 65, "提交第 2 条后 t0 不一致" if k == o else "两端 t0 一致", S, c=C[k][3], a="start")
        f.poly([(x0 + 3, 82.4), (x0 + 75.4, 82.4)], c=C[k][1], sw=.18, close=False); f.lines(x0 + 39.2, 89.4, [("首次差异位于 PC 0x10000004", S), ("instrCnt = 2，仍在执行启动代码", S)] if k == o else [("hello 与三类 vadd 正常结束", S), ("24 个元素一致，GOOD TRAP，退出码 0", S)], gap=1.6)
    return f


def vadd():
    f = Fig("S1-06", 60, "vadd 输入、输出与提交事件时间线"); X, U = 30, 17.9; x = lambda c: X + c * U; b, t, p = "blue", "teal", "purple"
    mk = {t: lambda a, y: f.circ(a, y, 1.35, t, solid=True), b: lambda a, y: f.shape([(a - 1.7, y), (a, y - 1.7), (a + 1.7, y), (a, y + 1.7)], b, solid=True), p: lambda a, y: f.rect(a - 1.25, y - 1.25, 2.5, 2.5, p, r=0, solid=True)}
    for c in range(7): f.line((x(c), 10), (x(c), 49), c=SOFT, sw=.2, head=False, chk=False); f.text(x(c), 51.4, str(c), S, c=SUB)
    f.line((x(0) - 3, 49), (x(6) + 7, 49), c=MID); f.text(x(6) + 8.4, 49, "相对周期", S, c=SUB, a="start")
    for a, c, s in ((0, 1, "1 拍执行"), (1, 6, "5 拍后在提交接口看到")): f.line((x(a) + .3, 6.6), (x(c) - .3, 6.6), c=MID, tail=True); f.text((x(a) + x(c)) / 2, 3.6, s, S)
    for i, (n, v) in enumerate((("正数", (19625, 19626, 19631)), ("负数", (25460, 25461, 25466)), ("边界", (33009, 33010, 33015)))):
        y = 14.4 + i * 12.4; f.text(3, y, n, a="start"); f.line((x(0), y), (x(6), y), c=C[b][1], sw=.3, head=False, chk=False)
        for c, k, w in zip((0, 1, 6), (t, b, p), v): mk[k](x(c), y); f.blank(x(c) - 5, y + 2.7, 10, 3.5); f.text(x(c), y + 4.4, str(w), S, c=SUB)
        i and f.line((0, y - 4.8), (160, y - 4.8), c=SOFT, sw=.18, head=False, chk=False)
    q = x(3) - 43.5
    for k, s in ((t, "执行输入"), (b, "结果输出"), (p, "提交接口")): mk[k](q, 57.8); f.text(q + 3, 57.8, s, S, c=SUB, a="start"); q += 32
    return f


ALL = [env, flow, boot, vadd]

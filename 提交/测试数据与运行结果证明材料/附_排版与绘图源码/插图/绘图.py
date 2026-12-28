"""生成证明材料的插图：python -X utf8 绘图.py [--png 目录]

图中的数字全部从 9_逐项数据表/ 与 3_波形/ 读取，不在脚本里手工填写。
依赖 fontTools、Inkscape、PyMuPDF 和 TeX Live 自带字体；只在需要重画时才用，核对材料不需要。"""
import argparse, collections, csv, shutil, subprocess, sys, tempfile
from pathlib import Path
from statistics import mean
from paper import Fig, C, INK, SUB, LINE, MID, SOFT, S, T, PT, width

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA, WAVE = ROOT / "9_逐项数据表", ROOT / "3_波形"


def table(name):
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


CYC = {r["指标"]: float(r["正式测量"]) for r in table("周期逐项核对.csv")}
num = lambda v, d=2: f"{v:,.{d}f}".rstrip("0").rstrip(".") if d else f"{v:,.0f}"


def flow():
    """证据的形成过程。"""
    f = Fig("flow", 52, "测试数据的产生过程")
    f.grp(38, 0, 74, 52, "panel", "同一个测试程序，同时执行", c=SUB)
    f.box(0, 21.5, 27, 13, "white", "测试程序", "指令与输入数据")
    f.mod(43, 7, 40, 15.5, "blue", "香山处理器核", "RTL 逐周期仿真", "点积由硬件电路完成")
    f.mod(43, 33.5, 40, 15.5, "teal", "参考模型 NEMU", "逐条解释执行", "点积由 C 语言循环完成")
    f.mod(91, 21, 17, 14, "purple", "DiffTest", "比较寄存器", "与异常状态")
    f.line((27, 28), (33, 28), (33, 14.7), (43, 14.7)); f.line((33, 28), (33, 41.2), (43, 41.2)); f.dot(33, 28)
    f.line((83, 16.5), (99.5, 16.5), (99.5, 21)); f.line((83, 41.2), (99.5, 41.2), (99.5, 35))
    f.mod(121, 5.5, 39, 15.5, "blue", "周期计数器读数", "测试程序在计算前后", "各读一次，相减")
    f.mod(121, 30.5, 39, 20, "purple", "通过或终止", "一致：继续执行到结束", "不一致：立即终止，", "并报告出错的指令")
    f.line((83, 11.5), (121, 11.5)); f.line((108, 28), (114.5, 28), (114.5, 40.5), (121, 40.5))
    f.text(140.5, 2.2, "性能结论的依据", S, c=SUB); f.text(140.5, 27, "功能结论的依据", S, c=SUB)
    return f


def read_vcd(name, unit):
    """返回 {信号名: [(周期, 值)]}。重名信号按上级模块区分。"""
    names, scope, hist, t = {}, [], collections.defaultdict(list), 0
    for line in open(WAVE / name, encoding="utf8"):
        p = line.split()
        if line.startswith("$scope"): scope.append(p[2])
        elif line.startswith("$upscope"): scope.pop()
        elif line.startswith("$var"): names[p[3]] = (scope[-1] + "/" if p[4] == "fullProducts" else "") + p[4]
        elif line.startswith("#"): t = int(line[1:]) / unit
        elif line[:1] == "b": hist[names[p[1]]].append((t, int(p[0][1:], 2)))
        elif line[:1] in "01" and line.strip(): hist[names[line.strip()[1:]]].append((t, int(line[0])))
    return hist


def at(h, c):
    v = None
    for t, x in h:
        if t > c: break
        v = x
    return v


def wave(name, title, vcd, unit, start, n, rows, marks, note):
    """数字波形：每格一个时钟周期。rows 为 (组, 标签, 信号, 类型, 写数值的周期与文字)。"""
    X, CW, RH, Y0 = 42.0, (160 - 42.0) / n, 6.1, 10.5
    h = read_vcd(vcd, unit); f = Fig(name, Y0 + RH * len(rows) + 7.2, title); bottom = Y0 + RH * len(rows)
    for i in range(n + 1): f.poly([(X + i * CW, Y0 - 1.5), (X + i * CW, bottom)], c=SOFT, sw=.18, close=False)
    for c, lab, k in marks:
        x = X + (c - start) * CW; f.rect(x, Y0 - 1.5, CW, bottom - Y0 + 1.5, k, r=0, edge=False)
        f.text(x + CW / 2, 2.2, lab, S, c=C[k][3])
    for i in range(n):
        if (start + i) in [m[0] for m in marks]: f.text(X + (i + .5) * CW, 6.6, f"{start + i:,}", S, c=INK)
    for j, (lab, sig, kind, vals) in enumerate(rows):
        y = Y0 + j * RH; hi, lo = y + 1.0, y + RH - 1.0; f.text(X - 2.5, y + RH / 2, lab, S, c=INK, a="end")
        v = [at(h[sig], start + i) for i in range(n)]
        if kind == "bit":
            pts = []
            for i, b in enumerate(v): pts += [(X + i * CW, hi if b else lo), (X + (i + 1) * CW, hi if b else lo)]
            f.poly(pts, c=C["blue"][3], sw=.36, close=False)
        else:
            i = 0
            while i < n:
                k = i
                while k + 1 < n and v[k + 1] == v[i]: k += 1
                a, b, s = X + i * CW, X + (k + 1) * CW, .7
                show = next((t for c, t in vals if i <= c - start <= k), None)
                f.poly([(a + s, hi), (b - s, hi), (b, (hi + lo) / 2), (b - s, lo), (a + s, lo), (a, (hi + lo) / 2)], C["teal"][0] if show else "#F4F6F8", C["teal"][1] if show else "#C9D3DC", .24)
                if show:
                    got = show(v[i]) if callable(show) else show; w = width(got, S)
                    if w < b - a - 1.6: f.text((a + b) / 2, y + RH / 2, got, S)
                    else: f.warn.append(f"波形数值放不下 {got} {w:.1f}>{b - a:.1f}")
                i = k + 1
    f.text(X + n * CW / 2, bottom + 4.8, note, S, c=SUB)
    return f


def low(bytes_): return lambda v: "{" + ", ".join(str(((v >> 8 * i) & 255)) for i in range(bytes_)) + "}"


def vadd():
    s = 20027
    return wave("vadd", "vadd.vv 的整核波形（正数用例）", "vadd.vcd", 10, s, 9, [
        ("输入有效", "in_valid", "bit", []), ("输出有效", "out_valid", "bit", []),
        ("结果的低 64 位", "result", "bus", [(20029, lambda v: f"{v & (1 << 64) - 1:016X}")]),
        ("提交有效", "commit_valid", "bit", []),
        ("提交的机器字", "commit_instr", "bus", [(20034, lambda v: f"{v:08X}")])],
        [(20028, "输入", "blue"), (20029, "结果", "teal"), (20034, "提交", "purple")], "时钟周期，每格 1 个周期")


def dot(n, s, i, o, c):
    pick = lambda f: (lambda v: f(v))
    return wave(f"dot{n}", f"dot{n} 的整核波形（正数用例）", f"basic-dot{n}.vcd", 1, s, c - s + 2, [
        ("输入有效", "io_in_valid", "bit", []),
        ("低 8 个乘积之和", "vimacs_0/fullProducts", "bus", [(o, lambda v: str(sum(sg(v >> 16 * j) for j in range(8))))]),
        ("高 8 个乘积之和", "vimacs_1/fullProducts", "bus", [(o, lambda v: f"{sum(sg(v >> 16 * j) for j in range(8)):,}")]),
        ("输出有效", "io_out_valid", "bit", []),
        ("点积结果", "io_out_bits_res_data", "bus", [(o, lambda v: f"{v:,}")]),
        ("提交有效", "io_valid", "bit", []),
        ("提交的机器字", "io_instr", "bus", [(c, lambda v: f"{v:08X}")])],
        [(i, "输入", "blue"), (o, "结果", "teal"), (c, "提交", "purple")], "时钟周期，每格 1 个周期")


def sg(x): x &= 65535; return x - 65536 if x > 32767 else x


def micro():
    """四项微基准：版式与技术报告图 3-7 一致。"""
    f = Fig("micro", 66, "四项微基准的相对周期"); X, W, Y0, P, h = 37, 84, 13.5, 11, 6; g, t = "gray", "teal"; x = lambda v: X + v / 100 * W; B = Y0 + 4 * P - 1.6
    f.legend(2, [("teal*", "dot8"), ("gray*", "标准 RVV = 100%")], cx=X + W / 2)
    for v in (0, 25, 50, 75, 100): f.line((x(v), 9.6), (x(v), B), c=SOFT, sw=.2, head=False, chk=False); f.text(x(v), B + 2.8, f"{v}%", S, c=SUB)
    f.text(X + W / 2, B + 8, "完成相同计算所用的周期，越短越快", S, c=SUB); f.text(134.5, 7, "加速比", S, c=SUB, a="end"); f.text(160, 7, "考察内容", S, c=SUB, a="end"); f.poly([(123.5, 9.6), (160, 9.6)], c=MID, close=False)
    for i, (n, s, k, why) in enumerate((("单次点积", "1 次", "single", "单次开销"), ("依赖链", "256 次", "chain", "结果延迟"), ("独立批量", "128 次", "batch", "连续执行"), ("数据流", "64 次", "stream", "含加载存储"))):
        v, r = CYC[f"final/micro/{k}/vdot"], CYC[f"final/micro/{k}/rvv"]
        y = Y0 + i * P; c = y + h / 2; f.text(0, c, n, a="start"); f.text(X - 2.4, c, s, S, c=SUB, a="end"); f.rect(X, y, W, h, g, r=0, solid=True, edge=False); f.rect(X, y, W * v / r, h, t, r=0, solid=True, edge=False)
        f.text(X + 2, c, num(v), S, a="start"); f.text(X + W - 1.6, c, num(r), S, a="end") if v / r < .5 else None
        if v / r > .5: f.text(x(100 * v / r) - 1.6, c, f"{100 * v / r:.1f}%", S, a="end")
        else: f.text(x(100 * v / r) + 1.6, c, f"{100 * v / r:.1f}%", S, a="start")
        f.text(134.5, c, f"{r / v:.{2 if r / v > 1.01 else 3}f}×", T, True, c=C[t][3], a="end"); f.text(160, c, why, S, c=SUB, a="end")
    f.poly([(123.5, B), (160, B)], c=MID, close=False); return f


def matrix():
    """矩阵乘向量：每组以该测试中最快的标准 RVV 为 1。"""
    f = Fig("matrix", 50, "三种矩阵上相对最快标准 RVV 的速度"); Y0, P, h, U = 10.5, 7, 5, 16.5; k = "final/kernels/"; B = Y0 + 4 * P - .6
    L = [("标准 RVV（最快）", "gray"), ("dot8，选拔赛版软件", "mint"), ("dot8，优化后的软件", "teal"), ("dot16", "orange")]
    for i, (n, _) in enumerate(L): f.text(34, Y0 + i * P + h / 2, n, S, a="end")
    for X, t, rvv, rest in ((36.5, "(a) 8 行 × 32 列", ["c8/rvv"], ["c8/dot8", "c8/offset", "c8/dot16"]), (79, "(b) 288 行 × 288 列", ["gemv/fr288", "gemv/pq288", "gemv/rvv288"], ["gemv/ta288", "gemv/stock8288", "gemv/packed288"]),
                            (121.5, "(c) 288 行 × 768 列", ["gemv/fr768", "gemv/pq768", "gemv/rvv768"], ["gemv/ta768", "gemv/stock8768", "gemv/packed768"])):
        base = min(CYC[k + r] for r in rvv); f.text(X + U, 2.4, t, S, c=C["blue"][3])
        for v in (0, 1, 2): f.line((X + v * U, 7.6), (X + v * U, B), c=MID if v == 1 else SOFT, sw=.24, dash="1 .8" if v == 1 else None, head=False, chk=False); f.text(X + v * U, B + 2.8, f"{v}×", S, c=SUB)
        for i, r in enumerate([None] + rest):
            v = base / CYC[k + r] if r else 1.0; y = Y0 + i * P; f.rect(X, y, v * U, h, L[i][1], r=0, solid=True, edge=False); f.text(X + v * U - 1.2, y + h / 2, f"{v:.2f}", S, a="end")
    f.text(98, B + 8.2, "速度，以同一测试中最快的标准 RVV 为 1，越长越快", S, c=SUB); return f


def llm():
    """首词前向计算周期。"""
    f = Fig("llm", 61, "语言模型首词的前向计算周期"); X, W, Y0, P, h = 43, 84, 9.5, 8, 5.4; k = "final/app/"; x = lambda v: X + v / 24e6 * W
    L = [("标准 RVV，逐段归约", "gray", "llm-dot8/fr"), ("dot8，选拔赛版软件", "mint", "llm-dot8/ta"), ("标准 RVV，两段合并归约", "gray", "llm-dot16/pq"), ("dot8，优化后的软件", "teal", "llm-dot8/stock8"), ("dot16，优化后的软件", "orange", "llm-dot16/next_logits")]
    base = CYC[k + "llm-dot8/ta/forward"]; B = Y0 + 5 * P - 1
    for v in (0, 5, 10, 15, 20): f.line((x(v * 1e6), 7), (x(v * 1e6), B), c=SOFT, sw=.2, head=False, chk=False); f.text(x(v * 1e6), B + 2.8, str(v), S, c=SUB)
    f.text(X + W / 2, B + 8.2, "前向计算周期（百万），越短越快", S, c=SUB); f.text(160, 3, "相对选拔赛版软件", S, c=SUB, a="end"); f.poly([(136, 6.4), (160, 6.4)], c=MID, close=False)
    for i, (n, c, m) in enumerate(L):
        v = CYC[k + m + "/forward"]; y = Y0 + i * P; f.text(X - 2.4, y + h / 2, n, S, a="end"); f.rect(X, y, x(v) - X, h, c, r=0, solid=True, edge=False); f.text(x(v) - 1.4, y + h / 2, f"{v:,.0f}", S, a="end"); f.text(160, y + h / 2, f"{base / v:.2f}×", T, i > 2, c=C[c.replace("mint", "teal")][3], a="end")
    return f


def cost():
    """左：4 ns 约束下的裕量；右：面积变化。"""
    rows = {(r["硬件"], r["执行单元"]): r for r in table("面积与时序.csv")}
    f = Fig("cost", 47, "两版执行单元的时序裕量与面积变化"); X, W = 15, 74; x = lambda v: X + (v + 1.2) / 2.2 * W; B = 33.5; sg_ = lambda v, d=3: f"{v:+.{d}f}".replace("-", "−")
    f.text(X + W / 2, 2.4, "(a) 4 ns 约束下的时序裕量", S, c=C["blue"][3]); f.text(131, 2.4, "(b) 决赛版相对选拔赛版的面积变化", S, c=C["blue"][3])
    f.rect(x(-1.2), 6.2, x(0) - x(-1.2), B - 6.2, "orange", r=0, edge=False); f.rect(x(0), 6.2, x(1) - x(0), B - 6.2, "teal", r=0, edge=False); f.text(x(-.6), B - 2.4, "不满足约束", S, c=C["orange"][3]); f.text(x(.6), B - 2.4, "满足约束", S, c=C["teal"][3])
    for v in (-1, -.5, 0, .5, 1): f.line((x(v), 6.2), (x(v), B), c=MID if v == 0 else SOFT, sw=.3 if v == 0 else .2, head=False, chk=False); f.text(x(v), B + 2.8, sg_(v, 1) if v else "0", S, c=SUB)
    for i, u in enumerate(("VFEX0", "VFEX2", "VFEX4")):
        y = 11.4 + i * 7.6; a, b = (float(rows[(q, u)]["时序裕量（ns）"]) for q in ("选拔赛版", "决赛版")); f.text(0, y, u, S, a="start"); far = abs(b - a) > .3
        far and f.line((x(a) + 1.2, y), (x(b) - 1.3, y), c=LINE, sw=.26, chk=False); f.circ(x(a), y, 1.1, "gray", solid=True, sw=.3); f.circ(x(b), y, 1.1, "teal", solid=True, sw=.3)
        if far: f.text(x(a) - .2, y - 3.1, sg_(a), S, c=SUB); f.text(max(x(b), x(0) + 6), y - 3.1, sg_(b), S, c=C["teal"][3])
        else: f.text(x(a) + 2, y, sg_(a), S, c=SUB, a="start"); f.text(x(b) - 2, y, sg_(b), S, c=C["teal"][3], a="end")
    f.circ(X + 9, B + 8.6, 1.1, "gray", solid=True, sw=.3); f.text(X + 11.4, B + 8.6, "选拔赛版", S, c=SUB, a="start"); f.circ(X + 31, B + 8.6, 1.1, "teal", solid=True, sw=.3); f.text(X + 33.4, B + 8.6, "决赛版", S, c=SUB, a="start"); f.text(X + W, B + 8.6, "单位 ns", S, c=SUB, a="end")
    A = lambda q, *u: sum(float(rows[(q, k)]["面积（μm²）"]) for k in u); Z, U = 142, 6.2; f.line((Z, 6.2), (Z, B), c=MID, sw=.3, head=False, chk=False)
    for i, (n, u) in enumerate((("VFEX0", ("VFEX0",)), ("VFEX2", ("VFEX2",)), ("VFEX4", ("VFEX4",)), ("VFEX0＋VFEX4", ("VFEX0", "VFEX4")))):
        y = 7.6 + i * 6.6; v = 100 * (A("决赛版", *u) / A("选拔赛版", *u) - 1); f.text(99, y + 2.2, n, S, a="start"); w = abs(v) * U * .8
        f.rect(Z if v > 0 else Z - w, y, w, 4.4, "gray" if v > 0 else "teal", r=0, solid=True, edge=False); f.text(Z + (w + 1 if v > 0 else 1), y + 2.2, sg_(v, 2) + "%", S, a="start", c=C["teal"][3] if v < 0 else SUB)
    f.text(131, B + 2.8, "负值表示面积减小", S, c=SUB); return f


ALL = [flow, vadd, lambda: dot(8, 14433, 14434, 14436, 14441), lambda: dot(16, 22123, 22124, 22126, 22133), micro, matrix, llm, cost]

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("ids", nargs="*"); ap.add_argument("--png"); a = ap.parse_args(); import fitz
    for fn in ALL:
        g = fn()
        if a.ids and g.name not in a.ids: continue
        g.save(str(HERE)); t = tempfile.mkdtemp(); shutil.copy(HERE / f"{g.name}.svg", t + "/i.svg")
        for _ in range(3):  # Inkscape 偶尔异常退出
            r = subprocess.run(["inkscape", t + "/i.svg", "--export-type=pdf", "--export-filename=" + t + "/o.pdf"], capture_output=True)
            if r.returncode == 0: break
        shutil.copy(t + "/o.pdf", HERE / f"{g.name}.pdf"); shutil.rmtree(t, ignore_errors=True)
        if a.png: fitz.open(HERE / f"{g.name}.pdf")[0].get_pixmap(dpi=160).save(f"{a.png}/{g.name}.png")
        print(g.name, "已生成")

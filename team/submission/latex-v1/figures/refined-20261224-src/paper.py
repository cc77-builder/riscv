"""技术文档插图的公共工具。坐标单位 mm，字号单位 pt，画布宽 160 mm，按 1:1 放进正文。

以原版插图为底稿：配色取自原版，画法参照体系结构论文的数据通路图：细线、小圆角、小运算符，连线标位宽，选择器标端口号，寄存器带时钟三角，浅底只用来圈范围。
字体与正文相同（TeX Gyre Termes + Fandol 宋体，写成轮廓，不依赖本机字体）；主文字 10 pt，小字 9 pt，除上下标外不用更小的字。
颜色含义：蓝＝香山或原有逻辑，橙＝新增、重做或异常，紫＝控制与比较，青＝参考模型或点积结果，灰＝标准 RVV 或不参与运算。
文字中 $...$ 为数学斜体，支持 _ 下标和 ^ 上标。保存时检查字号、缺字、文字越界、文字重叠和连线压字，有问题打印 WARN。
"""
import itertools, math, os, re, subprocess
from functools import lru_cache
from html import escape
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen

PT = 0.352778
T, S = 10.0, 9.0
INK, SUB, LINE, MID, SOFT = "#22384A", "#526775", "#46627A", "#8194A3", "#DAE3EB"
# 名称: (底色, 边框, 实色, 文字)，均取自原版
C = dict(white=("#FFFFFF", "#BFCCD7", "#FFFFFF", INK), panel=("#F7F9FB", "#D5DEE6", "#E9EFF4", SUB), gray=("#F4F6F8", "#BFCCD7", "#DCE4EB", SUB), blue=("#F2F7FC", "#7CA1C4", "#A9C9E4", "#2B6189"),
         teal=("#EFF8F6", "#6CA8A4", "#A9D6D0", "#13827F"), orange=("#FFF7EF", "#BD8C4C", "#F6CF9F", "#AD641F"), mint=("#EFF8F6", "#6CA8A4", "#D3EBE8", "#13827F"), purple=("#F6F2FA", "#9C86BC", "#D5C9E6", "#6A4C93"))


def _tex(name): return subprocess.run(["kpsewhich", name], capture_output=True, text=True, check=True).stdout.strip()


@lru_cache(None)
def font(k):
    f = TTFont(_tex({"r": "texgyretermes-regular.otf", "b": "texgyretermes-bold.otf", "i": "texgyretermes-italic.otf", "m": "texgyrecursor-regular.otf", "cr": "FandolSong-Regular.otf", "cb": "FandolSong-Bold.otf", "x": "texgyretermes-math.otf"}[k]))
    return f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm


@lru_cache(None)
def glyph(k, ch):
    if ch == "→": return "M70 232H800V268H70zM770 160L930 250L770 340z", 1.0, 1000   # 细箭头，数学字体里的偏粗
    gs, cm, u = font(k)
    if ord(ch) not in cm: return None
    p = SVGPathPen(gs, lambda v: f"{v:.0f}"); g = gs[cm[ord(ch)]]; g.draw(p); return p.getCommands(), g.width / u, u


def cjk(ch): return ord(ch) >= 0x2E80 or ch in "“”"


def layout(s, bold=False, mono=False):
    """返回 [(路径, x, dy, 缩放)] 与总宽，单位 em。"""
    H = "[\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef]"; s = re.sub(f"(?<={H}) (?=[A-Za-z0-9$])|(?<=[A-Za-z0-9$]) (?={H})", "", s)   # 中西文间距统一由下面自动加
    out, x, math, prev, i, miss = [], 0.0, False, None, 0, []
    def put(ch, sc=1.0, dy=0.0):
        nonlocal x, prev
        if ch == " ":
            x += .25 * sc; return
        kind = "c" if cjk(ch) else "l"; han = ord(ch) in range(0x4E00, 0xA000)
        if prev in ("h", "l") and ((prev == "h" and kind == "l" and (ch.isalnum() or ch in "{[+−")) or (prev == "l" and han and out and out[-1][4])): x += .2
        ks = (["cb" if bold else "cr"] if kind == "c" else ["m"] if mono else ["i"] if math and ch.isalpha() else ["b" if bold else "r"]) + ["r", "x", "cr"]
        g = next((g for g in (glyph(k, ch) for k in ks) if g), None)
        if not g: miss.append(ch); return
        out.append((g[0], x, dy, sc / g[2], ch.isalnum() or ch in "]})%")); x += g[1] * sc; prev = "h" if han else kind
    while i < len(s):
        ch = s[i]
        if ch == "$": math = not math
        elif math and ch in "_^":
            if s[i + 1] == "{": j = s.index("}", i); sub = s[i + 2:j]; i = j
            else: sub = s[i + 1]; i += 1
            for c in sub: put(c, .68, .17 if ch == "_" else -.36)
        else: put(ch)
        i += 1
    return out, x, miss


def width(s, pt, **k): return layout(s, **k)[1] * pt * PT


class Fig:
    def __init__(self, name, h, title, w=160): self.name, self.w, self.h, self.title = name, w, h, title; self.it, self.tx, self.seg, self.warn, self.pt = [], [], [], [], set()

    def rect(self, x, y, w, h, k="white", r=.5, sw=.22, dash=None, solid=False, edge=True):
        f, e, d, _ = C[k]; self.it.append(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" rx="{r}" fill="{d if solid else f}"' + (f' stroke="{e}" stroke-width="{sw}"' if edge else "") + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def ghost(self, x, y, w, h): self.it.append(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" rx=".7" fill="#fff" stroke="{MID}" stroke-width=".26" stroke-dasharray="1 .8"/>')

    def shape(self, pts, k="white", sw=.22, solid=False, edge=True): f, e, d, _ = C[k]; self.poly(pts, d if solid else f, e if edge else None, sw)

    def poly(self, pts, fill="none", c=LINE, sw=.22, close=True, dash=None): self.it.append(f'<{"polygon" if close else "polyline"} points="{" ".join(f"{x:.3f},{y:.3f}" for x, y in pts)}" fill="{fill}" stroke-linejoin="round" stroke-linecap="round"' + (f' stroke="{c}" stroke-width="{sw}"' if c else "") + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def path(self, d, c=LINE, sw=.22, fill="none", dash=None): self.it.append(f'<path d="{d}" fill="{fill}" stroke-linejoin="round" stroke-linecap="round"' + (f' stroke="{c}" stroke-width="{sw}"' if c else "") + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def circ(self, x, y, r, k="white", solid=False, edge=True, sw=.22): f, e, d, _ = C[k]; self.it.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{r}" fill="{d if solid else f}"' + (f' stroke="{e}" stroke-width="{sw}"' if edge else "") + "/>")

    def dot(self, x, y, r=.55, c=LINE): self.it.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{r}" fill="{c}"/>')

    def head(self, a, b, c=LINE):
        dx, dy = b[0] - a[0], b[1] - a[1]; n = math.hypot(dx, dy); ux, uy = dx / n, dy / n; L, B = 1.65, .52
        self.poly([b, (b[0] - L * ux - B * uy, b[1] - L * uy + B * ux), (b[0] - L * ux + B * uy, b[1] - L * uy - B * ux)], c, None); return b[0] - L * .8 * ux, b[1] - L * .8 * uy

    def line(self, *pts, c=LINE, sw=.22, dash=None, head=True, tail=False, chk=True):
        pts = [tuple(map(float, p)) for p in pts]; q = list(pts)
        if head: q[-1] = self.head(pts[-2], pts[-1], c)
        if tail: q[0] = self.head(pts[1], pts[0], c)
        self.poly(q, c=c, sw=sw, close=False, dash=dash)
        if chk: self.seg += list(zip(pts, pts[1:]))

    def text(self, x, y, s, pt=T, bold=False, c=INK, a="middle", mono=False, box=None, rot=0):
        self.pt.add(pt); pt < S and self.warn.append(f"字号 {pt} 小于 {S} pt：{s!r}")
        g, n, miss = layout(s, bold, mono); e = pt * PT; n *= e; self.warn += [f"缺字 {m!r}" for m in miss]
        x0 = -n / 2 if a == "middle" else 0 if a == "start" else -n
        self.it.append(f'<g fill="{c}" transform="translate({x:.3f} {y:.3f}) rotate({rot})" aria-label="{escape(s.replace("$", ""), True)}">' + "".join(f'<path transform="translate({x0 + gx * e:.3f} {(.345 + dy) * e:.3f}) scale({sc * e:.6f} {-sc * e:.6f})" d="{d}"/>' for d, gx, dy, sc, _ in g if d) + "</g>")
        b = (x + x0, y - e * .5, x + x0 + n, y + e * .5) if not rot else (x - e * .5, y - n / 2, x + e * .5, y + n / 2); self.tx.append((b, s)); m = .4 if box else 0; l = box or (0, 0, self.w, self.h)
        if b[0] < l[0] + m or b[2] > l[2] - m or b[1] < l[1] - .05 or b[3] > l[3] + .05: self.warn.append(f"越界 {s!r} 宽 {n:.1f}，可用 {l[2] - l[0]:.1f}")

    def lines(self, x, yc, L, box=None, gap=1.2, a="middle"):
        L = [(l, T if i == 0 else S, False) if isinstance(l, str) else (l + (False,))[:3] for i, l in enumerate(L)]; y = yc - (sum(l[1] * PT for l in L) + gap * (len(L) - 1)) / 2
        for s, pt, b in L: self.text(x, y + pt * PT / 2, s, pt, b, box=box, a=a); y += pt * PT + gap

    def box(self, x, y, w, h, k, *L, gap=1.2, **o): self.rect(x, y, w, h, k, **o); self.lines(x + w / 2, y + h / 2, L, (x, y, x + w, y + h), gap)

    def op(self, x, y, s, r=1.9, k="blue"):
        """运算符：× + = ≠，符号用线画，粗细一致。"""
        self.it.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{r}" fill="#fff" stroke="{C[k][1]}" stroke-width=".22"/>'); a = r * (.38 if s == "x" else .5); ln = lambda *p: self.poly(p, c=C[k][3], sw=.24, close=False)
        if s == "x": ln((x - a, y - a), (x + a, y + a)); ln((x - a, y + a), (x + a, y - a))
        elif s == "+": ln((x - a, y), (x + a, y)); ln((x, y - a), (x, y + a))
        else: ln((x - a, y - r * .2), (x + a, y - r * .2)); ln((x - a, y + r * .2), (x + a, y + r * .2)); s == "!" and ln((x - a * .5, y + a), (x + a * .5, y - a))

    def mod(self, x, y, w, h, k, t, *subs, gap=1.1, bg=None, **o):
        """模块：标题用类别色，说明用灰色小字。bg 可另指定底色。"""
        self.rect(x, y, w, h, k, **o); L = [(t, T)] + [(u, S) for u in subs]; b = (x, y, x + w, y + h); v = y + h / 2 - (sum(p * PT for _, p in L) + gap * (len(L) - 1)) / 2
        for i, (u, p) in enumerate(L): self.text(x + w / 2, v + p * PT / 2, u, p, c=SUB if i else C[k][3], box=b); v += p * PT + gap

    def grp(self, x, y, w, h, k="panel", t="", note="", c=None, **o):
        """范围框：左上角标题，右上角说明。"""
        self.rect(x, y, w, h, k, r=.8, **o); t and self.text(x + 2.2, y + 3.6, t, T, c=c or C[k][3], a="start"); note and self.text(x + w - 2.2, y + 3.6, note, S, c=SUB, a="end")

    def bus(self, *p, n="", side=1, at=.5, c=LINE, **o):
        """带位宽标注的连线：斜杠加数字，画在最长的一段上。side 为数字所在的一侧（右或上为正）。"""
        self.line(*p, c=c, **o)
        if not n: return
        a, b = max(zip(p, p[1:]), key=lambda q: math.dist(*q)); x, y = a[0] + (b[0] - a[0]) * at, a[1] + (b[1] - a[1]) * at; self.poly([(x - .8, y + .8), (x + .8, y - .8)], c=c, sw=.22, close=False)
        if abs(b[1] - a[1]) > abs(b[0] - a[0]): self.text(x + side * 1.5, y, n, S, c=SUB, a="start" if side > 0 else "end")
        else: self.text(x, y - side * 2.6, n, S, c=SUB)

    def reg(self, x, y, w, h, k="gray", L=None, s=.85, solid=True):
        """流水线寄存器：字段条加时钟三角。"""
        self.strip(x, y, w, h, len(L) if L else 1, k, L, pt=S, solid=solid); self.poly([(x, y + h / 2 - s), (x + s * 1.35, y + h / 2), (x, y + h / 2 + s)], c=MID, sw=.24, close=False)

    def legend(self, y, L, cx=80, gap=6):
        """居中图例：[(类别, 文字)]，类别后加 * 用实色，加 ? 用虚线框。"""
        n = [7 + width(t, S) for _, t in L]; x = cx - (sum(n) + gap * (len(L) - 1)) / 2
        for (k, t), u in zip(L, n): b = k.strip("*?"); self.rect(x, y - 1.6, 5.4, 3.2, b, r=.3, solid="*" in k, dash=".9 .7" if "?" in k else None); self.text(x + 7, y, t, S, c=SUB, a="start"); x += u + gap

    def mux(self, x, y, w, h, k="orange", d=2.4, L=("0", "1")):
        """选择器：输入在上，标端口号。"""
        self.shape([(x, y), (x + w, y), (x + w - d, y + h), (x + d, y + h)], k); n = len(L); [self.text(x + d + (w - 2 * d) * (i + .5) / n, y + h / 2, t, S, c=C[k][3]) for i, t in enumerate(L)]

    def strip(self, x, y, w, h, n, k, labels=None, solid=False, pt=T, r=0):
        """n 等分的条带，表示寄存器或存储中的元素。"""
        f, e, d, _ = C[k]; u = w / n; self.rect(x, y, w, h, k, r=r, solid=solid)
        for i in range(1, n): self.poly([(x + i * u, y), (x + i * u, y + h)], c=e, sw=.22, close=False)
        for i, t in enumerate(labels or []): t and self.text(x + (i + .5) * u, y + h / 2, t, pt)

    def dia(self, cx, cy, w, h, k, *L): self.shape([(cx - w / 2, cy), (cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2)], k); self.lines(cx, cy, L)

    def bar(self, x, y0, w, h, k, r=.2): h > r and self.it.append(f'<path d="M{x:.3f} {y0:.3f}v{-(h - r):.3f}a{r} {r} 0 0 1 {r} {-r}h{w - 2 * r:.3f}a{r} {r} 0 0 1 {r} {r}v{h - r:.3f}z" fill="{C[k][2]}" stroke="{C[k][1]}" stroke-width=".18"/>')

    def blank(self, x, y, w, h): self.it.append(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" fill="#fff"/>')

    def axes(self, x, y, w, h, hi, ticks, fmt="{:g}", num=True):
        Y = lambda v: y + h - v / hi * h
        for t in ticks: t > 0 and self.line((x, Y(t)), (x + w, Y(t)), c=SOFT, sw=.18, head=False, chk=False); num and self.text(x - 1.8, Y(t), fmt.format(t), S, c=SUB, a="end")
        self.poly([(x, y + h), (x + w, y + h)], c=MID, sw=.24, close=False); return Y

    def save(self, out):
        for (a, s), (b, t) in itertools.combinations(self.tx, 2):
            if min(a[2], b[2]) - max(a[0], b[0]) > .1 and min(a[3], b[3]) - max(a[1], b[1]) > .3: self.warn.append(f"文字重叠 {s!r} / {t!r}")
        for p, q in self.seg:
            x0, x1, y0, y1 = min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])
            for b, s in self.tx:
                if x1 > b[0] - .15 and x0 < b[2] + .15 and y1 > b[1] + .4 and y0 < b[3] - .4: self.warn.append(f"连线压字 {s!r}")
        os.makedirs(out, exist_ok=True); open(os.path.join(out, self.name + ".svg"), "w", encoding="utf8", newline="\n").write(f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}mm" height="{self.h}mm" viewBox="0 0 {self.w} {self.h}">\n<title>{escape(self.title)}</title>\n' + "\n".join(self.it) + "\n</svg>\n")
        for w in dict.fromkeys(self.warn): print("WARN", self.name, w)

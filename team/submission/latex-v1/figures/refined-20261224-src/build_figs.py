"""生成技术文档插图：python -X utf8 build_figs.py [编号 …] [--png 目录]

SVG 写到 svg/，PDF 写到 ../refined-20261224/。依赖 Inkscape、PyMuPDF、Pillow。旧图目录不会被改动。"""
import argparse, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
import fitz
H = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(H, "..", "refined-20261224")
ap = argparse.ArgumentParser(); ap.add_argument("ids", nargs="*"); ap.add_argument("--png"); a = ap.parse_args(); figs = []
for m in ("stage1", "stage2", "stage3"):
    if os.path.exists(os.path.join(H, m + ".py")): figs += __import__(m).ALL
os.makedirs(OUT, exist_ok=True); names = []
for fn in figs:
    g = fn()
    if not a.ids or g.name in a.ids: g.save(os.path.join(H, "svg")); names.append(g.name)
def one(n):
    t = tempfile.mkdtemp(); shutil.copy(os.path.join(H, "svg", n + ".svg"), t + "/i.svg")
    for k in range(3):   # Inkscape 偶尔会异常退出，最多试 3 次
        r = subprocess.run(["inkscape", t + "/i.svg", "--export-type=pdf", "--export-filename=" + t + "/o.pdf"], capture_output=True)
        if r.returncode == 0 and os.path.exists(t + "/o.pdf"): break
    else: raise SystemExit(f"{n} 导出失败，返回码 {r.returncode}")
    shutil.move(t + "/o.pdf", os.path.join(OUT, n + ".pdf")); shutil.rmtree(t, ignore_errors=True)
    p = fitz.open(os.path.join(OUT, n + ".pdf"))[0]
    if a.png: os.makedirs(a.png, exist_ok=True); p.get_pixmap(dpi=200).save(os.path.join(a.png, n + ".png"))
    return f"{n} {p.rect.width / 72 * 25.4:.0f}×{p.rect.height / 72 * 25.4:.0f} mm"
with ThreadPoolExecutor(3) as ex: print("，".join(ex.map(one, names)))

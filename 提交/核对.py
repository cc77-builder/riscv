#!/usr/bin/env python3
"""核对提交材料：python3 提交/核对.py

1. 按 manifest.json 核对每个文件的大小和 SHA-256。
2. 用仓库自带的 flow/vdot report --check，从原始记录重新生成结果表：91 项周期与仓库记录逐项比较，整张表（含面积与时序）与 2_汇总数据/ 比较。
只核对文件，不修改仓库内容，不编译、不仿真、不联网。需要 Linux 或 WSL，Python 3.10 以上。
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "测试数据与运行结果证明材料"


def files():
    listed = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))["files"]
    bad = []
    for f in listed:
        p = HERE / f["path"]
        if not p.is_file():
            bad.append("缺少 " + f["path"])
        elif p.stat().st_size != f["bytes"] or hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]:
            bad.append("不一致 " + f["path"])
    extra = {str(p.relative_to(HERE).as_posix()) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts} - {f["path"] for f in listed} - {"manifest.json"}
    bad += ["清单外的文件 " + p for p in sorted(extra)]
    print(f"[1/2] 文件核对：{len(listed)} 个文件，" + ("全部一致" if not bad else f"{len(bad)} 处问题"))
    for b in bad:
        print("  " + b)
    return not bad


def numbers():
    print("[2/2] 从原始运行记录重新计算：")
    with tempfile.TemporaryDirectory() as t:
        for core in ("final", "contest"):
            shutil.copytree(DATA / "1_运行记录" / core, Path(t) / "results" / core)
            shutil.copytree(DATA / "4_面积与时序" / core, Path(t) / "cost" / core, ignore=shutil.ignore_patterns("VFEX2"))
            (Path(t) / "cores" / core).mkdir(parents=True)
            shutil.copy(DATA / "1_运行记录" / f"{core}-构建信息.json", Path(t) / "cores" / core / "build.json")
        r = subprocess.run([sys.executable, str(ROOT / "flow" / "vdot"), "report", "--check"], env={**os.environ, "VDOT_WORK": t}, capture_output=True, text=True, encoding="utf-8")
        print("  " + (r.stdout.strip().splitlines() or [r.stderr.strip()])[-1])
        same = r.returncode == 0 and all((Path(t) / "report" / n).read_bytes() == (DATA / "2_汇总数据" / n).read_bytes() for n in ("RESULTS.md", "results.csv"))
    print("  与 2_汇总数据/ 中的结果表" + ("完全相同" if same else "不同"))
    return same


if __name__ == "__main__":
    ok = files() and numbers()     # 文件不完整时不再往下算
    print("核对通过" if ok else "核对未通过")
    sys.exit(0 if ok else 1)

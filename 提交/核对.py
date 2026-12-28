#!/usr/bin/env python3
"""核对提交材料：python3 提交/核对.py

检查提交目录和证明材料的文件清单，核对技术报告及引用源码，再从原始记录重算结果表。
只核对文件，不修改仓库内容，不编译、不仿真、不联网。需要 Linux 或 WSL，Python 3.10 以上。
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "测试数据与运行结果证明材料"


def files():
    manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("tag") != "cie2026-final":
        print("提交清单的发布标签不符")
        return False
    listed = manifest["files"]
    bad = []
    for f in listed:
        p = HERE / f["path"]
        if not p.is_file():
            bad.append("缺少 " + f["path"])
        elif p.stat().st_size != f["bytes"] or hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]:
            bad.append("不一致 " + f["path"])
    extra = {str(p.relative_to(HERE).as_posix()) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts} - {f["path"] for f in listed} - {"manifest.json"}
    bad += ["清单外的文件 " + p for p in sorted(extra)]
    print(f"[1/4] 文件核对：{len(listed)} 个文件，" + ("全部一致" if not bad else f"{len(bad)} 处问题"))
    for b in bad:
        print("  " + b)
    return not bad


def evidence():
    print("[2/4] 离线核验测试记录、数据表、波形与复现结果", flush=True)
    proc = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(DATA / "核验" / "核对.py")],
        cwd=DATA, capture_output=True, text=True, encoding="utf-8",
    )
    for line in proc.stdout.splitlines():
        if line != "全部通过":
            print("  " + line)
    if proc.returncode or proc.stderr:
        print(proc.stderr.strip() or "证明材料核验失败")
    if proc.returncode != 0:
        return False
    if not proc.stdout.rstrip().endswith("\n全部通过"):
        print("证明材料核验程序未返回完整结果")
        return False
    return True


def references():
    print("[3/4] 核对技术报告与仓库参考文件")
    record = json.loads((DATA / "核验" / "审核记录.json").read_text(encoding="utf-8"))
    reports = record["技术报告"]
    if set(reports) != {p.name for p in (HERE / "技术文档").glob("*.pdf")} or len(reports) != 4:
        print("技术报告清单不符")
        return False
    for name, meta in reports.items():
        pdf = HERE / "技术文档" / name
        if hashlib.sha256(pdf.read_bytes()).hexdigest() != meta["SHA-256"]:
            print("技术报告不一致：" + name)
            return False
    refs = DATA / "附_仓库参考文件"
    count = 0
    for item in sorted(refs.rglob("*")):
        if item.is_file() and "__pycache__" not in item.parts:
            source = ROOT / item.relative_to(refs)
            if not source.is_file() or source.read_bytes() != item.read_bytes():
                print("仓库参考文件缺少或不一致：" + str(item.relative_to(refs)))
                return False
            count += 1
    print(f"  三份分册和合订本与审核记录一致，{count} 个参考文件与仓库原件一致")
    return True


def numbers():
    print("[4/4] 从原始运行记录重新计算：")
    with tempfile.TemporaryDirectory() as t:
        for core in ("final", "contest"):
            shutil.copytree(DATA / "1_运行记录" / core, Path(t) / "results" / core)
            shutil.copytree(DATA / "4_面积与时序" / core, Path(t) / "cost" / core, ignore=shutil.ignore_patterns("VFEX2"))
            (Path(t) / "cores" / core).mkdir(parents=True)
            shutil.copy(DATA / "1_运行记录" / f"{core}-构建信息.json", Path(t) / "cores" / core / "build.json")
        r = subprocess.run([sys.executable, "-B", str(ROOT / "flow" / "vdot"), "report", "--check"], env={**os.environ, "VDOT_WORK": t}, capture_output=True, text=True, encoding="utf-8")
        print("  " + (r.stdout.strip().splitlines() or [r.stderr.strip()])[-1])
        same = r.returncode == 0 and all((Path(t) / "report" / n).read_bytes() == (DATA / "2_汇总数据" / n).read_bytes() for n in ("RESULTS.md", "results.csv"))
    print("  与 2_汇总数据/ 中的结果表" + ("完全相同" if same else "不同"))
    return same


if __name__ == "__main__":
    ok = files() and evidence() and references() and numbers()
    print("核对通过" if ok else "核对未通过")
    sys.exit(0 if ok else 1)

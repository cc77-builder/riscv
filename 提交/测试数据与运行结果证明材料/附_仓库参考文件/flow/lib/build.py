"""把所选硬件变体导出到独立目录后编译，原检出和子模块保持不变。"""
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import io
import time

from common import FLOW, ROOT, WORK, config, cpus, git, load, logged, memory_budget, memory_gb, need, save, sha, tidy
from env import DEPS, environment


def tracked(folder):
    out = subprocess.run(["git", "ls-files", "-z"], cwd=folder, capture_output=True, check=True).stdout
    return [os.fsdecode(n) for n in out.split(b"\0") if n]


def copy_tracked(source, target, skip=()):
    for name in tracked(source):
        if name.split("/")[0] in skip:
            continue
        a, b = source / name, target / name
        if a.is_dir() and not a.is_symlink():      # 子模块入口，单独导出
            continue
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(a, b, follow_symlinks=False)


def export(core, c, target):
    """工作区文件 + 固定子模块 + 该变体声明的补丁，结果只由输入决定。"""
    spec = c["cores"][core]
    for name in c["submodules"]:
        need((ROOT / name).is_dir() and any((ROOT / name).iterdir()), f"子模块 {name} 为空，请先运行 flow/vdot setup")
    recorded = {}
    for parent, names in c["submodule_groups"]:
        for line in git("ls-files", "-s", "--", *names, cwd=ROOT / parent).splitlines():
            mode, rev, _, path = line.split(maxsplit=3)
            if mode == "160000":
                recorded[str(Path(parent, path))] = rev
    for name in c["submodules"]:
        need(git("rev-parse", "HEAD", cwd=ROOT / name) == recorded[name], f"子模块 {name} 不在仓库记录的提交上")
    shutil.rmtree(target, ignore_errors=True)
    # 说明文档不参与编译，排除后修改文档不会触发重编。
    notes = [n for n in tracked(ROOT) if "/" not in n and (n.endswith(".md") or n in (".gitattributes", ".gitignore"))]
    copy_tracked(ROOT, target, skip=("team", "flow", "submission", "提交", "images", ".github", *notes))
    for name in c["submodules"]:
        copy_tracked(ROOT / name, target / name)
    if rev := spec.get("src_from"):                # 历史版本只替换硬件源码目录
        shutil.rmtree(target / "src")
        if subprocess.run(["git", "cat-file", "-e", rev + "^{commit}"], cwd=ROOT, capture_output=True).returncode:
            print(f"  从远端取历史提交 {rev[:12]}", flush=True)
            subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", rev], cwd=ROOT)
        data = subprocess.run(["git", "archive", rev, "src"], cwd=ROOT, capture_output=True)
        need(data.returncode == 0, f"历史提交 {rev[:12]} 不在本地，请先执行 git fetch origin {rev}")
        with tarfile.open(fileobj=io.BytesIO(data.stdout)) as t:
            t.extractall(target)
        links = {l.split("\t")[1]: l.split()[2] for l in git("ls-tree", "-r", rev, "src").splitlines() if l.startswith("160000")}
        for name, want in links.items():           # git archive 不含 src 内的子模块，需要补回
            need(recorded.get(name) == want, f"历史版本需要子模块 {name} 的提交 {want[:12]}，与当前记录不同")
            copy_tracked(ROOT / name, target / name)
    for name in c["submodules"]:
        missing = [n for n in tracked(ROOT / name) if not os.path.lexists(target / name / n)
                   and ((ROOT / name / n).is_symlink() or not (ROOT / name / n).is_dir())]
        need(not missing, f"导出的源码缺少子模块 {name} 的文件：{missing[:3]}")
    # difftest 打包步骤要求处在 Git 仓库中；固定作者与时间使提交号可复现。
    stamp = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z", GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
    who = ["-c", "user.name=vdot", "-c", "user.email=vdot@localhost", "-c", "core.autocrlf=false",
           "-c", "commit.gpgsign=false", "-c", "core.excludesFile=/dev/null"]
    subprocess.run(["git", "init", "-q"], cwd=target, check=True)
    for patch in spec["patches"]:
        p = FLOW / "patches" / patch["file"]
        need(sha(p) == patch["sha256"], f"补丁 {p.name} 的摘要不符")
        git("apply", *([f"--directory={patch['in']}"] if patch.get("in") else []), p, cwd=target)
    subprocess.run(["git", *who, "add", "-A", "-f"], cwd=target, check=True)
    subprocess.run(["git", *who, "commit", "-q", "-m", core], cwd=target, env=stamp, check=True)
    tree = git("rev-parse", "HEAD^{tree}", cwd=target)
    return dict(tree=tree, src=git("rev-parse", "HEAD:src", cwd=target), yunsuan=git("rev-parse", "HEAD:yunsuan", cwd=target))


def nemu(kind, c, force=False):
    """按补丁列表构建 DiffTest 参考模型。"""
    spec = c["references"][kind]
    out, src = WORK / "reference" / kind, WORK / "build" / f"nemu-{kind}"
    identity = dict(rev=c["dependencies"]["NEMU"]["rev"], patches=[p["sha256"] for p in spec["patches"]], config=spec["config"])
    if not force and (out / "build.json").exists():
        old = load(out / "build.json")
        if old["identity"] == identity and sha(out / "reference.so") == old["sha256"]:
            return out / "reference.so"
    need((DEPS / "NEMU/.git").exists(), "缺少 NEMU，请先运行 flow/vdot setup")
    print(f"参考模型 {kind}")
    shutil.rmtree(src, ignore_errors=True)
    copy_tracked(DEPS / "NEMU", src)
    for name, d in c["dependencies"].items():
        if d.get("into") and d["into"].startswith("NEMU/"):
            copy_tracked(DEPS / name, src / d["into"].removeprefix("NEMU/"))
            (src / d["into"].removeprefix("NEMU/") / ".git").mkdir(exist_ok=True)   # 阻止 NEMU 构建时另行联网下载
    subprocess.run(["git", "init", "-q"], cwd=src, check=True)
    for patch in spec["patches"]:
        p = FLOW / "patches" / patch["file"]
        need(sha(p) == patch["sha256"], f"补丁 {p.name} 的摘要不符")
        git("apply", p, cwd=src)
    e = dict(environment(), NEMU_HOME=str(src))
    log = WORK / "logs" / f"nemu-{kind}.log"
    log.unlink(missing_ok=True)
    make = ["make", "__NOT_DEFINED=", "CPT_CROSS_COMPILE=riscv64-linux-gnu-"]
    logged([*make, "riscv64-xs-ref_defconfig"], log, src, e, "配置")
    dot = src / ".config"
    lines = [l for l in dot.read_text().splitlines()
             if not any(l.startswith(f"CONFIG_{k}=") or l == f"# CONFIG_{k} is not set" for k in spec["config"])]
    lines += [f"CONFIG_{k}=y" if v else f"# CONFIG_{k} is not set" for k, v in spec["config"].items()]
    dot.write_text("\n".join(lines) + "\n")
    logged(["tools/kconfig/build/conf", "--syncconfig", "Kconfig"], log, src, e, "同步配置")
    final = dot.read_text().splitlines()
    for k, v in spec["config"].items():
        need((f"CONFIG_{k}=y" in final) == v, f"NEMU 配置项 {k} 没有生效")
    logged([*make, f"-j{max(1, min(cpus(), 8))}"], log, src, e, "编译")
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src / "build/riscv64-nemu-interpreter-so", out / "reference.so")
    save(out / "build.json", dict(identity=identity, sha256=sha(out / "reference.so")))
    return out / "reference.so"


def make_env(tree, flags):
    e = {**environment(), **flags, "NOOP_HOME": str(tree), "NEMU_HOME": str(DEPS / "NEMU")}
    # 保留用户自己的设置（例如代理）。
    e["JAVA_TOOL_OPTIONS"] = " ".join(filter(None, [os.environ.get("JAVA_TOOL_OPTIONS"), "-XX:ActiveProcessorCount=4 -XX:+UseSerialGC" if memory_gb() < 24 else ""]))
    return e, max(8, min(24, int(memory_budget() * 0.5)))


def cost_rtl(core, c):
    """面积统计用的 RTL。仿真打印会带入多余寄存器，这类变体另生成一份关闭打印的 RTL。"""
    spec, tree = c["cores"][core], WORK / "build" / core
    if not spec.get("cost_flags"):
        need((tree / "build/rtl").is_dir(), f"没有 {core} 的 RTL，请先运行 flow/vdot build {core}")
        return tree / "build/rtl"
    tree = tree.with_name(core + "-cost")
    stage = tree.with_name(core + "-cost.new")
    flags = {**c["build"]["base_flags"], **spec["flags"], **spec["cost_flags"]}
    identity = dict(source=export(core, c, stage), flags=flags, make=c["build"]["make"])
    if (tree / "rtl.json").exists() and load(tree / "rtl.json") == identity:
        shutil.rmtree(stage)
        return tree / "build/rtl"
    shutil.rmtree(tree, ignore_errors=True)
    stage.replace(tree)
    e, heap = make_env(tree, flags)
    log = WORK / "logs" / f"rtl-{core}.log"
    log.unlink(missing_ok=True)
    logged(["make", "sim-verilog", *[f"{k}={v}" for k, v in c["build"]["make"].items()], f"JVM_XMX={heap}G", "JVM_XSS=16m"],
           log, tree, e, f"生成 {core} 关闭仿真打印的 RTL")
    save(tree / "rtl.json", identity)
    return tree / "build/rtl"


def build(core, jobs=None, force=False):
    c = config()
    spec, out = c["cores"][core], WORK / "cores" / core
    tree = WORK / "build" / core
    print(f"硬件变体 {core}：{spec['title']}")
    stage = tree.with_name(core + ".new")
    source = export(core, c, stage)
    flags = {**c["build"]["base_flags"], **spec["flags"]}
    options = {**c["build"]["make"], **spec.get("make", {})}
    identity = dict(source=source, flags=flags, make=options)
    nemu(spec["reference"], c, force)
    if not force and (out / "build.json").exists():
        old = load(out / "build.json")
        if old["identity"] == identity and sha(out / "emu") == old["sha256"]:
            shutil.rmtree(stage)
            print("源码与选项没有变化，沿用已有仿真器 " + tidy(out / "emu"))
            return 0
    # 保留 mill 的增量缓存，其余全部换成新导出的源码。
    if (tree / "out").exists() and not force:
        (tree / "out").replace(stage / "out")
    shutil.rmtree(tree, ignore_errors=True)
    stage.replace(tree)
    e, heap = make_env(tree, flags)
    jobs = jobs or max(1, min(cpus(), int(memory_budget() // 2.5)))
    log = WORK / "logs" / f"emu-{core}.log"
    log.unlink(missing_ok=True)
    began = time.time()
    logged(["make", "emu", *[f"{k}={v}" for k, v in options.items()],
            f"JVM_XMX={heap}G", "JVM_XSS=16m", f"-j{jobs}"], log, tree, e,
           f"编译整核，约需 20–60 分钟（JVM {heap} GB，{jobs} 个并行任务）")
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2((tree / "build/emu").resolve(), out / "emu")
    save(out / "build.json", dict(core=core, identity=identity, sha256=sha(out / "emu"),
                                  commit=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain", "--ignore-submodules", "--", "src", "build.sc", "Makefile")),
                                  seconds=round(time.time() - began), finished=time.strftime("%Y-%m-%d %H:%M:%S")))
    print(f"完成：{tidy(out/'emu')}（{(time.time()-began)/60:.0f} 分钟）")
    return 0

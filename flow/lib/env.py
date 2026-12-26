"""工具发现、环境检查和依赖准备。

查找顺序：work/tools（setup --tools 安装）> 已设置的环境变量 > PATH。
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import urllib.request

from common import ROOT, WORK, FLOW, Failure, config, cpus, git, logged, memory_budget, memory_gb, need, sha, tidy

TOOLS = WORK / "tools"
DEPS = WORK / "deps"


def environment():
    """构建和运行所用的完整环境变量。"""
    e = dict(os.environ)
    path = []
    jdk = TOOLS / "jdk"
    if (jdk / "bin/java").exists():
        e["JAVA_HOME"] = str(jdk)
    if e.get("JAVA_HOME"):
        path.append(Path(e["JAVA_HOME"]) / "bin")
    if (TOOLS / "bin/mill").exists():
        path.append(TOOLS / "bin")
    if (TOOLS / "firtool/bin/firtool").exists():
        e["CHISEL_FIRTOOL_PATH"] = str(TOOLS / "firtool/bin")
    if (TOOLS / "verilator/bin/verilator").exists():
        e["VERILATOR_ROOT"] = str(TOOLS / "verilator/share/verilator")
        path.append(TOOLS / "verilator/bin")
    for llvm in ("/usr/lib/llvm-19/bin", "/usr/local/llvm/bin"):
        if Path(llvm, "clang").exists():
            path.append(llvm)
            break
    e["PATH"] = os.pathsep.join([*map(str, path), e["PATH"]])
    if not e.get("CHISEL_FIRTOOL_PATH"):
        found = shutil.which("firtool", path=e["PATH"])
        if found:
            e["CHISEL_FIRTOOL_PATH"] = str(Path(found).parent)
    e.update(LINUX_GNU_TOOLCHAIN="1", AM_HOME=str(DEPS / "nexus-am"), LC_ALL="C.UTF-8")
    return e


def verilator_compiler(e):
    """Verilator 在配置时记下编译器，之后编译仿真器都用它。g++ 编译整核要慢数倍，内存也更多。"""
    for sub in ("include", "share/verilator/include"):
        mk = Path(e.get("VERILATOR_ROOT", "/nonexistent"), sub, "verilated.mk")
        if mk.exists():
            return next((l.split("=", 1)[1].strip() for l in mk.read_text().splitlines() if l.startswith("CXX =")), "未知")
    return "未知"


def output(cmd, e):
    exe = shutil.which(cmd[0], path=e["PATH"])
    if not exe:
        return None
    try:
        p = subprocess.run([exe, *cmd[1:]], env=e, text=True, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout + p.stderr


def doctor():
    c, e = config(), environment()
    bad = []

    def row(state, name, detail):
        print(f"  [{state}] {name:<14} {detail}")

    print("构建工具")
    firtool = str(Path(e.get("CHISEL_FIRTOOL_PATH", "/nonexistent"), "firtool"))
    commands = {"java": ["java", "-version"], "firtool": [firtool, "--version"],
                "verilator": ["verilator", "--version"], "clang": ["clang++", "--version"],
                "riscv-gcc": ["riscv64-linux-gnu-gcc", "--version"], "make": ["make", "--version"],
                "git": ["git", "--version"]}
    for name, cmd in commands.items():
        want = c["tools"].get(name, {})
        text = output(cmd, e)
        if text is None:
            row("缺少", name, want.get("hint", ""))
            bad.append(name)
            continue
        match = re.search(want.get("regex", r"\d+(\.\d+)+"), text)
        got = match.group(0) if match else text.splitlines()[0]
        if "version" in want and want["version"] not in text:
            strict = want.get("strict", False)
            row("不符" if strict else "提示", name, f"{got}，实测使用 {want['version']}")
            if strict:
                bad.append(name)
        else:
            row("通过", name, got)
    if "verilator" not in bad:
        cxx = verilator_compiler(e)
        good = "clang" in cxx
        row("通过" if good else "不符", "verilator 编译器", cxx if good else f"{cxx}，应为 clang++；请执行 flow/vdot setup --tools")
        if not good:
            bad.append("verilator 编译器")
    if (shutil.which("mill", path=e["PATH"])):
        row("通过", "mill", f"{tidy(shutil.which('mill', path=e['PATH']))}（版本由 .mill-version 固定为 {(ROOT/'.mill-version').read_text().strip()}）")
    else:
        row("缺少", "mill", "flow/vdot setup --tools")
        bad.append("mill")
    print("资源")
    mem = memory_gb()
    row("通过" if mem >= 15 else "提示", "内存", f"{mem:.1f} GB，编译整核建议至少 16 GB（含交换区 20 GB）")
    WORK.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(WORK).free / 2**30
    row("通过" if free > 25 else "提示", "磁盘", f"{tidy(WORK)} 可用 {free:.0f} GB，第一次编译前至少需要 25 GB")
    row("通过", "CPU", f"默认使用 {cpus()} 个线程（80%，用 VDOT_SHARE 调整）")
    if str(WORK).startswith("/mnt/"):
        row("提示", "文件系统", "工作目录在 Windows 盘上，编译会很慢；请放到 WSL 的 home 目录")
    print("依赖源码")
    missing = [m for m in c["submodules"] if not any((ROOT / m).iterdir())] if all((ROOT / m).is_dir() for m in c["submodules"]) else c["submodules"]
    row("通过" if not missing else "缺少", "子模块", "齐全" if not missing else "flow/vdot setup")
    lack = ["子模块"] if missing else []
    for name in ("NEMU", "nexus-am"):
        ok = (DEPS / name / ".git").exists()
        row("通过" if ok else "缺少", name, tidy(DEPS / name) if ok else "flow/vdot setup")
        lack += [] if ok else [name]
    if lack:
        print("\n缺少依赖源码：" + "、".join(lack) + "，执行 flow/vdot setup 下载")
    if bad:
        print("\n缺少或版本不符：" + "、".join(bad))
        print("系统软件包：sudo bash flow/install-packages.sh ；其余工具：flow/vdot setup --tools")
    if bad or lack:
        return 1
    print("\n环境检查通过")
    return 0


def checkout(target, url, rev):
    """得到恰好处于指定提交的浅克隆；已有目录只核对，不覆盖。上次下载中断的目录还没有任何提交，继续下载。"""
    partial = (target / ".git").exists() and subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=target, capture_output=True).returncode != 0
    if (target / ".git").exists() and not partial:
        need(git("rev-parse", "HEAD", cwd=target) == rev, f"{target} 不在固定提交 {rev[:12]}，请移走后重试")
        return
    need(partial or not target.exists() or not any(target.iterdir()), f"{target} 非空但不是 Git 仓库")
    target.mkdir(parents=True, exist_ok=True)
    print(f"  {target.name} @ {rev[:12]}", flush=True)
    git("init", "-q", cwd=target)
    for attempt in range(3):
        try:
            git("fetch", "-q", "--depth", "1", url, rev, cwd=target)
            break
        except Failure:
            if attempt == 2:
                raise
    git("checkout", "-q", "--detach", "FETCH_HEAD", cwd=target)
    need(git("rev-parse", "HEAD", cwd=target) == rev, f"{target} 检出的提交不符")


def setup(tools):
    c = config()
    if tools:
        install_tools(c)
    print("子模块（按仓库记录的固定提交）")
    for parent, names in c["submodule_groups"]:
        for attempt in range(3):
            try:
                git("submodule", "update", "--init", "--jobs", "4", *names, cwd=ROOT / parent)
                break
            except Failure:
                if attempt == 2:
                    raise
        print(f"  {parent}: {len(names)} 个", flush=True)
    print("参考模型与裸机运行环境")
    for name, d in c["dependencies"].items():
        checkout(DEPS / name, d["url"], d["rev"])
    print("\n依赖准备完成，下一步：flow/vdot doctor，然后 flow/vdot build")
    return 0


def download(item, name):
    cache = WORK / "downloads"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / name
    if not target.exists() or sha(target) != item["sha256"]:
        print(f"  下载 {item['url']}", flush=True)
        tmp = target.with_suffix(".part")
        with urllib.request.urlopen(item["url"], timeout=120) as r, tmp.open("wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        tmp.replace(target)
    need(sha(target) == item["sha256"], f"{name} 的 SHA-256 不符，请删除 {target} 后重试")
    return target


def unpack(archive, target, strip):
    tmp = target.with_name(target.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tarfile.open(archive) as t:
        members = []
        for m in t:
            parts = Path(m.name).parts[strip:]
            if parts:
                m.name = str(Path(*parts))
                if m.islnk():
                    m.linkname = str(Path(*Path(m.linkname).parts[strip:]))
                members.append(m)
        t.extractall(tmp, members)
    tmp.replace(target)


def install_tools(c):
    t = c["downloads"]
    print(f"构建工具 -> {TOOLS}")
    (TOOLS / "bin").mkdir(parents=True, exist_ok=True)
    if not (TOOLS / "jdk/bin/java").exists():
        unpack(download(t["jdk"], "jdk.tar.gz"), TOOLS / "jdk", 1)
    if not (TOOLS / "firtool/bin/firtool").exists():
        unpack(download(t["firtool"], "firtool.tar.gz"), TOOLS / "firtool", 1)
    if not (TOOLS / "bin/mill").exists():
        shutil.copyfile(download(t["mill"], "mill"), TOOLS / "bin/mill")
        (TOOLS / "bin/mill").chmod(0o755)
    if not (TOOLS / "verilator/bin/verilator").exists() or "clang" not in verilator_compiler(environment()):
        shutil.rmtree(TOOLS / "verilator", ignore_errors=True)
        source = WORK / "deps/verilator"
        checkout(source, t["verilator"]["url"], t["verilator"]["rev"])
        e = {k: v for k, v in environment().items() if k != "VERILATOR_ROOT"}
        e.update(CC="clang", CXX="clang++")
        log = WORK / "logs/verilator.log"
        jobs = max(1, min(cpus(), int(memory_budget() // 2)))
        logged(["autoconf"], log, source, e)
        logged(["./configure", f"--prefix={TOOLS/'verilator'}"], log, source, e)
        logged(["make", f"-j{jobs}"], log, source, e, "编译 Verilator，约需数分钟")
        logged(["make", "install"], log, source, e)
    print("  工具就绪")


def show():
    e = environment()
    for k in ("JAVA_HOME", "CHISEL_FIRTOOL_PATH", "VERILATOR_ROOT", "AM_HOME", "LINUX_GNU_TOOLCHAIN", "PATH"):
        if e.get(k):
            print(f"export {k}='{e[k]}'")
    return 0

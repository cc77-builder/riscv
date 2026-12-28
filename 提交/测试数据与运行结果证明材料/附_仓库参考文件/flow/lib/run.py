"""在整核仿真器上运行客体程序。所有用例都开启 DiffTest。

一条用例通过需要同时满足：仿真器正常退出且到达 GOOD TRAP；DiffTest 已启用且无差异；
程序打印的每一条记录与参考模型一致（只有周期数由硬件决定）。
结果按 仿真器/参考模型/镜像 的摘要缓存，中断后重跑只补缺少的部分。
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import lzma
import os
from pathlib import Path
import re
import signal
import struct
import subprocess
import tarfile
import threading
import time

from common import FLOW, ROOT, WORK, Failure, config, cpus, git, load, memory_budget, need, save, sha, tidy

GUESTS = WORK / "guests"
BAD = re.compile(r"HIT BAD TRAP|ABORT|DIFFTEST FAIL|different at pc|Assertion.*failed|Difftest disabled")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
children = set()
lock = threading.Lock()
stopping = threading.Event()


def unpack_guests(names):
    """展开随仓库提供的客体程序，逐个核对摘要。"""
    index = load(FLOW / "guests/index.json")
    for name in names:
        item = index[name]
        target = GUESTS / name
        marker = target / ".ok"
        if marker.exists() and marker.read_text() == item["sha256"]:
            continue
        source = FLOW / "guests" / item["file"]
        need(source.exists(), f"缺少客体程序包 {source}")
        need(sha(source) == item["sha256"], f"{source.name} 的 SHA-256 不符")
        target.mkdir(parents=True, exist_ok=True)
        if source.name.endswith(".tar.xz"):
            with tarfile.open(source) as t:
                t.extractall(target)
        else:
            with lzma.open(source) as f, (target / "guest.elf").open("wb") as g:
                while block := f.read(1 << 20):
                    g.write(block)
        marker.write_text(item["sha256"])


def elf_image(path):
    """返回 (平坦镜像, 符号表)，镜像从 0x80000000 开始。"""
    data = Path(path).read_bytes()
    need(data[:6] == b"\x7fELF\x02\x01", f"{path} 不是 64 位小端 ELF")
    phoff, shoff = struct.unpack_from("<QQ", data, 32)
    phsize, phnum, shsize, shnum = struct.unpack_from("<HHHH", data, 54)
    segments = [struct.unpack_from("<IIQQQQQQ", data, phoff + i * phsize) for i in range(phnum)]
    segments = [s for s in segments if s[0] == 1 and s[5]]
    base = 0x80000000
    image = bytearray(max(s[4] + s[5] for s in segments) - base)
    for s in segments:
        image[s[4] - base:s[4] - base + s[5]] = data[s[2]:s[2] + s[5]]
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shsize) for i in range(shnum)]
    symbols = {}
    for s in sections:
        if s[1] == 2:
            strings = sections[s[6]]
            names = data[strings[4]:strings[4] + strings[5]]
            for at in range(s[4], s[4] + s[5], s[9]):
                n, _, _, _, value, _ = struct.unpack_from("<IBBHQQ", data, at)
                symbols[names[n:names.index(b"\0", n)].decode()] = value
    return image, symbols


def expand(names):
    c = config()
    suites = []
    for n in names:
        suites += c["groups"].get(n, [n])
    cases = []
    for name in dict.fromkeys(suites):
        s = c["suites"][name]
        for case in s["cases"]:
            cases.append(dict(s, suite=name, case=case, name=f"{name}/{case}"))
    return cases


def prepare(case, folder):
    """生成本用例的内存镜像，返回启动参数需要的路径和判定数据。"""
    home = GUESTS / case["guest"]
    if case["kind"] == "selector":
        data = load(home / "cases.json") if (home / "cases.json").exists() else load(FLOW / "guests" / case["index"])
        entry = data["cases"][case["case"]]
        need(sha(home / "guest.elf") == data["elf"], f"{case['guest']} 的 ELF 与用例表不符")
        image, sym = elf_image(home / "guest.elf")
        at = lambda s: sym[s] - 0x80000000
        struct.pack_into("<I", image, at("selector"), entry["method"])
        struct.pack_into("<I", image, at("uart"), 1)
        (folder / "image.bin").write_bytes(image)
        return folder / "image.bin", dict(entry, trap=sym["session_trap"])
    if case["kind"] == "micro":
        return home / case["case"] / "vdot-perf.bin", home / case["case"]
    return home / case["case"] / "image.bin", home / case["case"] / "expected.txt"


def judge_selector(text, entry):
    need(f"HIT GOOD TRAP at pc = 0x{entry['trap']:x}" in text, "没有停在预期的结束地址")
    rows = [l.strip() for l in text.splitlines() if l.lstrip().startswith("LAB")]
    need(len(rows) == entry["rows"] == len(entry["records"]), "输出记录数量不符")
    out = []
    for line, ref in zip(rows, entry["records"]):
        need(re.fullmatch(r"LAB( [0-9a-f]{1,16}){12}", line), "输出记录格式损坏")
        row = [int(x, 16) for x in line.split()[1:]]
        need(row[:2] == list(ref[:2]) and row[6:] == list(ref[6:]), "计算结果与参考模型不一致")
        need(row[5] == ref[5] and row[3] == ref[3], "测量窗口的退休指令数与参考模型不一致")
        need(0 < row[4] < 80_000_000, "周期数超出合理范围")
        out.append(dict(tag=row[6:9], cycles=row[4], instructions=row[5], setup_cycles=row[2], fields=row))
    return out


_checker = None


def checker():
    global _checker
    if _checker is None:
        import sys
        folder = ROOT / "team/workloads/unified-vdot"
        sys.path.insert(0, str(folder))
        spec = importlib.util.spec_from_file_location("unified_check", folder / "check.py")
        _checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_checker)
    return _checker


def judge_micro(text, stderr, home):
    """沿用比赛版微基准的窗口定义：逐条核对退休指令、计数器采样与串口输出。"""
    k = checker()
    manifest = load(home / "data/manifest.json")
    try:
        events = k.parse_events(stderr)
        rows = k.trace_windows(events, manifest, k.elf_kernels(home / "vdot-perf.elf"))
        k.check_uart(text, manifest, rows)
    except Failure:
        raise
    except Exception as exc:
        raise Failure(f"微基准核对失败：{exc}") from exc
    keep = ("scenario", "method", "phase", "repeat", "dataset", "n", "dots", "cycles", "instructions")
    return [{q: r[q] for q in keep} for r in rows]


def judge_golden(text, expected):
    want = expected.read_text().splitlines()
    lines = [l for l in (l.strip() for l in text.splitlines()) if l]
    prefix = re.match(r"[A-Z]+", want[0])
    if prefix:                                     # 程序的每行输出都带同一前缀
        got = [l for l in lines if l.startswith(prefix.group(0))]
    else:                                          # 否则从首行起连续比较
        need(want[0] in lines, "程序没有输出预期的首行")
        start = lines.index(want[0])
        got = lines[start:start + len(want)]
    need(got == want, "程序输出与预期文本不一致")
    return []


def execute(case, core, emu, ref, digests, fresh):
    folder = WORK / "results" / core / case["name"]
    folder.mkdir(parents=True, exist_ok=True)
    image, truth = prepare(case, folder)
    identity = dict(emu=digests["emu"], reference=digests["reference"], image=sha(image), flash=digests["flash"])
    done = folder / "result.json"
    if not fresh and done.exists():
        old = load(done)
        if old["identity"] == identity and old["status"] == "PASS":
            return old, True
    need(not stopping.is_set(), "已中断")
    done.unlink(missing_ok=True)
    cmd = [emu, "-i", image, f"--flash={FLOW/'guests/boot.bin'}", "--ram-size=128MB", f"--diff={ref}",
           f"--max-cycles={case.get('max_cycles', 80_000_000)}", "--seed=1", "--log-end=0", "--no-snapshot"]
    began = time.time()
    with (folder / "stdout.log").open("wb") as o, (folder / "stderr.log").open("wb") as x:
        p = subprocess.Popen(list(map(str, cmd)), cwd=folder, stdout=o, stderr=x,
                             env=dict(os.environ, OMP_NUM_THREADS="1"))
        with lock:
            children.add(p)
        code = p.wait()
        with lock:
            children.discard(p)
    result = dict(core=core, suite=case["suite"], case=case["case"], identity=identity, exit_code=code,
                  seconds=round(time.time() - began, 1), finished=time.strftime("%Y-%m-%d %H:%M:%S"),
                  command=" ".join(map(str, cmd)))
    text = ANSI.sub("", (folder / "stdout.log").read_text(encoding="utf-8", errors="replace"))
    stderr = (folder / "stderr.log").read_text(encoding="utf-8", errors="replace")
    try:
        need(not stopping.is_set(), "已中断")
        problem = BAD.search(text) or BAD.search(stderr)
        need(not problem, f"仿真日志出现 {problem.group(0) if problem else ''}")
        need(code == 0, f"仿真器返回 {code}")
        need(text.count("Difftest enabled.") == 1 and text.count("HIT GOOD TRAP") == 1, "DiffTest 未启用或没有正常结束")
        total = re.search(r"Guest cycle spent: ([\d,]+)", text) or re.search(r"Guest cycle spent: ([\d,]+)", stderr)
        result["total_cycles"] = int(total.group(1).replace(",", "")) if total else None
        judge = {"selector": lambda: judge_selector(text, truth), "micro": lambda: judge_micro(text, stderr, truth),
                 "golden": lambda: judge_golden(text, truth)}[case["kind"]]
        result.update(records=judge(), status="PASS")
    except Failure as exc:
        result.update(status="FAIL", error=str(exc))
    save(done, result)
    return result, False


def stop(*_):
    stopping.set()
    with lock:
        for p in children:
            p.terminate()


def wave(core, name, out):
    """用可输出波形的仿真器重跑一条用例，写出 FST。"""
    c = config()
    folder = WORK / "cores" / core
    need((folder / "emu").exists(), f"还没有编译 {core}，请先运行 flow/vdot build {core}")
    case = next((x for x in expand([name.split("/")[0]]) if x["name"] == name), None)
    need(case, f"没有用例 {name}")
    unpack_guests([case["guest"]])
    target = Path(out or WORK / "wave" / (name.replace("/", "-") + ".fst")).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    image, _ = prepare(case, target.parent)
    ref = WORK / "reference" / c["cores"][core]["reference"] / "reference.so"
    cmd = [folder / "emu", "-i", image, f"--flash={FLOW/'guests/boot.bin'}", "--ram-size=128MB", f"--diff={ref}",
           f"--max-cycles={case.get('max_cycles', 80_000_000)}", "--seed=1", "--no-snapshot", "--dump-wave", f"--wave-path={target}"]
    print(f"{core} 运行 {name}，波形写入 {target}", flush=True)
    log = target.with_suffix(".log")
    with log.open("wb") as f:
        code = subprocess.run(list(map(str, cmd)), stdout=f, stderr=subprocess.STDOUT).returncode
    text = ANSI.sub("", log.read_text(encoding="utf-8", errors="replace"))
    need(code == 0 and "HIT GOOD TRAP" in text and not BAD.search(text), f"运行没有正常结束，见 {log}")
    print(f"完成：{target}（{target.stat().st_size/1e6:.0f} MB）")
    return 0


def headline(r):
    if r["status"] != "PASS":
        return r["error"]
    rows = r["records"]
    if len(rows) == 1 and "cycles" in rows[0]:
        return f"{rows[0]['cycles']:,} 周期"
    return f"{len(rows)} 个测量窗口" if rows else "输出与参考一致"


def run(core, names, jobs=None, fresh=False, only=None):
    c = config()
    folder = WORK / "cores" / core
    need((folder / "emu").exists(), f"还没有编译 {core}，请先运行 flow/vdot build {core}")
    emu, ref = folder / "emu", WORK / "reference" / c["cores"][core]["reference"] / "reference.so"
    need(ref.exists(), "缺少参考模型，请重新运行 flow/vdot build " + core)
    need(sha(emu) == load(folder / "build.json")["sha256"], "仿真器与构建记录不符，请重新编译")
    cases = [x for x in expand(names) if not only or only in x["name"]]
    skipped = [x for x in cases if not set(x.get("requires", {}).get(x["case"], [])) <= set(c["cores"][core]["features"])]
    cases = [x for x in cases if x not in skipped]
    for x in skipped:
        print(f"  [跳过] {x['name']:<34} 该硬件变体未开启所需指令")
    need(cases, "没有可运行的用例")
    unpack_guests(dict.fromkeys(x["guest"] for x in cases))
    digests = dict(emu=sha(emu), reference=sha(ref), flash=sha(FLOW / "guests/boot.bin"))
    jobs = jobs or max(1, min(cpus(), int(memory_budget() // 0.5), len(cases)))
    print(f"{core}：{len(cases)} 条用例，同时运行 {jobs} 个，结果写入 {tidy(WORK/'results'/core)}", flush=True)
    cases.sort(key=lambda x: -x.get("weight", 1))
    previous = signal.signal(signal.SIGTERM, stop)
    failed, began = 0, time.time()

    def one(case):
        r, cached = execute(case, core, emu, ref, digests, fresh)
        with lock:
            print(f"  [{'通过' if r['status']=='PASS' else '失败'}] {case['name']:<34} {headline(r)}"
                  f"  ({'已有结果' if cached else str(round(r['seconds'])) + ' 秒'})", flush=True)
        return r["status"] != "PASS"
    try:
        with ThreadPoolExecutor(jobs) as pool:
            futures = [pool.submit(one, x) for x in cases]
            try:
                failed = sum(f.result() for f in futures)
            except BaseException:
                stop()
                for f in futures:
                    f.cancel()
                raise
    finally:
        signal.signal(signal.SIGTERM, previous)
    print(f"{len(cases)-failed}/{len(cases)} 通过，用时 {(time.time()-began)/60:.1f} 分钟")
    return 1 if failed else 0


def demo(core, pause):
    """录屏流程：逐步展示版本、指令、实时仿真和已测结果。"""
    import report

    def step(n, title):
        print(f"\n{'=' * 72}\n第 {n} 步  {title}\n{'=' * 72}", flush=True)

    def wait():
        if pause:
            input("\n按回车继续…")

    c = config()
    folder = WORK / "cores" / core
    need((folder / "emu").exists(), f"还没有编译 {core}，请先运行 flow/vdot build {core}")
    b = load(folder / "build.json")
    step(1, "版本与硬件变体")
    print(f"  仓库提交    {git('rev-parse', 'HEAD')}\n  硬件变体    {core}：{c['cores'][core]['title']}")
    print(f"  src 目录树  {b['identity']['source']['src']}\n  仿真器      SHA-256 {b['sha256']}\n  编译时间    {b['finished']}，用时 {b['seconds']/60:.0f} 分钟")
    wait()
    step(2, "vdot.vv 的指令编码与硬件实现")
    base = ROOT / "src/main/scala/xiangshan/backend"
    for name, words in (("decode/isa/bitfield/RiscvInst.scala", ("VDOT",)), ("decode/Instructions.scala", ("VDOT",)),
                        ("fu/wrapper/VIMacU.scala", ("VDotFold",)), ("fu/wrapper/VDotMac.scala", ("class ",))):
        for i, line in enumerate((base / name).read_text(encoding="utf-8").splitlines(), 1):
            if any(w in line for w in words):
                print(f"  {name}:{i}: {line.strip()[:110]}")
    wait()
    step(3, "现场仿真：三类基础测试、微基准自检、指令交错、8×32 矩阵（全部开启 DiffTest）")
    code = run(core, ["smoke"], fresh=True)
    need(code == 0, "现场仿真没有全部通过")
    for name in ("dot8", "dot16"):
        path = WORK / "results" / core / "basic" / name / "stdout.log"
        if path.exists():
            print()
            for line in ANSI.sub("", path.read_text(encoding="utf-8", errors="replace")).splitlines():
                if any(k in line for k in ("BASIC", "Difftest enabled", "HIT GOOD TRAP")):
                    print("  仿真输出 | " + line.replace("BASIC ", "").strip())
    wait()
    step(4, "完整测试与性能结果（读取已有记录）")
    s = [report.summarize(n) for n in c["cores"]]
    print(report.markdown([x for x in s if x["tests"]], c, report.costs(c["cores"])))
    return 0

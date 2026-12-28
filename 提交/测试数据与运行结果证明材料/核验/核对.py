"""离线核对本材料的全部数据。只需要 Python 3.10 或更高版本，不联网，不启动仿真，不改动任何文件。

用法（在材料根目录）：
    python 核验/核对.py                       核对全部数据
    python 核验/核对.py --reports 目录        另外核对三份分册及仓库合订本是否与审核记录相符
"""
import argparse, collections, csv, hashlib, io, json, re, sys, tarfile
from pathlib import Path
from statistics import mean

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REF, DATA, WAVE = ROOT / "附_仓库参考文件", ROOT / "9_逐项数据表", ROOT / "3_波形"
FLOW, FRESH, OTHER = REF / "flow", ROOT / "7_全新环境复现", ROOT / "8_另一台电脑复现"
EVID = REF / "team/submission/latex-v1/evidence/final-20261224"
MANIFEST = HERE / "文件清单.json"
HW = {"final": "决赛版", "contest": "选拔赛版"}
SCENE = {"single": "单次点积", "chain": "依赖链", "batch": "独立批量", "stream": "数据流"}
METHOD = {"vdot": "dot8", "rvv": "标准 RVV"}
PHASE = {"first": "首次", "warmup": "预热", "measured": "正式"}
SUITE = {"basic": "三类基础测试", "exceptions": "合法与非法用例", "functional": "微基准功能检查", "mixed": "混合指令", "vecmix": "随机指令", "performance": "四项微基准",
         "c8": "8×32 矩阵", "gemv": "真实权重矩阵", "stream": "数据流的软件优化", "ports": "端口混合", "llm-dot8": "语言模型首词", "llm-dot16": "语言模型首词",
         "smoke-micro": "快速检查", "smoke-kernel": "快速检查", "smoke-mixed": "快速检查", "hello": "hello 与向量加法"}
KERNEL = {"c8/rvv": "标准 RVV", "c8/dot8": "dot8，选拔赛版软件", "c8/offset": "dot8，优化后的软件", "c8/dot16": "dot16",
          "stream/rvv": "标准 RVV，每次一对", "stream/dot8": "dot8，每次一对", "stream/rvvflat": "标准 RVV，每次八对", "stream/rvvequal": "标准 RVV，每次八对，加载和存储次数与 dot8 相同", "stream/flat": "dot8，每次八对",
          "gemv/fr": "标准 RVV，逐段归约", "gemv/pq": "标准 RVV，两段合并归约", "gemv/rvv": "标准 RVV，与 dot16 相同的数据布局", "gemv/ta": "dot8，选拔赛版软件", "gemv/stock8": "dot8，优化后的软件", "gemv/packed": "dot16",
          "llm-dot8/fr": "标准 RVV，逐段归约", "llm-dot8/ta": "dot8，选拔赛版软件", "llm-dot8/stock8": "dot8，优化后的软件", "llm-dot16/pq": "标准 RVV，两段合并归约", "llm-dot16/next_logits": "dot16", "llm-dot16/next_greedy": "dot16，只求首词"}
PORTS = ["空调用", "全部 dot8", "全部 VMUL", "全部 VADD", "dot8 与 VMUL 1:3", "dot8 与 VMUL 3:1", "dot8 与 VMUL 交替", "dot8 与 VMUL 分段", "dot8 与 VADD 交替", "dot8 与 VADD 分段", "VMUL 与 VADD 交替", "VMUL 与 VADD 分段"]


def check(ok, what):
    if not ok: raise SystemExit(f"[不一致] {what}")


def say(what, detail): print(f"[通过] {what}：{detail}")
def read(p): return json.loads(Path(p).read_bytes())
def sha(b): return hashlib.sha256(b).hexdigest()


def meaning(key):
    """把结果表中的指标名写成中文。"""
    hw, group, rest = key.split("/", 2)
    if group == "micro": s, m = rest.split("/"); text = f"四项微基准，{SCENE[s]}，{METHOD[m]}"
    elif group == "ports": text = f"端口混合，{rest}"
    elif group == "app": s, c, m = rest.split("/"); text = f"语言模型首词，{KERNEL[s + '/' + c]}，{'前向计算' if m == 'forward' else '初始化'}"
    else:
        s, c = rest.split("/"); n = re.sub(r"(288|768)$", "", c) if s == "gemv" else c
        text = f"{SUITE[s]}{f'，288 行 × {c[-3:]} 列' if s == 'gemv' else ''}，{KERNEL[s + '/' + n]}"
    return f"{HW[hw]}，{text}"


def files(write):
    """文件没有缺失、多余或改动；取自比赛仓库的文件与标签版本的索引逐项相符。"""
    now = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in sorted(ROOT.rglob("*")) if p.is_file() and p != MANIFEST and "__pycache__" not in p.parts}
    if write: MANIFEST.write_bytes((json.dumps(now, ensure_ascii=False, indent=1) + "\n").encode())
    want = read(MANIFEST); bad = sorted(k for k in set(now) | set(want) if now.get(k) != want.get(k))
    check(not bad, "文件缺失、多余或改动：" + "、".join(bad[:8]) + (f" 等 {len(bad)} 个" if len(bad) > 8 else ""))
    say("文件完整性", f"{len(now)} 个文件的 SHA-256 与清单一致")
    repo = read(HERE / "仓库文件索引.json")
    for name, blob in repo["文件"].items():
        b = (ROOT / name).read_bytes(); check(hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest() == blob, f"与仓库不同：{name}")
    covered = {k for k in now if re.match(r"[1-7]_|附_仓库参考文件/", k)}; check(covered == set(repo["文件"]), "仓库文件索引不完整：" + "、".join(sorted(covered ^ set(repo["文件"]))[:5]))
    check(repo["标签"] == read(HERE / "审核记录.json")["标签"] == "cie2026-final", "决赛标签不一致")
    say("仓库文件索引", f"{len(repo['文件'])} 个文件与标签 {repo['标签']} 的索引一致")


def sources():
    """三个环境的运行记录：{环境: {硬件/测试/程序: (结果, 输出)}}。"""
    out = {}
    for env, base in (("正式测量", ROOT / "1_运行记录"), ("全新系统", FRESH), ("另一台电脑", OTHER)):
        out[env] = {}
        for f in sorted(base.glob("*/*/*/result.json")):
            log = f.with_name("stdout.log"); out[env][f.parent.relative_to(base).as_posix()] = (read(f), log.read_bytes() if log.exists() else None)
    for env, arc in (("正式测量", FLOW / "results/raw.tar.xz"), ("另一台电脑", OTHER / "raw.tar.xz")):   # 展开的记录与原始归档相同
        with tarfile.open(arc) as t:
            names = {n[:-12] for n in t.getnames() if re.fullmatch(r"(final|contest)/[^/]+/[^/]+/result\.json", n)}; check(names == set(out[env]), f"{env}：记录与归档的用例不同")
            for k in names:
                a, b = out[env][k][0], json.load(t.extractfile(k + "/result.json")); check({x: a[x] for x in a if x != "command"} == {x: b[x] for x in b if x != "command"}, f"{env}：{k} 与归档不同")
    return out


def runs(src, write):
    """每条用例都通过并打开了 DiffTest；重新计算全部周期。"""
    want = {"正式测量": {"final": 65, "contest": 34}, "全新系统": {"final": 60}, "另一台电脑": {"final": 60}}
    index = [["环境", "硬件", "测试", "测试目录", "程序", "状态", "完成时间", "指令数", "周期数", "仿真总周期", "仿真器 SHA-256", "参考模型 SHA-256", "程序镜像 SHA-256", "记录位置"]]
    wins = [["环境", "硬件", "程序", "场景", "实现", "数据组", "阶段", "轮次", "点积次数", "周期", "指令数"]]
    other = [["环境", "硬件", "测试", "测试目录", "程序", "记录序号", "计入结果", "周期", "指令数", "初始化周期", "原始字段"]]
    shard = [["环境", "程序", "执行", "通过", "失败", "用例编号（X 开头为非法用例）"]]
    values, emus = {}, {}
    for env, cases in src.items():
        groups, ids = collections.defaultdict(list), set(); check(collections.Counter(k.split("/")[0] for k in cases) == want[env], f"{env}：用例数")
        for k, (r, log) in cases.items():
            hw, suite, case = k.split("/"); i = r["identity"]; perf = ("", ""); at = f"{env} {k}"
            check((r["core"], r["suite"], r["case"]) == (hw, suite, case) and r["status"] == "PASS" and r["exit_code"] == 0 and "--diff=" in r["command"], at); emus.setdefault((env, hw), set()).add(i["emu"])
            if log is not None:
                txt = log.decode(); check("Difftest enabled" in txt and "HIT GOOD TRAP" in txt and not re.search(r"ABORT|HIT BAD TRAP|different at pc|Difftest disabled", txt), at)
                perf = re.search(r"instrCnt = (\d+), cycleCnt = (\d+)", txt).groups(); check(int(re.search(r"Guest cycle spent: (\d+)", txt)[1]) == r["total_cycles"], at)
                if suite == "exceptions":
                    c = [x for x in re.findall(r"VDOT_PACKED id=(\S+) result=PASS", txt) if x[0] != "H"]; plan, done, ok, bad = map(int, re.search(r"planned=(\d+) executed=(\d+) passed=(\d+) failed=(\d+)", txt).groups())
                    check(plan == done == ok == len(c) and bad == 0, at); ids.update(c); shard.append([env, case, done, ok, bad, " ".join(c)])
                if suite == "basic": check(f"共 {4 if case == 'dot8' else 3} 组，错误 0" in txt, at)
            index.append([env, HW[hw], SUITE[suite], suite, case, "通过", r["finished"], *perf, r["total_cycles"], i["emu"], i["reference"], i["image"], {"正式测量": "1_运行记录/", "全新系统": "7_全新环境复现/", "另一台电脑": "8_另一台电脑复现/"}[env] + k])
            for j, x in enumerate(r["records"]):
                if suite == "performance":
                    wins.append([env, HW[hw], case, SCENE[x["scenario"]], METHOD[x["method"]], x["dataset"], PHASE[x["phase"]], x["repeat"], x["dots"], x["cycles"], x["instructions"]])
                    if x["phase"] == "measured": groups[f"{hw}/micro/{x['scenario']}/{x['method']}"].append(x["cycles"])
                    continue
                key, use, f = f"{hw}/kernels/{suite}/{case}", False, x.get("fields", [])
                if suite == "c8" and j > 0: groups[key].append((x["cycles"], f[7])); use = True
                elif suite == "stream" and f[7] >= 2 or suite == "gemv" and j == 0: groups[key].append(x["cycles"]); use = True
                elif suite == "ports" and f[8] >= 1: groups[f"{hw}/ports/{PORTS[f[7]]}"].append(x["cycles"]); use = True
                elif suite.startswith("llm-") and j == 0:
                    for m, c in (("forward", "cycles"), ("setup", "setup_cycles")): groups[f"{hw}/app/{suite}/{case}/{m}"].append(x[c])
                    use = True
                other.append([env, HW[hw], SUITE[suite], suite, case, j, "是" if use else "否", x["cycles"], x["instructions"], x.get("setup_cycles", ""), " ".join(map(str, f))])
        if ids: check(len(ids) == 1341 and sum(x[0] == "X" for x in ids) == 37, f"{env}：合法与非法用例数")
        values[env] = {}
        for k, g in groups.items():
            if "/c8/" in k: check(sum(n for _, n in g) == 192, k); values[env][k] = sum(c for c, _ in g) / 192
            else: check("/micro/" not in k or len(g) == 12, k); values[env][k] = mean(g)
    a, b, c = (values[e] for e in ("正式测量", "全新系统", "另一台电脑"))
    say("运行记录", "正式测量 决赛版 65/65、选拔赛版 34/34，全新系统 60/60，另一台电脑 60/60；全部打开 DiffTest 并通过")
    say("合法与非法用例", "1,304 个合法用例、37 个非法用例，编号无重复计数")
    check(a == read(FLOW / "expected.json")["cycles"] and len(a) == 91, "91 项周期")
    for p, v in ((ROOT / "2_汇总数据/results.csv", a), (FRESH / "results.csv", b), (OTHER / "report/results.csv", c)):
        with p.open(encoding="utf8") as f: check({r["metric"]: float(r["cycles"]) for r in csv.DictReader(f)} == v, p.name)
    say("周期数据", "91 项由原始记录重新计算，与结果表逐项相同")
    for v in (b, c): check(len(v) == 41 and all(a[k] == x for k, x in v.items()), "复现的周期")
    check(all(len(v) == 1 for v in emus.values()) and len({next(iter(emus[e, "final"])) for e in src}) == 3, "三个环境应使用三个不同的仿真器")
    say("复现", "三个环境的仿真器各不相同；两次复现各 41 项周期，与正式测量逐项相同")
    rows = [["指标", "含义", "正式测量", "全新系统", "另一台电脑", "核对结果"]] + [[k, meaning(k), a[k], b.get(k, "未重测"), c.get(k, "未重测"), "三个环境相同" if k in b else "只在正式测量中运行"] for k in sorted(a)]
    for name, t in (("整核运行索引.csv", index), ("微基准全部窗口.csv", wins), ("计算核与应用记录.csv", other), ("异常测试分片.csv", shard), ("周期逐项核对.csv", rows)): table(name, t, write)
    return wins


def table(name, rows, write):
    buf = io.StringIO(); csv.writer(buf, lineterminator="\n").writerows(rows); b = buf.getvalue().encode("utf-8-sig")
    if write: (DATA / name).write_bytes(b)
    check((DATA / name).read_bytes() == b, name)


def intervals(wins):
    """依赖链：相邻两次计算的提交间隔，与微基准窗口逐一对应。"""
    want = {(w[5], w[4], w[7]): w[9] for w in wins[1:] if w[0] == "正式测量" and w[1] == "决赛版" and w[3] == "依赖链" and w[6] == "正式"}; seen = set()
    f = ROOT / "1_运行记录/依赖链提交间隔.csv"; check(f.read_bytes() == (EVID / "chain-commit-intervals.csv").read_bytes(), "提交间隔的两份副本")
    with f.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["阶段"] != "正式": continue
            m = "dot8" if r["写法"] == "dot8" else "标准 RVV"; k = (int(r["数据组"]), m, int(r["轮次"])); check(k not in seen and want.get(k) == int(r["窗口总周期"]), f"提交间隔 {k}"); seen.add(k)
            n, span = int(r["次数"]), int(r["最后一次提交"]) - int(r["第一次提交"]); h = [tuple(map(int, p.split("×"))) for p in r["间隔分布"].split()]
            check(n == 256 and sum(q for _, q in h) == 255 and sum(g * q for g, q in h) == span and span / 255 == float(r["平均间隔"]) == (7 if m == "dot8" else 21), f"提交间隔 {k}")
    check(seen == set(want) and len(seen) == 24, "提交间隔的窗口数"); say("依赖链", "24 次正式测量，dot8 平均每 7 个周期提交一次，标准 RVV 为 21 个周期")


def vcd(name, unit):
    """读入波形，返回 取值(信号, 周期)。"""
    names, scope, hist, t = {}, [], collections.defaultdict(list), 0
    for line in (WAVE / name).read_text(encoding="utf8").splitlines():
        p = line.split()
        if line.startswith("$scope"): scope.append(p[2])
        elif line.startswith("$upscope"): scope.pop()
        elif line.startswith("$var"): names[p[3]] = (scope[-1] + "/" if p[4] == "fullProducts" else "") + p[4]
        elif line.startswith("#"): t = int(line[1:])
        elif line[:1] == "b": hist[names[p[1]]].append((t, int(p[0][1:], 2)))
        elif line[:1] in ("0", "1"): hist[names[line[1:]]].append((t, int(line[0])))
    return lambda s, c: next((v for q, v in reversed(hist[s]) if q <= c * unit), None)


def waves(write):
    rows = [["指令", "输入周期", "结果周期", "提交周期", "源操作数 0", "源操作数 1", "低 8 个乘积", "高 8 个乘积", "结果", "PC", "机器字", "ROB 编号", "目的物理寄存器", "目的寄存器"]]; H = lambda v: f"0x{v:032x}"
    v, (i, o, c) = vcd("vadd.vcd", 10), (20028, 20029, 20034); x, y, z = v("vs2_data", i), v("vs1_data", i), v("result", o); b = lambda q, j: q >> 8 * j & 255
    check(v("in_valid", i) and v("out_valid", o) and v("commit_valid", c) and all(v("cycle", q) == q for q in (i, o, c)), "vadd 的时刻"); check(v("out_rob", o) == v("commit_rob", c) and v("out_pdest", o) == v("commit_pdest", c) and v("commit_instr", c) == 0x021101D7, "vadd 的指令对应关系")
    check(all(b(z, j) == (b(x, j) + b(y, j)) % 256 == 9 for j in range(8)), "vadd 的结果"); rows.append(["vadd.vv", i, o, c, H(x), H(y), "", "", H(z), f"0x{v('commit_pc', c):08x}", "0x021101d7", v("commit_rob", c), v("commit_pdest", c), f"v{v('commit_vd', c)}"])
    s8 = lambda q: (q + 128) % 256 - 128
    for n, i, o, c, word in ((8, 14434, 14436, 14441, 0x0294050B), (16, 22124, 22126, 22133, 0x0E94050B)):
        v = vcd(f"basic-dot{n}.vcd", 1); x, y, z = v("io_in_bits_data_src_0", i), v("io_in_bits_data_src_1", i), v("io_out_bits_res_data", o); lo, hi = v("vimacs_0/fullProducts", o), v("vimacs_1/fullProducts", o)
        check(v("io_in_valid", i) and v("io_out_valid", o) and v("io_out_bits_ctrl_vecWen", o) and v("io_valid", c) and v("io_vecwen", c), f"dot{n} 的时刻"); check(v("io_out_bits_ctrl_robIdx_value", o) == v("io_robIdx", c) and v("io_out_bits_ctrl_pdest", o) == v("io_wpdest", c) and v("io_instr", c) == word and v("io_wdest", c) == 10, f"dot{n} 的指令对应关系")
        p = [s8(b(x, j)) * s8(b(y, j)) for j in range(16)]; check([(lo | hi << 128) >> 16 * j & 65535 for j in range(16)] == p and sum(p[:n]) == z and p[:n] == [k * k for k in range(1, n + 1)], f"dot{n} 的乘积与结果")
        rows.append([f"dot{n}", i, o, c, H(x), H(y), H(lo), H(hi), H(z), f"0x{v('io_pc', c):08x}", f"0x{word:08x}", v("io_robIdx", c), v("io_wpdest", c), "v10"])
    table("波形事件.csv", rows, write); say("波形", "vadd.vv 1 个周期、dot8 和 dot16 2 个周期得到结果；由波形中的操作数重新计算，结果相同")


def cost(write):
    rows = [["硬件", "执行单元", "面积（μm²）", "触发器", "时序裕量（ns）"]]
    for hw in ("contest", "final"):
        for u in ("VFEX0", "VFEX4", "VFEX2"):
            x = read(EVID / f"vfex2/{hw}.json") if u == "VFEX2" else read(ROOT / f"4_面积与时序/{hw}/{u}/result.json"); u == "VFEX2" or check(x == read(FLOW / "results/results.json")["cost"][hw][u], f"{hw} {u}"); rows.append([HW[hw], u, x["area"], x["flops"], x["slack_ns"]])
    a = {(r[0], r[1]): r for r in rows[1:]}; s = lambda h, k: a[h, "VFEX0"][k] + a[h, "VFEX4"][k]; table("面积与时序.csv", rows, write)
    check(f"{100 * (s('决赛版', 2) / s('选拔赛版', 2) - 1):.2f}" == "-1.80" and s("选拔赛版", 3) - s("决赛版", 3) == 1341, "面积变化"); say("面积与时序", "VFEX0 与 VFEX4 的面积合计减小 1.80%，触发器减少 1,341 个")


def errors():
    good, bad = ((ROOT / "5_错误检出" / n).read_text(encoding="utf8") for n in ("正常参考模型.txt", "参考模型改错后.txt")); check("错误 0" in good and "HIT GOOD TRAP" in good and "v10_high different" in bad and "ABORT" in bad, "错误检出日志"); say("错误检出", "参考模型正常时通过，改错后 DiffTest 报告差别并终止")


def reports(folder):
    for name, r in read(HERE / "审核记录.json")["技术报告"].items():
        p = folder / name; check(p.is_file() and sha(p.read_bytes()) == r["SHA-256"], f"技术报告：{name}")
    say("技术报告", "三份分册和仓库合订本与审核记录一致")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="离线核对本材料的全部数据"); ap.add_argument("--reports", type=Path, metavar="目录", help="四份技术报告 PDF 所在的目录"); ap.add_argument("--write", action="store_true", help="仅供制作者使用：重新生成数据表和文件清单")
    a = ap.parse_args()
    try:
        src = sources(); w = runs(src, a.write); intervals(w); waves(a.write); cost(a.write); errors(); files(a.write); a.reports and reports(a.reports); print("全部通过")
    except FileNotFoundError as e:
        sys.exit(f"[不一致] 缺少文件：{e.filename}")

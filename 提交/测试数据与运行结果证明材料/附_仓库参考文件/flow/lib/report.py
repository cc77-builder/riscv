"""把 work/results 下的原始结果汇总为表格。只读结果文件，不重新计算或修补数据。"""
from collections import defaultdict
import csv
import json
from pathlib import Path
import platform
import statistics

from common import FLOW, WORK, config, load, need, save, tidy

SCENARIOS = {"single": "单次点积", "chain": "256 次依赖链", "batch": "128 次独立点积", "stream": "64 对流式"}
CASES = {
    "c8": {"rvv": "标准 RVV", "dot8": "选拔赛版 dot8", "offset": "优化后 dot8", "dot16": "dot16 扩展"},
    "stream": {"rvv": "标准 RVV", "dot8": "选拔赛版 dot8", "rvvflat": "RVV 八对展开", "rvvequal": "RVV 八对，访存次数相同",
               "flat": "dot8 八对展开"},
    "gemv": {"rvv": "标准 RVV，与 dot16 相同布局", "pq": "标准 RVV，两段合并归约", "fr": "标准 RVV，逐段归约（选拔赛版写法）", "ta": "选拔赛版 dot8", "stock8": "优化后 dot8", "packed": "dot16 扩展"},
    "llm": {"pq": "标准 RVV，两段合并归约", "fr": "标准 RVV，逐段归约（选拔赛版写法）", "ta": "选拔赛版 dot8", "stock8": "优化后 dot8", "next_logits": "dot16 扩展，完整分数",
            "next_greedy": "dot16 扩展，贪心解码"}}
PORTS = ["空调用", "全部 dot8", "全部 VMUL", "全部 VADD", "dot8 与 VMUL 1:3", "dot8 与 VMUL 3:1", "dot8 与 VMUL 交替",
         "dot8 与 VMUL 分段", "dot8 与 VADD 交替", "dot8 与 VADD 分段", "VMUL 与 VADD 交替", "VMUL 与 VADD 分段"]


def collect(core):
    found = {}
    for p in sorted((WORK / "results" / core).glob("*/*/result.json")):
        r = load(p)
        found[f"{r['suite']}/{r['case']}"] = r
    return found


def micro(results):
    """每个格子是 3 组数据 × 4 个正式窗口的平均周期。"""
    groups = defaultdict(list)
    for key, r in results.items():
        if r["suite"] == "performance" and r["status"] == "PASS":
            for x in r["records"]:
                if x["phase"] == "measured":
                    groups[x["scenario"], x["method"]].append(x["cycles"])
    return {k: dict(mean=statistics.mean(v), min=min(v), max=max(v)) for k, v in groups.items() if len(v) == 12}


def kernel_cycles(r):
    """返回该用例的代表周期数。首个窗口含冷启动，不计入均值。"""
    rows = r["records"]
    if r["suite"] == "c8":
        return sum(x["cycles"] for x in rows[1:]) / sum(x["fields"][7] for x in rows[1:])
    if r["suite"] == "stream":
        return statistics.mean(x["cycles"] for x in rows if x["fields"][7] >= 2)
    return rows[0]["cycles"]


def summarize(core):
    results = collect(core)
    ok = {k: r for k, r in results.items() if r["status"] == "PASS"}
    out = dict(core=core, passed=len(ok), failed=sorted(set(results) - set(ok)),
               identity=load(WORK / "cores" / core / "build.json") if (WORK / "cores" / core / "build.json").exists() else None,
               micro={f"{s}/{m}": v for (s, m), v in sorted(micro(results).items())}, kernels={}, ports={}, app={},
               tests={k: r["status"] for k, r in results.items()})
    for key, r in ok.items():
        if r["suite"] in ("c8", "stream", "gemv"):
            out["kernels"][key] = kernel_cycles(r)
        elif r["suite"] == "ports":
            g = defaultdict(list)
            for x in r["records"]:
                if x["fields"][8] >= 1:
                    g[x["fields"][7]].append(x["cycles"])
            out["ports"] = {PORTS[k]: statistics.mean(v) for k, v in sorted(g.items())}
        elif r["suite"].startswith("llm"):
            x = r["records"][0]
            out["app"][key] = dict(forward=x["cycles"], setup=x["setup_cycles"], instructions=x["instructions"])
    return out


def costs(names):
    """读取 flow/vdot cost 的结果；两个执行单元都有才给合计。"""
    out = {}
    for n in names:
        units = {u: load(WORK / "cost" / n / u / "result.json") for u in ("VFEX0", "VFEX4")
                 if (WORK / "cost" / n / u / "result.json").exists()}
        if units:
            out[n] = units
    return out


def cost_table(found, c):
    if not found:
        return []
    total = lambda n, k: sum(u[k] for u in found[n].values()) if n in found and len(found[n]) == 2 else None
    slack = lambda n, u: f"{found[n][u]['slack_ns']:+.4f}" if u in found[n] else "未测"
    rows = [[f"`{n}`", c["cores"][n]["title"], num(total(n, "area")), "—" if n == "contest" else change(total("contest", "area"), total(n, "area")),
             num(total(n, "flops")), slack(n, "VFEX0"), slack(n, "VFEX4")] for n in found]
    return ["## 执行单元面积与时序", "",
            "范围是 VFEX0 与 VFEX4 两个完整执行单元，不是整核。Nangate45 典型角，4 ns 周期，逻辑综合后、布局前估算，",
            "只用于相同条件下比较，不代表布局布线后的频率、面积或功耗。裕量为负表示该周期下时序不满足。", ""] + \
        table(["硬件", "说明", "面积合计 μm²", "比选拔赛版少", "触发器合计", "VFEX0 最差裕量 ns", "VFEX4 最差裕量 ns"], rows)


def num(x):
    if x is None:
        return "未测"
    return f"{x:,.0f}" if abs(x - round(x)) < 1e-9 else f"{x:,.2f}"


def change(before, after):
    return "—" if before is None or after is None else f"{(before-after)/before*100:+.2f}%"


def times(before, after):
    return "—" if before is None or after is None else f"{before/after:.3f}×"


def table(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * 1 + "---:|" * (len(head) - 1)] + \
           ["| " + " | ".join(map(str, r)) + " |" for r in rows] + [""]


RVV = ("rvv", "rvvflat", "rvvequal", "fr", "pq")


def fastest_rvv(names, values):
    """倍数一律相对测过的最快标准 RVV；还有没测的 RVV 写法时不给倍数。"""
    known = [k for k in names if k in RVV]
    return min(values[k] for k in known) if all(k in values for k in known) else None


def comparison(title, names, values, second=None):
    """一组同口径方法的对照表：相对最快 RVV 的倍数和相对选拔赛版的降幅。"""
    base, rows = fastest_rvv(names, values), []
    for key, label in names.items():
        if key in values:
            v = values[key]
            rows.append([label, num(v), times(base, v), change(values.get(second), v) if second else "—"])
    return [f"### {title}", ""] + table(["方法", "周期", "相对本表最快 RVV", "比选拔赛版少"], rows) if rows else []


def markdown(cores, c, area):
    lines = ["# vdot 实测结果", "", "本文件由 `flow/vdot report` 从原始运行记录生成，请勿手改。所有用例均开启 DiffTest。",
             "周期数来自 Verilator 整核仿真（MinimalConfig，单核，VLEN=128），不代表芯片频率。", ""]
    lines += ["## 测试对象", ""]
    rows = []
    for s in cores:
        i = s["identity"]
        rows.append([f"`{s['core']}`", c["cores"][s["core"]]["title"], s["passed"], len(s["failed"]),
                     f"`{i['sha256'][:16]}`" if i else "—", f"`{i['identity']['source']['src'][:12]}`" if i else "—"])
    lines += table(["变体", "说明", "通过", "失败", "仿真器 SHA-256", "src 目录树"], rows)
    for s in cores:
        if s["failed"]:
            lines += [f"**{s['core']} 失败用例：**" + "、".join(s["failed"]), ""]
    have = [s for s in cores if s["micro"]]
    if have:
        lines += ["## 四项微基准", "", "每格为 3 组数据 × 4 个正式窗口的平均周期。", ""]
        rows = []
        for sc in dict.fromkeys(k.split("/")[0] for s in have for k in s["micro"]):
            for s in have:
                v, r = s["micro"].get(sc + "/vdot"), s["micro"].get(sc + "/rvv")
                if v and r:
                    old = next((x["micro"].get(sc + "/vdot") for x in have if x["core"] == "contest"), None)
                    rows.append([SCENARIOS.get(sc, sc), f"`{s['core']}`", num(v["mean"]), num(r["mean"]),
                                 times(r["mean"], v["mean"]), change(old["mean"], v["mean"]) if old and s["core"] != "contest" else "—"])
        lines += table(["场景", "硬件", "vdot 周期", "同核 RVV 周期", "倍数", "比选拔赛版硬件少"], rows)
    lines += cost_table(area, c)
    for s in cores:
        k = s["kernels"]
        pick = lambda suite, tail="": {x.split("/")[1].removesuffix(tail): v for x, v in k.items()
                                       if x.startswith(suite + "/") and x.endswith(tail)}
        body = comparison("8×32 矩阵调用（192 次调用均值）", CASES["c8"], pick("c8"), "dot8")
        body += comparison("64 对流式点积（12 个窗口均值）", CASES["stream"], pick("stream"), "dot8")
        body += comparison("真实权重矩阵 K=288", CASES["gemv"], pick("gemv", "288"), "ta")
        body += comparison("真实权重矩阵 K=768", CASES["gemv"], pick("gemv", "768"), "ta")
        if body:
            lines += [f"## 计算核：`{s['core']}`", ""] + body
        if s["app"]:
            lines += [f"## TinyStories 15M 首词：`{s['core']}`", "",
                      "输入 BOS，单次前向。前向不含初始化；合计是初始化与前向之和，其中优化后 dot8 的初始化还包含建立两个会话，与 dot16 的初始化不宜直接比较。各方法输出已与参考逐位核对。",
                      "dot16 是自定义扩展，不属于赛题规定指令。两段合并归约 RVV 与 dot16 共用一份 ELF，其余三种共用另一份；同一份 ELF 生成的各个镜像只有方法选择值不同。12 月在旧核上测得，选拔赛版 dot8 在两份 ELF 中的周期相差 0.02%。",
                      "**倍数同时包含指令和软件的贡献。** 选拔赛版 dot8 与逐段归约 RVV 使用选拔赛版的模型软件；两段合并归约 RVV 另外把激活值量化改用向量指令；优化后 dot8 与 dot16 使用新的模型软件，",
                      "含重复权重行共享和紧凑布局，这些优化没有移植到 RVV。12 月在采用独立 dot16 单元的测试核上，其余软件不变、只替换矩阵计算方式，dot16 相对两段合并归约 RVV 为 1.20×；决赛版没有重测这一项。",
                      "贪心解码只求最高分的词，跳过部分输出，不能与完整分数的方法直接比较。", ""]
            app = {x.split("/")[1]: v for x, v in s["app"].items()}
            rows = []
            for key, label in CASES["llm"].items():
                if key in app:
                    a, total = app[key], lambda m: app[m]["forward"] + app[m]["setup"] if m in app else None
                    ta = app.get("ta", {}).get("forward")
                    fr = fastest_rvv(CASES["llm"], {k: v["forward"] for k, v in app.items()})
                    if key == "next_greedy":               # 输出要求不同，只列周期
                        rows.append([label, num(a["forward"]), "—", "—", num(total(key)), "—"])
                        continue
                    rows.append([label, num(a["forward"]), times(fr, a["forward"]), change(ta, a["forward"]), num(total(key)),
                                 change(total("ta"), total(key))])
            lines += table(["方法", "前向周期", "相对本表最快 RVV", "比选拔赛版少", "合计周期", "合计比选拔赛版少"], rows)
        if s["ports"]:
            lines += [f"## 执行端口混跑：`{s['core']}`", "", "除空调用外每窗 512 条向量运算。", ""]
            lines += table(["组合", "平均周期"], [[a, num(b)] for a, b in s["ports"].items()])
    return "\n".join(lines)


def flat(cores):
    """所有可比对的数值：{硬件/指标: 周期}。"""
    out = {}
    for s in cores:
        for k, v in s["micro"].items():
            out[f"{s['core']}/micro/{k}"] = v["mean"]
        for part in ("kernels", "ports"):
            out.update({f"{s['core']}/{part}/{k}": v for k, v in s[part].items()})
        for k, v in s["app"].items():
            out[f"{s['core']}/app/{k}/forward"] = v["forward"]
            out[f"{s['core']}/app/{k}/setup"] = v["setup"]
    return out


def report(out, check):
    c = config()
    cores = [s for s in (summarize(n) for n in c["cores"]) if s["tests"]]
    need(cores, "还没有任何结果，请先运行 flow/vdot run smoke")
    out = (out or WORK / "report").resolve()
    out.mkdir(parents=True, exist_ok=True)
    area = costs(c["cores"])
    (out / "RESULTS.md").write_text(markdown(cores, c, area) + "\n", encoding="utf-8")
    values = flat(cores)
    save(out / "results.json", dict(host=platform.platform(), cores=cores, cost=area))
    with (out / "results.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["metric", "cycles"])
        w.writerows(sorted(values.items()))
    print(f"报告：{tidy(out/'RESULTS.md')}\n数据：{tidy(out/'results.csv')}、{tidy(out/'results.json')}")
    bad = [f"{s['core']}: {n}" for s in cores for n in s["failed"]]
    if check:
        expected = load(FLOW / "expected.json")["cycles"]
        same = [k for k in values if k in expected and abs(values[k] - expected[k]) < 1e-6]
        differ = [k for k in values if k in expected and k not in same]
        extra = [k for k in values if k not in expected]
        print(f"与仓库记录比对：{len(same)} 项完全一致，{len(differ)} 项不同，{len(extra)} 项仓库无记录，"
              f"{len(set(expected)-set(values))} 项本机未测")
        for k in differ:
            print(f"  不同 {k}: 本机 {num(values[k])}，仓库 {num(expected[k])}")
        bad += differ
    for x in bad:
        print("  需要检查：" + x)
    return 1 if bad else 0

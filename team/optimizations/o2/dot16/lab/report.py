"""Build a comparison ledger from rechecked archives, never from prose or instruction estimates."""
from collections import defaultdict
from pathlib import Path
import argparse
import json
import math
import statistics
import stock_check
import model_kit
from bundle import verify
from area import recheck,byte_proof
from common import HERE,digest,pin,require,save
from compare_micro import compare,SCENARIOS

KIND={"stream-01":"64 对流式输入","stream-02":"64 对流式输入，等宽对照",
      "stream-03":"64 对流式输入，相同访存",
      "c8-04":"8 × 32 矩阵调用","gemv-02":"真实权重矩阵","bos-04":"TinyStories 15M 首词",
      "gemv-03":"原指令与扩展矩阵对照","gemv-04":"权重只读一遍的 dot8",
      "bos-05":"TinyStories 15M 原指令首词","ports-01":"向量执行端口混跑"}
SCENARIO={"single":"单次","chain":"256 次依赖","batch":"128 次独立","stream":"64 对流式"}
PORT_NAMES={"empty":"空调用","dot":"dot8","mul":"VMUL","add":"VADD",
            "dm25":"dot8 与 VMUL 1∶3","dm75":"dot8 与 VMUL 3∶1",
            "dm":"dot8 与 VMUL 交替","dm_split":"dot8 与 VMUL 分段",
            "da":"dot8 与 VADD 交替","da_split":"dot8 与 VADD 分段",
            "ma":"VMUL 与 VADD 交替","ma_split":"VMUL 与 VADD 分段"}
ORDER=("base01","f149","prefix","share01")
LABEL={"dot8":"原 dot8","rvv":"原 RVV","dot16":"dot16","pair":"dot8 合并加载",
       "stock8":"分块 dot8",
       "seg64":"单元素分段载入","segbyte":"按字节交织载入","shift8":"整组滑动",
       "offset":"dot8 偏移加载","slide":"dot8 滑动","quad":"dot8 四对","oct":"dot8 八对",
       "rvv4":"RVV 四对","rvv8":"RVV 八对","flat":"dot8 八对展开","rvvflat":"RVV 八对展开",
       "quadflat":"dot8 四对展开","rvvequal":"RVV 八对等访存",
       "ta":"11 月 TA（dot8）","fr":"11 月 FR（RVV）","nq":"首版 NQ（dot16）",
       "pq":"首版 PQ（RVV）","packed":"12 月打包","unroll3":"三组展开",
       "addr3":"三组独立寻址","logits":"12 月 4 日全词表（dot16）","greedy":"12 月 4 日贪心（dot16）",
       "next_logits":"本轮全词表（dot16）","next_greedy":"两参考词贪心（dot16）",
       "hint1":"提前 1 组预取","hint2":"提前 2 组预取","hint4":"提前 4 组预取",
       "hint7":"提前 7 组预取","both4":"权重与比例提前 4 组预取","load4":"提前 4 组读入"}
# Define the questions *before* ranking. The full tables retain every result,
# including cases where the candidate loses. All pairs need the very same ELF.
PAIRS={
    "stream-01":(("rvv","dot8"),("rvv4","quad")),
    "stream-02":(("rvv8","oct"),("rvvflat","flat"),("dot8","flat")),
    "stream-03":(("rvvflat","rvvequal"),("rvvequal","flat"),("quadflat","flat")),
    "c8-04":(("rvv","offset"),("dot8","offset"),("offset","dot16")),
    "gemv-02":(("fr","ta"),("pq","nq"),("rvv","packed"),("ta","packed"),("nq","packed")),
    "gemv-03":(("ta","stock8"),("fr","stock8"),("stock8","packed")),
    "gemv-04":(("stock8","seg64"),("stock8","segbyte"),("stock8","shift8")),
    "bos-05":(("ta","stock8"),("fr","stock8")),
    "ports-01":(),
    "bos-04":(("fr","ta"),("pq","nq"),("fr","next_logits"),("ta","logits"),("ta","next_logits"),
              ("nq","next_logits"),("logits","next_logits"),("greedy","next_greedy")),
}


def trial(build,index,report,t):
    """Each ID is scoped by the executable, compared bytes and hardware."""
    suite=report["suite"]
    require(suite==build.split("-")[0],"Workload type")
    label=t["name"]
    base=dict(build=build,index=report["index"],elf=report["elf"],source=index,
              core=t["core"],hw=t["hardware"],name=label,method=label,
              key=KIND[build],unit="周期",sample=1)
    if "observer" in t:
        base["trace"]="T13 全窗口" if "retire" in t["observer"] else "T13 计数器"
        require((suite=="stream")==("retire" in t["observer"]),"Unexpected T13 scope")
    if suite=="ports":
        require(label=="issue" and set(t["mixes"])==set(PORT_NAMES),"Missing issue streams")
        result=[]
        for k in PORT_NAMES:
            r=t["mixes"][k]
            require(len(r["windows"])==8 and statistics.mean(r["windows"])==r["cycles"],"Port mean")
            result.append(dict(base,name=label+"."+k,method="port_"+k,value=r["cycles"],sample=8,
                               retired=r["retired"],first=r["first"],values=r["windows"]))
        return result
    if suite=="stream":
        require(len(t["windows"])==12 and len(t["instret"])==1,"Stream protocol")
        require(math.isclose(statistics.mean(t["windows"]),t["cycles"],rel_tol=1e-12),"Stream mean")
        return [dict(base,value=t["cycles"],sample=12,retired=t["instret"][0],
                     first=t["first"],values=t["windows"])]
    if suite=="c8":
        require(t["calls"]==192 and len(t["instret_per_window"])==1,"C8 protocol")
        return [dict(base,value=t["warm_total"]/192,sample=192,first=t["cold"],
                     retired=t["instret_per_window"][0]/16,total=t["warm_total"])]
    if suite=="gemv":
        k=t["fields"][0]
        require(k in (288,768) and t["fields"][1:]==[288,8,7,1,1280] and label.endswith(str(k)),
                "Mismatched matrix shape")
        base.update(key=KIND[build]+" K="+str(k),method=label[:-len(str(k))])
        return [dict(base,value=t["cycles"],retired=t["instret"])]
    require(suite=="bos" and build in ("bos-04","bos-05"),"Unknown scope")
    # Only forward.c puts session_init outside the first counter window.
    setup=build=="bos-05"
    methods=("ta","fr","stock8") if setup else ("ta","fr","nq","pq","logits","next_logits","greedy","next_greedy")
    require(label in methods,"Unexpected first-token method")
    short=label in ("greedy","next_greedy")
    require(len(t["fields"])==6 and t["fields"][:3]==[1,9038,0x414486f4] and
            t["fields"][-2:]==[28092 if short else 156092,1] and
            (0<=t["fields"][3]<=32000 if short else t["fields"][3]==32000),
            "Different output contract")
    require(t["overhead"]>0 and t["total"]==t["cycles"]+t["overhead"],"Invalid first counter window")
    scope=KIND[build]+("，贪心" if short else "，完整分数")
    base["setup" if setup else "bind"]=t["overhead"]
    total_label="，初始化加前向" if setup else "，绑定加前向"
    return [dict(base,key=scope+"，前向",value=t["cycles"],retired=t["instret"],
                 rows=t["fields"][3]),
            dict(base,key=scope+total_label,value=t["total"])]


def baseline(key,methods):
    if "贪心" in key:
        choices=["greedy","next_greedy"]
    elif "完整分数" in key:
        choices=["logits","nq","ta","fr","pq","next_logits","stock8"]
    elif "权重只读一遍" in key:
        choices=["stock8","seg64","segbyte","shift8"]
    elif "K=" in key:
        choices=["packed","nq","ta","fr","rvv","pq","stock8"]
    else:
        choices=["dot8","oct","rvvequal","rvv","flat"]
    return next((m for m in choices if m in methods),None)


def delta(a,b,scope):
    for key in ("key","unit","sample","index","elf","build"):
        require(a[key]==b[key],"Different workload "+key)
    if scope=="software":
        require(a["hw"]==b["hw"] and a["core"]==b["core"],"Different core")
    elif scope=="hardware":
        require(a["name"]==b["name"] and a["hw"]!=b["hw"] and a["retired"]==b["retired"],
                "Hardware change requires paired code and retirement")
    else:
        require(scope=="combined" and a["name"]!=b["name"] and a["hw"]!=b["hw"],"Ambiguous comparison")
    return ratio(a["value"],b["value"])


def ratio(old,new):
    require(all(math.isfinite(x) and x>0 for x in (old,new)),"Invalid measurement")
    return dict(before=old,after=new,saved=1-new/old,speedup=old/new)


def grouped(rows):
    groups=defaultdict(dict)
    identities={}
    for row in rows:
        require(row["core"] in ORDER,"Unregistered hardware generation")
        k=(row["key"],row["core"])
        mark=row["index"],row["elf"]
        require(identities.setdefault(row["build"],mark)==mark,"Two images share one build label")
        require(row["method"] not in groups[k],"Repeated measurement requires a new cohort")
        groups[k][row["method"]]=row
    result=[]
    def include(kind,a,b):
        result.append(dict(kind=kind,key=a["key"],before_id=[a["core"],a["method"]],
                           after_id=[b["core"],b["method"]],**delta(a,b,kind)))
    for (key,core),g in sorted(groups.items()):
        ref=baseline(key,g)
        if ref:
            for name,t in g.items():
                if name!=ref:
                    include("software",g[ref],t)
        for (key2,core2),other in sorted(groups.items()):
            if key2!=key or ORDER.index(core2)<=ORDER.index(core):
                continue
            for method in sorted(g.keys() & other.keys()):
                if "retired" in g[method]:
                    include("hardware",g[method],other[method])
            if "K=" in key or "完整分数" in key:
                for a,b in (("ta","nq"),("ta","packed"),("ta","logits"),("ta","next_logits"),
                            ("nq","packed"),("nq","logits"),("nq","next_logits")):
                    if a in g and b in other:
                        include("combined",g[a],other[b])
    return result


def matched(rows):
    groups=defaultdict(dict)
    for row in rows:
        g=groups[(row["build"],row["key"],row["core"])]
        require(row["method"] not in g,"Duplicate matched measurement")
        g[row["method"]]=row
    pairs=[]
    for (build,key,core),g in sorted(groups.items()):
        for a,b in PAIRS[build]:
            if a not in g or b not in g:
                continue
            pairs.append(dict(build=build,key=key,core=core,reference=a,candidate=b,
                              **delta(g[a],g[b],"software")))
    return pairs


def check_micro(root,folder):
    files=sorted(folder.glob("micro-*.json"))
    runs=[p for p in files if "images" in json.loads(p.read_text())]
    history=compare(root/"dot8",runs)
    require({"prefix","f149"}<=history["runs"].keys()<=set(ORDER),"Core coverage")
    table=[]
    for name,run in history["runs"].items():
        for sid in SCENARIOS:
            stats,=[v for v in run["summary"] if v["scenario"]==sid]
            d={}
            for method in ["vdot","rvv"]:
                entries=[v for v in run["historical"] if v["scenario"]==sid and v["method"]==method]
                require(len(entries)==3 and stats["windows_per_method"]==12,"Micro measurements missing")
                measured=statistics.mean(v["replay_mean"] for v in entries)
                require(math.isclose(measured,stats[method+"_mean"],abs_tol=1e-9),"Summary disagrees with samples")
                d[method]=ratio(statistics.mean(x["november_mean"] for x in entries),measured)
                if method=="vdot":
                    d["sp1"]=ratio(statistics.mean(x["sp1_mean"] for x in entries),measured)
            table.append(dict(key=sid,core=name,trace_qualified=run["trace_qualified"],vdot=d["vdot"],rvv=d["rvv"],
                              sp1=d["sp1"],
                              vs_rvv=ratio(d["rvv"]["after"],d["vdot"]["after"])))
    return history,table,runs


def segment(folder,inputs):
    # These are five NEMU traces. Never mix instructions with DUT clocks.
    items=[folder/(name+".json") for name in ("segment-packing","segment-check")]
    inputs.extend(items)
    pack,t=[json.loads(p.read_text()) for p in items]
    require(pack["previous"]==t["before"]["model"] and pack["model"]==t["after"]["model"]
            and t["check"]["proof"]==pack["proof"] and pack["proof"]["certified_rows"]==32000,
            "Model identity")
    answer=dict(storage=ratio(pack["bytes"]+pack["saved"],pack["bytes"]))
    probes=t["check"]["cases"][:5]
    require([p["label"] for p in probes]==[f"probe{i}" for i in range(5)],"Five ordered inputs")
    for trial,size in (("greedy",195852),("all",835852)):
        a,b=[t[side]["trials"][trial] for side in ("before","after")]
        require(a["trace_sha256"]==b["trace_sha256"],"Output bytes")
        for side,r in (("before",a),("after",b)):
            require(r["positive"]=="PASS" and r["flags"]==[1]*5 and r["compared_bytes"]==size and
                    len(r["per_forward"])==5 and sum(r["per_forward"])==r["total_forward"] and
                    all(n>0 for n in [*r["per_forward"],r["bind"]]),"Reference counts")
            if trial=="greedy":
                for key,field in (("winners","winner"),("score_bits","bits"),("rows",side)):
                    require(r[key]==[p[field] for p in probes],"Winner, score or evaluated rows")
            else:
                require(r["trace_sha256"]==t["gold"],"Full reference output")
        if trial=="greedy":
            answer["rows"]=ratio(sum(a["rows"]),sum(b["rows"]))
        answer[trial]=ratio(a["total_forward"],b["total_forward"])
        answer[trial+"_bound"]=ratio(a["total_forward"]+a["bind"],b["total_forward"]+b["bind"])
    return answer


def compile_report(root,folder):
    history,official,inputs=check_micro(root,folder)
    rows=[]
    seen={name:v["emu"] for name,v in history["runs"].items()}
    for p in sorted(folder.glob("*.json")):
        doc=json.loads(p.read_text())
        if "bundle" not in doc:
            continue
        verify(p.with_suffix(""))
        inputs.append(p)
        build=doc["bundle"]["build"]
        require(build in KIND,"Unexpected experiment "+build)
        for _,t in sorted(doc["trials"].items()):
            require(seen.setdefault(t["core"],t["hardware"])==t["hardware"],"Inconsistent core")
            rows.extend(trial(build,p.name,doc,t))
    local=folder/("parents.json" if (folder/"parents.json").is_file() else "units.json")
    chip=json.loads(local.read_text())
    legacy=recheck(folder,local,chip)
    require(all(seen[name]==h for name,h in legacy["emulators"].items()),"EMU and RTL lineage disagree")
    inputs.append(folder/"area-lineage.json")
    inputs.extend(folder/(k+".json") for k in ("byte-cost","alu-screen","alu-integration","wide-fp","wide-proof"))
    inputs.append(local)
    values=chip["costs"]
    area={}
    for variant in ("unitcarry8","unitcarry"):
        before=values["unit8-mac"]["area"]
        dot=values["unit8-dot"]["area"]
        after=values[variant+"-mac"]["area"]
        less=ratio(before+dot,after)
        extra=ratio(dot,after-before)
        for metric,check in (("mac_and_dot",less),("extra_area",extra)):
            require(math.isclose(chip["comparisons"][variant][metric]["reduction"],check["saved"]),"Area")
        area[variant]=dict(mac_and_dot=less,extra_area=extra,
                           slack=values[variant+"-mac"]["slack"],baseline_slack=values["unit8-mac"]["slack"])
        if variant+"-ex0" in values:
            total=ratio(values["unit8-ex0"]["area"]+values["unit8-ex4"]["area"],
                        values[variant+"-ex0"]["area"]+values["unit16-ex4"]["area"])
            require(math.isclose(total["saved"],chip["comparisons"][variant]["exu_pair"]["reduction"]),"Parent area")
            area[variant]["exu_pair"]=total
    byte=[byte_proof(folder,s) for s in ("","8")]
    inputs.extend(folder/("byte-proof"+s+".json") for s in ("","8"))
    for name in ("VDotByteAdder.sv","VIntAdder64b.sv"):
        require(byte[0]["source"]["new"][name]==byte[1]["source"]["new"][name],"Wrong common adder")
    parents={}
    if "unit8-ex0" in values:
        for variant in ("unit8","unitcarry8","unitcarry","unitpaired8","unitpaired","unitlook8","unitlook",
                        "unitwide8","unitwide"):
            if variant+"-ex0" not in values:
                continue
            x=values[variant+"-ex0"]
            y=values["unit8-ex4" if variant=="unit8" else "unit16-ex4"]
            total=ratio(values["unit8-ex0"]["area"]+values["unit8-ex4"]["area"],x["area"]+y["area"])
            if variant!="unit8":
                require(math.isclose(total["saved"],chip["comparisons"][variant]["exu_pair"]["reduction"]),
                        "Joint cost delta")
            parents[variant]=dict(total=total,ex0=x["area"],ex4=y["area"],ex0_slack=x["slack"],
                                  ex4_slack=y["slack"],r2r=x["setup"]["r2r"],i2r=x["setup"]["i2r"],
                                  dff=x["dff"]+y["dff"],icg=x["icg"]+y["icg"])
    reference=segment(folder,inputs)
    require(folder/"stock8-paired.json" in inputs,"Missing reference-only bundle")
    stock=stock_check.review(folder)
    inputs.append(folder/"stock8.json")
    model_kit.review(folder)
    inputs.append(folder/"model-kit.json")
    from kit_review import review as installed
    from decode_review import review as decode
    patches=installed(folder)
    patches["decode"]=decode(folder)
    inputs.extend([folder/"hardware-kit.json",folder/"kit-check.json",folder/"decode.json"])
    return dict(release=history["release"],baseline=history["metrics"],reference=reference,installation=patches,
                stock=stock,parents=parents,int_alu=legacy["int_alu"],fp_trial=legacy["fp_trial"],
                inputs={p.name:digest(p) for p in inputs},
                hardware=seen,official=official,workloads=rows,comparisons=grouped(rows),
                matched=matched(rows),area=area,lineage=legacy["observations"])


def printable(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def percent(v):
    return f"{v:+.2%}" if v else "0%"


def make_md(d):
    out=["# 同输入评测结果","",
         "由 [report.py](report.py) 从原始回执重建。[精确数值和输入摘要](evidence/comparisons.json)保留未舍入的值。降幅为正表示周期或面积减少。固定测试是对给定镜像的重复执行，不能直接外推其它模型和硬件。","",
         "## 规定程序","",
         "11 月采用提交版历史 0f 均值。各核跑相同的 16 个镜像，每个正式格子为三组数据各四个窗口的平均周期。相对 RVV 的倍数按同核 RVV 周期除以点积周期计算。所有行检查 UART 和 DiffTest。只有注明 T13 的行额外核对了窗口内的 ROB 退休与 CSR 采样，均未经过赛事方验收。","",
         "base01 对应提交版核，f149 对应首版 dot16，prefix 对应 12 月前缀归约，share01 对应共享乘法器。只列有实测回执的核。","",
         "除稳定版 0f，另列 11 月同一历史档案中的实验候选 SP1。这样可以区分超越提交版和超越已有候选两件事。负数表示比相应基准慢。","",
         "| 核 | 场景 | 稳定 0f | 候选 SP1 | 本次 dot8 | 比 0f 少 | 比 SP1 少 | 同核 RVV | 相对 RVV |",
         "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for t in d["official"]:
        z=t["vdot"]
        tag=t["core"]+("（T13）" if t["trace_qualified"] else "")
        out.append(f'| {tag} | {SCENARIO[t["key"]]} | {printable(z["before"])} | {printable(t["sp1"]["before"])} | '
                   f'{printable(z["after"])} | {percent(z["saved"])} | {percent(t["sp1"]["saved"])} | '
                   f'{printable(t["rvv"]["after"])} | {t["vs_rvv"]["speedup"]:.3f}× |')
    ports=[r for r in d["workloads"] if r["build"]=="ports-01"]
    if ports:
        out+=["","## 向量执行端口混跑","",
              "空调用单列。其余每窗均有 512 条算术指令，结果取两组数据各四次稳态均值，未扣空调用。"
              "分段和交替保持每个目的寄存器上的操作序列相同。降幅按分段切换为交替计算。"
              "不同运算组合不对比速度。见[机码、输入及判读](端口争用.md)。","",
              "| 核 | 组合 | 均值周期 | 最短 | 最长 | 退休指令 | 交替比同组分段少 | 记录 |",
              "|---|---|---:|---:|---:|---:|---:|---|"]
        lookup={(r["core"],r["method"]):r for r in ports}
        for r in ports:
            method=r["method"]
            other=lookup.get((r["core"],method+"_split"))
            savings=percent(delta(other,r,"software")["saved"]) if other else "—"
            out.append(f'| {r["core"]} | {PORT_NAMES[method[5:]]} | {printable(r["value"])} | '
                       f'{min(r["values"])} | {max(r["values"])} | {r["retired"]} | {savings} | '
                       f'[回执](evidence/{r["source"]}) |')
    out+=["","## 同核直接对照","",
          "每行的参考和候选共用相同的核、可执行文件、输入及输出要求。倍数为参考周期除以候选周期。八对展开的 RVV 和 dot8 每组都加载两次、存结果一次。普通展开的 RVV 多保存和恢复八个向量寄存器，等访存版消除这项差异。所有保护开销都在窗口内。TA、FR 在新核上运行时，反映 11 月软件在该核上的表现。dot16 需要额外的指令支持。","",
          "首词有两份镜像。标注“原指令”的 bos-05 只使用原题 dot8 和 RVV。bos-04 另含 dot16。"
          "两份镜像的 TA 与 FR 周期略有差异，分别在各自镜像内比较。全词表输出全部 32,000 个分数，只有贪心模式使用上界剪枝。"
          "两窗之和均排除输出检查及打印。[bos-04](forward.c) 计入绑定，会话初始化在窗外。"
          "[bos-05](pair_stock.c) 计入初始化，其中分块 dot8 包含绑定和两个会话的设置。","",
          "| 任务与核 | 参考 | 候选 | 参考周期 | 候选周期 | 周期降幅 | 倍数 |",
          "|---|---|---|---:|---:|---:|---:|"]
    for z in d["matched"]:
        a,b=z["reference"],z["candidate"]
        out.append(f'| {z["key"]} · {z["core"]} | {LABEL[a]} | {LABEL[b]} | '
                   f'{printable(z["before"])} | {printable(z["after"])} | {percent(z["saved"])} | '
                   f'{z["speedup"]:.3f}× |')
    out+=["","## 应用程序","",
          "每段只在同一 ELF、相同输出要求和同一颗核内选一个参考。流式取 12 窗口均值，C8 取 192 次调用的均值，矩阵与真实首词为固定样本。退休数用于核对工作量，两窗之和不另列退休数。",""]
    rows=defaultdict(dict)
    for r in d["workloads"]:
        if r["build"]=="ports-01":
            continue
        rows[(r["key"],r["core"])][r["method"]]=r
    for (key,core),group in sorted(rows.items()):
        ref=baseline(key,group)
        anchor=group[ref] if ref else None
        traces={row.get("trace","") for row in group.values()}
        require(len(traces)==1,"Mixed observation modes within core")
        trace=traces.pop()
        tag=f"（{trace}）" if trace else ""
        out+=[f"### {key} · {core}{tag}","",
              "| 路径 | 周期 | 退休指令 | 相对表内基准的周期降幅 | 记录 |","|---|---:|---:|---:|---|"]
        for name,r in sorted(group.items(),key=lambda x:(x[0]!=ref,x[1]["value"])):
            change="基准" if name==ref else (percent(delta(anchor,r,"software")["saved"]) if ref else "待配对")
            ins=printable(r["retired"]) if "retired" in r else "—"
            out.append(f'| {LABEL.get(name,name)} | {printable(r["value"])} | {ins} | {change} | '
                       f'[回执](evidence/{r["source"]}) |')
        out.append("")
    for kind,title in (("hardware","只换硬件"),("combined","同时换硬件与软件")):
        pairs=[x for x in d["comparisons"] if x["kind"]==kind]
        if not pairs:
            continue
        out+=["## "+title,"","| 任务 | 参考 | 候选 | 参考周期 | 候选周期 | 周期降幅 | 倍数 |",
              "|---|---|---|---:|---:|---:|---:|"]
        for q in pairs:
            def fmt(tag):
                c,m=q[tag]
                return c+" / "+(PORT_NAMES[m[5:]] if m.startswith("port_") else LABEL.get(m,m))
            out.append(f'| {q["key"]} | {fmt("before_id")} | {fmt("after_id")} | {printable(q["before"])} | '
                       f'{printable(q["after"])} | {percent(q["saved"])} | {q["speedup"]:.3f}× |')
        out.append("")
    out+=["## 原题 dot8 真实模型的五次参考执行","",
          "11 月的 0f NEMU 执行同一 ELF。两会话交错五步，每一步都校验 32,000 个 FP32 分数及有效状态。"
          "计数包括函数调用，初始化还包含新库的两次会话设置。降幅按同列对比 11 月 TA。"
          "这里是退休指令数，不能换算成整核周期。","",
          "| 完整输出 | 首步 | 五步 | 比 TA 少 | 一次初始化和五步 | 比 TA 少 |",
          "|---|---:|---:|---:|---:|---:|"]
    ref=d["stock"]["ta"]
    for name,v in d["stock"].items():
        a,b=(percent(ratio(ref[k],v[k])["saved"]) for k in ("total","including_setup"))
        out.append(f'| {LABEL[name]} | {v["first"]:,} | {v["total"]:,} | {a} | {v["including_setup"]:,} | {b} |')
    out+=["","[同程序回执](evidence/stock8-paired.zip) · [独立客户机码与旧参考模型](evidence/stock8.zip)"
          " · [分块 dot8 的设计与边界](原题模型.md)","",
          "## dot16 真实模型的五次参考执行","",
          "下面比较 12 月前缀版软件与两参考词版。NEMU 统计退休指令，整核周期只取前面列出的实测。完整分数和贪心各自逐字节核验输出，贪心还逐次核对获胜编号、分数的 32 位表示和精算行数。"
          "[参考记录](evidence/segment-check.json) · [模型布局](evidence/segment-packing.json)","",
          "| 指标 | 原版 | 两参考词 | 降幅 |","|---|---:|---:|---:|"]
    for metric,label in (("greedy","贪心前向指令"),("greedy_bound","一次绑定与五次贪心前向指令"),
                         ("all","完整前向指令"),("all_bound","一次绑定与五次完整前向指令"),
                         ("rows","贪心精算行数"),("storage","打包模型字节")):
        z=d["reference"][metric]
        out.append(f'| {label} | {printable(z["before"])} | {printable(z["after"])} | {percent(z["saved"])} |')
    out+=["","## 历代独立点积的面积与时序","",
          "对照 11 月 0f、首版 dot16 和 12 月 prefix。测量边界分别为独立点积和含除法器的 VFEX4。"
          "同一 Nangate45 典型角，目标 4 ns。列出布局前的标准单元面积与最差 setup 裕量。"
          "负降幅表示面积增大。VFEX4 包含点积，两个边界不能相加。","",
          "| 模块 | 版本 | 面积 μm² | 比 0f 少 | 比首版 dot16 少 | 触发器 | 裕量 ns |",
          "|---|---|---:|---:|---:|---:|---:|"]
    for region,label in (("fu","点积"),("parent","VFEX4")):
        family=d["lineage"][region]
        for name,variant in (("release","0f"),("f149","首版 dot16"),("prefix","prefix")):
            v=family[name]
            a,b=(percent(ratio(family[k]["area"],v["area"])["saved"]) for k in ("release","f149"))
            out.append(f'| {label} | {variant} | {v["area"]:,.3f} | {a} | {b} | {v["dff"]:,} | {v["slack"]:+.6f} |')
    out+=["","[面积复算](area.py)逐项核对标准单元数量与单元面积、接口、约束、测试使能及各组时序报告。"
          "两款 dot16 的点积重新映射，父层复用已核对 RTL 的历史映射。"
          "[同边界记录](evidence/area-lineage.json) · [六份测量和单元表](evidence/area-lineage.zip)","",
          "## 共享乘法器的实现代价","",
          "同一 4 ns 约束与 Nangate45 单角。乘加与点积合计取同边界模块面积和，增量以未加入点积的乘加单元为零点。裕量只列乘加单元。父层若已测量，另列 VFEX0 和 VFEX4 的合计。所有面积均是布局前估计。","",
          "| 模式 | 乘加与点积合计降幅 | 点积增量降幅 | 乘加 setup 裕量 | 两个执行单元合计降幅 |",
          "|---|---:|---:|---:|---:|"]
    for k,v in d["area"].items():
        label="dot8" if k.endswith("8") else "dot8 与 dot16"
        parent=percent(v["exu_pair"]["saved"]) if "exu_pair" in v else "待测"
        out.append(f'| {label} | {percent(v["mac_and_dot"]["saved"])} | {percent(v["extra_area"]["saved"])} '
                   f'| {v["slack"]:+.3f} ns | {parent} |')
    alu=d["int_alu"]
    out+=["","## 向量整数加法器","",
          "同一个 169 位输入、160 位输出的组合模块。延迟为从输入到全部输出最慢的一条路径，扣除外部输入的 0.1 ns。"
          "面积和时序均需在完整执行单元内另测。","",
          "| 设计 | 面积 μm² | 延迟 ns | 延迟降幅 | 4 ns 裕量 ns |","|---|---:|---:|---:|---:|"]
    for label,a,t,s in (("0f",alu["reference_area"],alu["reference_delay"],alu["reference_slack"]),
                        ("72 位分隔加法",alu["initial"]["area"],alu["initial"]["paths"]["all"]["delay"],
                         alu["initial"]["paths"]["all"]["slack"]),
                        (f'并行进位 m{alu["mode"]}',alu["area"],alu["delay"],alu["slack"])):
        out.append(f'| {label} | {a:,.3f} | {t:.6f} | {percent(ratio(alu["reference_delay"],t)["saved"])} | {s:+.6f} |')
    out+=["","[设计说明](双进位路径.md) · [起点与第一次改造](evidence/byte-cost.zip) · [20 个候选及等价证明](evidence/alu-screen.zip)"]
    if d["parents"]:
        out+=["","## 两个执行单元合计","",
              "VFEX0 含普通向量整数、置换和乘加。VFEX4 含除法及原版的独立点积。合计面积只加两个父层，时序取各自报告。"
              "原版与候选都使用同一 4 ns 约束。负裕量表示这一级没有满足约束。","",
              "| 版本 | VFEX0 面积 | VFEX4 面积 | 合计 μm² | 比 0f 少 | 触发器 | VFEX0 裕量 ns | VFEX4 裕量 ns |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
        names={"unit8":"0f","unitcarry":"共享双模式","unitcarry8":"共享 dot8",
               "unitpaired":"分隔加法，双模式","unitpaired8":"分隔加法，dot8",
               "unitlook":"并行进位，双模式","unitlook8":"并行进位，dot8",
               "unitwide":"并行进位与 FMA，双模式","unitwide8":"并行进位与 FMA，dot8"}
        for k,v in d["parents"].items():
            out.append(f'| {names[k]} | {v["ex0"]:,.3f} | {v["ex4"]:,.3f} | {v["ex0"]+v["ex4"]:,.3f} | '
                       f'{percent(v["total"]["saved"])} | {v["dff"]:,} | {v["ex0_slack"]:+.6f} | {v["ex4_slack"]:+.6f} |')
        out+=["","[父层回执](evidence/parents.json) · [原始报告](evidence/parents.zip) · [两处进位改造](双进位路径.md)"]
        fp=d["fp_trial"]
        if {"unitwide8","unitwide"}<=set(d["parents"]):
            a,b=[d["parents"][k] for k in ("unitwide8","unitwide")]
            diff=b["total"]["after"]-a["total"]["after"]
            out+=["",f'在已包含两处进位改造和浮点求和的 dot8 版上增开 dot16，两个执行单元增加 {diff:,.3f} μm²，'
                  f'即 {diff/a["total"]["after"]:.3%}。触发器数量变化为 {b["dff"]-a["dff"]:,}。']
        out+=["",f'浮点乘加单元另做了 {int(fp["clocks"]):,} 拍新旧对照，其中 {int(fp["enabled"]):,} 拍使能。'
              '64 位结果与 20 位异常标志均一致。详见[改动范围与验证](FMA归约.md)。']
        kit=d["installation"]
        if kit:
            out+=["",f'[独立重编源码包](evidence/hardware-kit.zip)产生的 {kit["files"]} 份执行单元 RTL 中，'
                  f'{kit["identical"]} 份逐字节一致。另 {kit["loggers"]} 份仅仿真打印次序或对象编号不同。'
                  f'两组混合测试共发射 {kit["issued"]:,} 次，见[验收回执](evidence/kit-check.json)与[独立重建](源码包说明.md)。']
            dec=kit["decode"]
            out+=["",f'实际译码和拆分模块对原题模式拒绝了 {dec["8"]["rejected_wide"]:,} 个 dot16 输入组合，'
                  f'双模式通过 {dec["16"]["legal_tuples"]:,} 个合法寄存器与策略组合。'
                  '见[控制路径试验](译码与异常.md)和[原始回归](evidence/decode.zip)。']
    out+=["","[测量方法](README.md) · [乘加与归约证明](共享乘法器.md) · [模型与精确贪心](两参考词解码.md)"
          " · [VLEN 与 SEW 扩展实验](多位宽归约.md)",""]
    return "\n".join(out)


def overview(d):
    """A self-contained, printable comparison of the measured counter windows."""
    def line(title,before,after):
        saved=1-after/before
        change=f"{abs(saved):.2%}" if saved else "0%"
        change=("少 " if saved>0 else "多 " if saved<0 else "")+change
        return (f'<div class="line"><span>{title}</span><span>{printable(before)} → {printable(after)}</span>'
                f'<span class="track"><i style="width:{min(100,abs(saved)*100):.3f}%"></i></span>'
                f'<strong>{change}</strong></div>')

    def models(total):
        rows=[]
        for build,core,ref,candidate,title in [
            ("bos-05","prefix","ta","stock8","原题 dot8 · 对 11 月 TA"),
            ("bos-05","prefix","fr","stock8","原题 dot8 · 对 11 月 RVV"),
            ("bos-04","prefix","ta","next_logits","扩展 dot16 · 对 11 月 TA"),
            ("bos-04","f149","nq","next_logits","扩展 dot16 · 对初代 NQ"),
            ("bos-04","prefix","logits","next_logits","扩展 dot16 · 对 12 月 4 日库"),
            ("bos-04","prefix","greedy","next_greedy","仅取最大值 · 对 12 月 4 日贪心")]:
            hits=[r for r in d["matched"] if r["build"]==build and r["core"]==core
                  and r["reference"]==ref and r["candidate"]==candidate
                  and r["key"].endswith("加前向" if total else "，前向")]
            if hits:
                item,=hits
                rows.append(line(title,item["before"],item["after"]))
        return "\n".join(rows)

    original="\n".join(line(SCENARIO[r["key"]],r["vdot"]["before"],r["vdot"]["after"])
                       for r in d["official"] if r["core"]=="prefix")
    kernels=[]
    for build,ref,candidate,title in [
        ("stream-02","dot8","flat","流式八对展开 · 对原 dot8"),
        ("stream-03","rvvequal","flat","流式八对展开 · 对等访存 RVV"),
        ("c8-04","dot8","offset","C8 偏移加载 · 对原 dot8")]:
        for q in d["matched"]:
            if (q["build"],q["core"],q["reference"],q["candidate"])==(build,"prefix",ref,candidate):
                kernels.append(line(title,q["before"],q["after"]))
    return """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>香山向量点积 · 周期对照</title>
<style>
:root{color-scheme:light dark;--ink:light-dark(#172929,#e4eeee);--muted:light-dark(#4a6262,#afc5c4);
--accent:light-dark(#006b62,#65d6c4);--line:light-dark(#d6e2df,#384745);--paper:light-dark(#fcfdfb,#131d1d)}
body{margin:0 auto;max-width:920px;padding:clamp(14px,4vw,48px);color:var(--ink);background:var(--paper);
font:16px/1.6 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
h1,h2{line-height:1.35;margin:.25em 0}h1{font-size:clamp(24px,4vw,36px)}h2{font-size:1.2em}
p,footer{color:var(--muted);font-size:.91em;margin:.4em 0}a,strong,header small{color:var(--accent)}
a{text-underline-offset:4px}section,footer{margin-top:1.6em;padding-top:1em;border-top:1px solid var(--line)}
.line{display:grid;grid-template-columns:1.35fr 1.15fr 1fr 6em;align-items:center;gap:1em;padding:.42em 0}
.line span:nth-child(2),strong{text-align:right;white-space:nowrap}.track{background:var(--line)}
i{display:block;height:9px;background:var(--accent)}label{display:inline-block;padding:.6em 0}input{accent-color:var(--accent)}
#sum:not(:checked)~.both,#sum:checked~.single{display:none}
@media(max-width:830px){.line{grid-template-columns:1fr auto;gap:.2em .8em}
.line span:first-child{grid-column:1/-1}.line span:nth-child(2){text-align:left}.track{grid-column:1/-1;grid-row:3}}
@media print{:root{color-scheme:light}body{font-size:11pt;padding:0}section,.line{break-inside:avoid}
#sum,label,footer{display:none}#sum~.both,#sum~.single{display:block!important}section{margin-top:.8em}}
</style>
<header><small>昆明湖 V2　/　2026 年 12 月 13 日</small><h1>香山向量点积周期对照</h1>
<p>每行从参考周期到本轮周期。右侧为降幅，横条满宽代表 100%。各行按自身参考值计算。</p></header>
<section><h2>真实模型首词</h2>
<p>TinyStories 15M，词号 1，位置 0。前五行输出全部 32,000 个分数，最后一行仅比较精确贪心。</p>
<input type="checkbox" id="sum"> <label for="sum">计入初始化或绑定成本</label>
<div class="single"><p>仅前向周期</p>
"""+models(False)+"""
</div><div class="both"><p>两窗合计。原题版计入初始化，分块库含两个会话设置。扩展版计入绑定，会话设置在窗外。</p>
"""+models(True)+"""
</div><p>每行共用同一程序和同一核。原题版为 bos-05，扩展版为 bos-04。初代 NQ 对照使用 f149，其余为 prefix。</p></section>
<section><h2>11 月 8 日稳定版与 prefix 核</h2><p>规定程序保持原镜像。参考值采用 0f 历史均值。</p>
"""+original+"""
</section><section><h2>保留 dot8，重新组织访存和计算</h2>
<p>另建程序，在 prefix 核内比较。流式取 12 窗口均值，C8 取 192 次调用均值。</p>
"""+"\n".join(kernels)+"""
</section><footer><a href="本轮优化报告.md">优化报告</a>　<a href="总表.md">同输入总表</a>　<a href="evidence/comparisons.json">机读明细</a>
<p>本地固定样本。共享乘法器候选尚无整核周期，未计入此页。</p></footer></html>
"""


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    require(not args.out.exists(),"Fresh output directory required")
    result=compile_report(args.root.resolve(),HERE/"evidence")
    args.out.mkdir()
    save(args.out/"comparisons.json",result)
    (args.out/"总表.md").write_text(make_md(result))
    (args.out/"对照速览.html").write_text(overview(result))
    print("REPORT",len(result["official"]),len(result["workloads"]),len(result["comparisons"]))

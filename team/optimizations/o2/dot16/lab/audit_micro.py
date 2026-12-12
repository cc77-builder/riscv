"""Re-read actual UART, exit, image, ELF path and receipt of every submission window."""
import argparse
from pathlib import Path
import json
import sys
import zipfile
from common import digest,pin,require,save
from micro import parse
from run import RELEASE,prepare
from observer import active,micro_trace


def read(p):
    return json.loads(p.read_text())


def static_window(check,kernel,manifest,sample):
    path=[w for pc,w in check.walk(kernel)]
    a,b,c,d=idx=[path.index(w) for w in check.COUNTERS]
    require(0<a<b<c<d<len(path)-1 and all(path[k-1]==path[k+1]==0x0330000f for k in idx),
            "Missing bracketing fence")
    body=path[b+2:c-1]
    dots=sum(w&manifest["custom_mask"]==manifest["custom_match"] for w in body)
    require(dots==(sample["dots"] if sample["method"]=="vdot" else 0),"VDOT count")
    require(sample["instructions"]==d-a,("Counter differs from ELF path",sample,d-a))
    return d-a


def audit(root,hw,trial,out):
    guest=root/"micro"
    tools=root/"dot8/team/workloads/unified-vdot"
    sys.path.insert(0,str(tools))
    import check,retest
    data=retest.load_images(guest)
    require(data["mode"]=="full" and data["source"]==RELEASE and len(data["images"])==16,"Workload")
    emu,ref=prepare(root,hw)
    traced=active(root,hw)
    flash=pin(guest/"boot-flash.bin",data["flash_sha256"])
    ids=dict(hardware=digest(emu),reference=digest(ref),flash=digest(flash))
    rows=[]
    records={}
    files=[trial/"result.json",guest/"images.json",flash]
    for image in data["images"]:
        name=image["name"]
        folder=guest/name
        manifest=read(folder/"data/manifest.json")
        dst=trial/name
        start,done=read(dst/"launch.json"),read(dst/"result.json")
        require(all(k=="status" or done[k]==v for k,v in start.items()),"Launch details changed")
        require(start["name"]==name and start["status"]=="RUNNING" and done["status"]=="UART_PASS" and
                done["exit_code"]==0 and all(start[k]==v for k,v in ids.items()),"Unqualified trial")
        hashes=read(folder/"build.json")["artifacts"]
        binary=pin(folder/"vdot-perf.bin",hashes["vdot-perf.bin"])
        elf=pin(folder/"vdot-perf.elf",hashes["vdot-perf.elf"])
        require(digest(binary)==start["image"] and start["argv"]==
            [str(emu),"-i",str(binary),f"--flash={flash}","--ram-size=128MB",f"--diff={ref}",
             "--max-cycles=2000000","--seed=1","--no-snapshot","--log-end=0"],"Boot or engine")
        log=pin(dst/"stdout.log",done["stdout"])
        stderr=pin(dst/"stderr.log",done["stderr"])
        require(traced or not stderr.stat().st_size,"Nonempty stderr")
        samples=parse(check,manifest,log.read_text())
        require(samples==done["samples"],"UART rows changed")
        if traced:
            require(micro_trace(check,manifest,elf,samples,stderr.read_text())==done["observer"],"T13 replay")
        kernels=check.elf_kernels(elf)
        inst=[static_window(check,kernels[e["index"]],manifest,s)
              for e,s in zip(manifest["plan"],samples,strict=True)]
        records[name]=dict(binary=digest(binary),elf=digest(elf),log=digest(log),instret=inst,
                           evidence=digest(dst/"result.json"))
        if traced:
            records[name].update(observer=digest(stderr),events=done["observer"]["counts"])
        files.extend([binary,elf,folder/"build.json",*sorted((folder/"source").glob("*")),
                      *sorted((folder/"data").glob("*")),*sorted(dst.glob("*"))])
        rows.extend(samples)
    result=read(trial/"result.json")
    summary=retest.summarize(rows)
    require(result==dict(hardware=hw,summary=summary,trace_qualified=traced,source=data["source"],
                         samples=rows,status="UART_PASS"),"Combined data mismatch")
    require(sum(2*r["windows_per_method"] for r in summary)==96,"Performance pairing")
    out.parent.mkdir(exist_ok=True)
    require(not out.with_suffix(".json").exists(),"Preserve evidence")
    with zipfile.ZipFile(out.with_suffix(".zip"),"x",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for p in files:
            if p.is_file():
                z.write(p,p.relative_to(root))
    report=dict(**ids,core=hw,release=RELEASE,methods=["vdot","rvv"],datasets=3,measured=96,
                checks="UART + DiffTest + ELF walk"+(" + T13 ROB/CSR" if traced else ""),
                trace_qualified=traced,total_windows=len(rows),
                checker={p.name:digest(p) for p in (tools/"check.py",tools/"retest.py",Path(__file__))},
                images=records,summary=summary,evidence=digest(out.with_suffix(".zip")))
    save(out.with_suffix(".json"),report)
    print(hw,len(rows),[(s["scenario"],s["vdot_mean"],s["rvv_mean"]) for s in summary])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("hw")
    p.add_argument("trial",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    audit(Path.cwd(),a.hw,a.trial.resolve(),a.out.resolve())

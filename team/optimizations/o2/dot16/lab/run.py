"""Run a NEMU-qualified binary on an identified XiangShan core and retain the raw logs."""
import argparse
import json
import os
from pathlib import Path
import re
import resource
import shutil
import struct
import subprocess
import time
from budget import admission, SIM_LIMIT
from observer import active,counters,stream_trace
from common import REF8, HASHES, digest, pin, require, save, symbols, known_profile, model_ref
RELEASE="c0d0a892a8315d34812810445b8d17e32d6050bf"


def decode(log, code, err, case, trap):
    lines = re.sub(r"\x1b\[[\d;]*m", "", log).splitlines()
    traps=[r.strip() for r in lines if "HIT " in r and "TRAP" in r]
    require(code == 0 and not err and sum("Difftest enabled." in r for r in lines)==1
            and traps==[f"Core 0: HIT GOOD TRAP at pc = 0x{trap:x}"]
            and not any("ABORT" in r or "Difftest disabled" in r for r in lines), "Exit, DiffTest or trap")
    events = [s for s in lines if s.lstrip().startswith("LAB")]
    require(len(events) == case["rows"] == len(case["records"]), "Lost or duplicated UART rows")
    records = []
    for event, ref in zip(events,case["records"], strict=True):
        require(re.fullmatch(r"LAB( [a-f0-9]{1,16}){12}",event), "UART format")
        row = [int(s,16) for s in event.split()[1:]]
        require(row[:2] == list(ref[:2]) and row[6:] == list(ref[6:]), (row,ref))
        require(0 < row[4] < 80000000 and 0 < row[5] < 80000000 and
                (0 < row[2] < 80000000 if ref[3] else row[2] == 0) and
                (0 < row[3] < 80000000 if ref[3] else row[3] == 0), "Impossible counter window")
        records.append(dict(fields=row, cycles=row[4], instret=row[5], overhead_cycles=row[2],
                            overhead_instret=row[3], instret_diff=row[5]-ref[5],
                            overhead_diff=row[3]-ref[3]))
    exact = all(r["instret_diff"] == r["overhead_diff"] == 0 for r in records)
    return dict(functional="PASS", cycles="PASS", instret="PASS" if exact else "DIFFERENT",
                status="PASS" if exact else "COUNTER_MISMATCH", records=records)


def replay(log,code,stderr,case,trap,observed,stream=None):
    require(type(observed) is bool,"Observer identity")
    if not observed:
        return decode(log,code,len(stderr),case,trap)
    # The trace is an additional, mandatory check on this build. Strictly
    # reject any line outside the three observer grammars.
    result=decode(log,code,0,case,trap)
    text=stderr.decode("ascii")
    if stream is not None:
        result["observer"]=stream_trace(text,result["records"],case["method"],*stream)
    else:
        result["observer"]=counters(text,result["records"])
    return result


def prepare(root, hw, reference=HASHES["reference.so"]):
    if hw in ("prefix", "f149"):
        return pin(root/"inputs"/hw,HASHES[hw]), model_ref(root,reference)
    base=root/hw
    require(base.resolve().parent==root,"Expected a local core directory")
    meta=json.loads((base/"build-state.json").read_text())
    shared=meta["profile"] in ("shared","carry","carry8","carryT","pairedT","lookT","wideT","kitT")
    extended=meta["profile"] in ("shared","carry","carryT","pairedT","lookT","wideT","kitT")
    observe=meta["profile"]=="observe"
    traced=meta["profile"] in ("carryT","pairedT","lookT","wideT","kitT")
    require(shared or meta["profile"] in ("observe","cost"),"Unknown build type")
    require(meta["flags"]["VDOT_O2_ELASTIC"]==str(int(not traced)) and
            meta["flags"]["VDOT_O2_TRACE"]==str(int(observe)) and
            meta["flags"]["VDOT_T13_TRACE"]==str(int(observe or traced)),
            "Unidentified observation mode")
    if meta["status"]=="LAB_FULLCORE_PASS":
        binary=base/"cwd/build/emu"
        for name,key in (("plan","plan"),("source","source"),("rtl-index","rtl_index")):
            pin(base/(name+".json"),meta[key])
        require(meta["flags"]["VDOT_DOT16"]==str(int(extended)), "Unexpected ISA extension")
        if meta["profile"] in ("pairedT","lookT","wideT"):
            from rtl.byte_overlay import classpath
            require(meta["bytecode"]==classpath(root,base/"source.json",meta["profile"]),"Different vector adder")
    else:
        require(meta["status"]=="O2_FULLCORE_BUILD_PASS" and not shared,"Incomplete hardware")
        binary=Path(meta["source_root"])/"build/emu"
    if meta["profile"]=="kitT":
        from production import check_tree
        check_tree(root,Path(meta["source_root"]),json.loads((base/"source.json").read_text()),True)
        ref=model_ref(root,reference)
    elif shared:
        receipt="shared-src" if meta["profile"]=="shared" else "carry-src"
        proof=json.loads((root/receipt/"source.json").read_text())
        source=json.loads((base/"source.json").read_text())
        require(proof["release"]==RELEASE and source["tree"]==proof["source_tree"],"Overlay mismatch")
        ref=(model_ref(root,reference) if extended else
             pin(root/"ref8/reference/build/riscv64-nemu-interpreter-so",REF8))
    else:
        require(meta["source_commit"]==RELEASE,"Unidentified submission core")
        ref=pin(root/"ref8/reference/build/riscv64-nemu-interpreter-so",REF8)
    return pin(binary,meta["emu_sha256"]),ref


def materialize(source,image,data,case,nm):
    """Limit private memory while producing exactly the image NEMU qualified."""
    sel=nm["selector"]-nm["_start"]
    uart=nm["uart"]-nm["_start"]
    size=source.stat().st_size
    require((sel,uart)==(data["selector"],data["uart"]) and abs(sel-uart)>=4 and
            0<=min(sel,uart) and max(sel,uart)+4<=size<128<<20,"Invalid control")
    with source.open("rb") as f,image.open("xb") as g:
        shutil.copyfileobj(f,g,length=256*1024)
    pin(image,data["base"])
    with image.open("r+b") as g:
        g.seek(uart)
        require(g.read(4)==bytes(4),"UART preset")
        g.seek(sel)
        g.write(struct.pack("<I",case["method"]))
    pin(image,case["image"])
    with image.open("r+b") as g:
        g.seek(uart)
        g.write(struct.pack("<I",1))
    pin(image,case["native"])


def run(root, build, name, hw, out, cpu=None):
    index = build/"cases.json"
    data = json.loads(index.read_text())
    case = data["cases"][name]
    require(known_profile(data) and case["reason"]=="good_trap"
            and case["code"]==0, "Reference qualification missing")
    elf = pin(build/"guest.elf",data["elf"])
    nm = symbols(elf)
    require(nm["session_trap"]==data["trap"] and nm["_start"]==0x80000000, "Entry or exit")
    emu,ref = prepare(root,hw,data["reference"])
    flash = pin(root/"inputs/boot.bin",HASHES["boot.bin"])
    require(len(os.sched_getaffinity(0))<=SIM_LIMIT,"Excess simulation CPUs")
    if cpu is not None:
        require(cpu in os.sched_getaffinity(0),"CPU outside job mask")
        os.sched_setaffinity(0,{cpu})
    out.mkdir()
    os.nice(6)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_FSIZE,(512<<20,512<<20))
    image = out/"image.bin"
    cmd = list(map(str,[emu,"-i",image,f"--flash={flash}","--ram-size=128MB",f"--diff={ref}",
                        "--max-cycles=80000000","--seed=1","--log-end=0"]))
    env = dict(os.environ,OMP_NUM_THREADS="1",EMU_THREADS="1")
    env.pop("XS_NEGATIVE_VECTOR_TARGET",None)
    info = dict(suite=data["suite"], case=name, hw=hw, hardware=digest(emu), reference=digest(ref),
                index=digest(index), elf=data["elf"], image=case["native"], flash=digest(flash),
                started=time.time(), argv=cmd, cpu=cpu, supervisor=os.getpid())
    if active(root,hw):
        info["t13"]=True
    try:
        with (out/"stdout.log").open("wb") as log,(out/"stderr.log").open("wb") as err:
            with admission(root,emu):
                materialize(build/"guest.bin",image,data,case,nm)
                child=subprocess.Popen(cmd,stdout=log,stderr=err,cwd=out,env=env)
            with child as proc:
                info.update(status="RUNNING",pid=proc.pid,started=time.time())
                save(out/"launch.json",info)
                code=proc.wait()
        info.update(exit_code=code,finished=time.time(),stdout=digest(out/"stdout.log"),stderr=digest(out/"stderr.log"))
        for p,key in ((image,"image"),(emu,"hardware"),(ref,"reference"),(index,"index"),(elf,"elf"),(flash,"flash")):
            pin(p,info[key])
        info.update(replay((out/"stdout.log").read_text(encoding="utf8"),code,(out/"stderr.log").read_bytes(),
                           case,nm["session_trap"],info.get("t13",False),
                           (name,elf,data["elf"]) if data["suite"]=="stream" else None))
    except BaseException as exc:
        info.update(status="FAIL",error=str(exc),finished=time.time())
        save(out/"result.json",info)
        raise
    save(out/"result.json",info)
    print(name,hw,info["status"],[r["cycles"] for r in info["records"]])
    return 0 if info["status"]=="PASS" else 2


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("build",type=Path)
    ap.add_argument("case")
    ap.add_argument("hw",help="prefix, f149 or a validated full-core build directory below root")
    ap.add_argument("out",type=Path)
    ap.add_argument("--cpu",type=int)
    a=ap.parse_args()
    raise SystemExit(run(a.root.resolve(),a.build.resolve(),a.case,a.hw,a.out.resolve(),a.cpu))

"""Read the original T13 observer. A non-observed execution requires an empty stderr."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import tempfile
from common import pin,require

CHECK_SHA="084bebc22e2f4665e5c7a7797e5cd2a6c73220719b4cf228ce3075ae2446bc66"
FIELDS={
 "COUNTER_ENQUEUE":r"cycle=\s*(\d+) rob=(\d+):\s*(\d+) pc=0x([0-9a-f]+) word=0x([0-9a-f]+) empty=(\d+) wait=(\d+) block=(\d+)",
 "CSR_SAMPLE":r"cycle=\s*(\d+) addr=0x([0-9a-f]+) data=0x([0-9a-f]+) wen=(\d+)",
 "RETIRE":r"cycle=\s*(\d+) slot=(\d+) rob=(\d+):\s*(\d+) pc=0x([0-9a-f]+) word=0x([0-9a-f]+) count=(\d+) data=0x([0-9a-f]+)"}


def active(root,hw):
    if hw in ("prefix","f149"):
        return False
    data=json.loads((root/hw/"build-state.json").read_text())
    if data["profile"] not in ("carryT","pairedT","lookT","wideT","kitT"):
        require(data["flags"]["VDOT_T13_TRACE"]=="0","Unexpected observer")
        return False
    require(data["status"]=="LAB_FULLCORE_PASS" and
            {k:data["flags"][k] for k in ("VDOT_T13_TRACE","VDOT_O2_TRACE","VDOT_O2_ELASTIC","VDOT_DOT16")}==
            dict(VDOT_T13_TRACE="1",VDOT_O2_TRACE="0",VDOT_O2_ELASTIC="0",VDOT_DOT16="1"),"Not pure T13")
    return True


def lines(text):
    items={k:[] for k in FIELDS}
    require(text.endswith("\n"),"Missing trace or truncated record")
    for line in text.splitlines():
        head,_,body=line.partition(" ")
        label=head[4:]
        require(head.startswith("T13_") and label in FIELDS,"Unexpected stderr line: "+line[:120])
        m=re.fullmatch(FIELDS[label],body)
        require(m,"Malformed T13 record")
        items[label].append(m.groups())
    for records in items.values():
        require(all(int(x[0])<=int(y[0]) for x,y in zip(records,records[1:])),"Trace time reversal")
    return items


def micro_trace(check,manifest,elf,uart,stderr):
    """Use the unmodified checker for every retired instruction inside the original markers."""
    pin(Path(check.__file__),CHECK_SHA)
    require(check.FIELDS==FIELDS,"T13 formats changed")
    lines(stderr)
    events=check.parse_events(stderr)
    samples=check.trace_windows(events,manifest,check.elf_kernels(elf))
    require(len(samples)==len(uart)==len(manifest["plan"]),"Window count")
    for new,old in zip(samples,uart,strict=True):
        require(all(new[k]==v for k,v in old.items() if k!="stage"),"UART and T13 disagree")
    return dict(counts={k:len(v) for k,v in events.items()},windows=samples)


def stock_checker():
    """Use a pinned release file only. Never import a checker from a log bundle."""
    root=Path(os.environ.get("RUN","."))
    path=Path("workloads/unified-vdot/check.py")
    choices=[root/"dot8/team"/path,Path(__file__).resolve().parents[4]/path]
    checked=next((p for p in choices if p.is_file()),None)
    require(checked is not None,"Need release check.py in RUN/dot8/team/workloads/unified-vdot/")
    spec=importlib.util.spec_from_file_location("_frozen_vdot_micro",pin(checked,CHECK_SHA))
    check=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    require(check.FIELDS==FIELDS,"T13 grammar")
    return check


def stream_trace(stderr,rows,method,name,elf,identity):
    """A stream kernel inherits both T13 markers from the release assembly.
    Verify the entire dynamic region, including loop branches and fences.
    Other applications have counter reads only and must use counters().
    """
    check=stock_checker()
    lines(stderr)
    events=check.parse_events(stderr)
    require(len(rows)==18 and all(r["fields"][:2]==[method,i] and r["fields"][6:]==
            [i//6,i%6,64,8,7,1024] for i,r in enumerate(rows)),"Stream order")
    require(name in ("rvv","rvv4","rvv8","rvvflat","rvvequal",
                     "dot8","pair","quad","quadflat","oct","flat"),"Stream method")
    mode="rvv" if name.startswith("rvv") else "vdot"
    row=dict(id=name,scenario="stream",method=mode,n=64,dots=64)
    plan=[dict(index=method,phase=("cold" if i%6==0 else "warm" if i%6==1 else "measured"),
               repeat=i%6) for i in range(18)]
    manifest=dict(plan=plan,rows={method:row},dataset="three",custom_mask=0xfe00707f,custom_match=0x0200000b)
    with tempfile.TemporaryDirectory() as tmp:
        if isinstance(elf,bytes):
            p=Path(tmp)/"guest.elf"
            p.write_bytes(elf)
        else:
            p=Path(elf)
        kernels=check.elf_kernels(pin(p,identity))
    require(set(kernels)==set(range(6)) and method in kernels,"Stream symbols")
    samples=check.trace_windows(events,manifest,kernels)
    for s,t in zip(samples,rows,strict=True):
        require((s["cycles"],s["instructions"])==(t["cycles"],t["instret"]),"Stream UART and T13 disagree")
    return dict(windows=len(samples),reads=len(events["CSR_SAMPLE"]),events=sum(map(len,events.values())),
                sha256=hashlib.sha256(stderr.encode()).hexdigest(),retire=len(events["RETIRE"]),
                checker=CHECK_SHA,elf=identity)


def counters(stderr,rows):
    """Only the CSR reads have retirement events outside the official markers.
    Verify all three observations for each read, independent of UART values.
    This does not grant full instruction-by-instruction coverage to app code.
    """
    items=lines(stderr)
    expect=[]
    for row in rows:
        if row["overhead_cycles"]:
            expect.append((row["overhead_cycles"],row["overhead_instret"]))
        expect.append((row["cycles"],row["instret"]))
    require(all(len(v)==4*len(expect) for v in items.values()),"Missing or extra CSR events")
    reads=[]
    for i,(q,s,t) in enumerate(zip(items["COUNTER_ENQUEUE"],items["CSR_SAMPLE"],items["RETIRE"],strict=True)):
        addr=(0xc02,0xc00,0xc00,0xc02)[i%4]
        instr=int(q[4],16)
        require(q[1:5]==t[2:6] and int(t[6])==1,"ROB identity")
        require(int(q[0])<=int(s[0])<int(t[0]) and int(s[1],16)==addr and int(s[3])==0,"CSR timeline")
        require(instr>>20==addr and instr&0xff07f==0x2073 and (instr>>7)&31,"Not a counter read")
        value=int(s[2],16)
        require(value==int(t[7],16) and 0<=value<1<<64,"CSR sample/writeback")
        reads.append((int(s[0]),value))
    for k,(cycles,retired) in enumerate(expect):
        a,b,c,d=reads[4*k:4*k+4]
        require(c[0]-b[0]==c[1]-b[1]==cycles and d[1]-a[1]==retired,"Clock, CSR or UART mismatch")
    return dict(windows=len(expect),reads=len(reads),events=sum(map(len,items.values())),
                sha256=hashlib.sha256(stderr.encode()).hexdigest())

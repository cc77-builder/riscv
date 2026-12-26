"""Release the large synthesis process before mapping the flat VFEX0 in ABC.

The only tolerated RTLIL round-trip difference is the order of attributes
attached to the same object. Never sort statements, bits, nets or connections.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from common import digest,pin,require,save

LIB=Path("/usr/lib/x86_64-linux-gnu/libjemalloc.so.2")
CONF="narenas:1,dirty_decay_ms:10,muzzy_decay_ms:0,background_thread:false"


def normalized(path):
    h=hashlib.sha256()
    attributes={}
    with path.open("rb") as f:
        for line in f:
            if line.lstrip().startswith(b"attribute "):
                parts=line.split(maxsplit=2)
                require(len(parts)==3 and parts[1] not in attributes,"Ambiguous RTLIL attributes")
                attributes[parts[1]]=line
            else:
                if attributes:
                    h.update(b"".join(attributes[k] for k in sorted(attributes)))
                    attributes.clear()
                h.update(line)
    require(not attributes,"Stranded RTLIL attributes")
    return h.hexdigest()


def recipe():
    return dict(allocator=digest(LIB),config=CONF,logic_cut=digest(Path(__file__)))


def check(folder,final=True):
    state=json.loads((folder/"logic.json").read_text())
    require(state["status"]=="VFEX0_LOGIC" and state["recipe"]==recipe(),"Different checkpoint flow")
    paths={"logic.il","logic.ys","logic.log","identity.json","design.v","abc.constr"}
    require(set(state["hashes"])==paths,"Incomplete logic checkpoint")
    for name,h in state["hashes"].items():
        pin(folder/name,h)
    if final:
        receipt=json.loads((folder/"roundtrip.json").read_text())
        pin(folder/"logic.json",receipt["checkpoint"])
        expected=receipt["normalized"]
        pin(folder/"restored.il",receipt["restored"])
        require(normalized(folder/"logic.il")==expected==normalized(folder/"restored.il"),"RTLIL round-trip")
    return state


def prepare(out,steps,prior):
    require(steps[-1].startswith("dfflibmap ") and "synth -top ExeUnit -flatten -noabc" in steps,
            "Unexpected VFEX0 pass boundary")
    ys=out/"logic.ys"
    ys.write_text("\n".join([*steps,"write_ilang logic.il"])+"\n")
    if prior is None:
        env=dict(os.environ,LD_PRELOAD=str(LIB),MALLOC_CONF=CONF)
        with (out/"logic.log").open("xb") as log:
            subprocess.run(["yosys","-T","-s","logic.ys"],cwd=out,env=env,stdout=log,
                           stderr=subprocess.STDOUT,check=True,timeout=4500)
        require((out/"logic.il").stat().st_size>1000000,"Truncated VFEX0")
        hashes={k:digest(out/k) for k in
                ("logic.il","logic.ys","logic.log","identity.json","design.v","abc.constr")}
        save(out/"logic.json",dict(status="VFEX0_LOGIC",hashes=hashes,recipe=recipe()))
    else:
        require(prior.parent==Path.cwd() and prior!=out and not (prior/"result.json").exists(),
                "Only resume a local interrupted mapping in a fresh directory")
        state=check(prior,False)
        for name in ("logic.ys","identity.json","design.v","abc.constr"):
            pin(out/name,state["hashes"][name])
        for name in ("logic.il","logic.log","logic.json"):
            shutil.copyfile(prior/name,out/name)
    check(out,False)
    print("VFEX0_LOGIC",digest(out/"logic.json"),flush=True)
    return ["read_ilang logic.il","write_ilang restored.il"]


def verify(out):
    h=normalized(out/"logic.il")
    require(normalized(out/"restored.il")==h,"RTLIL changed across mapping boundary")
    save(out/"roundtrip.json",dict(checkpoint=digest(out/"logic.json"),normalized=h,
                                  restored=digest(out/"restored.il")))

"""Exercise the parent checkpoint boundary and fault handling on the small 0f RTL."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common import digest,pin,require,save
import logic_cut


def check(root,name):
    require((root/"exclusive").exists() and 1<=len(os.sched_getaffinity(0))<=4,"Exclusive build")
    require(name.isidentifier(),"Use a fresh local directory name")
    release=root/"map-unit8-dot"
    log=json.loads((release/"result.json").read_text())
    pin(release/"identity.json",log["identity"])
    require(log["arm"]=="release" and log["top"]=="VDotElastic","0f dot8")
    source=(release/"design.v").read_text()
    require(source.count("VDotElastic")==1,"Expected one top name")
    steps=(release/"map.ys").read_text().replace("VDotElastic","ExeUnit").splitlines()
    def create(suffix):
        dest=root/(name+suffix)
        dest.mkdir()
        (dest/"design.v").write_text(source.replace("VDotElastic","ExeUnit"))
        shutil.copyfile(release/"abc.constr",dest/"abc.constr")
        save(dest/"identity.json",dict(purpose="checkpoint exercise only",release=digest(release/"result.json")))
        return dest
    prior=create("_stop")
    tail=logic_cut.prepare(prior,steps[:7],None)
    require(not (prior/"mapped.json").exists(),"Expected an intermediate")
    bad=create("_invalid")
    with (bad/"design.v").open("a") as f:
        f.write("// Different input\n")
    try:
        logic_cut.prepare(bad,steps[:7],prior)
    except ValueError as e:
        require("Different file:" in str(e) and "design.v" in str(e),"Wrong rejection")
    else:
        raise ValueError("Changed input was not rejected")
    out=create("_resumed")
    require(tail==logic_cut.prepare(out,steps[:7],prior),"Changed pass list")
    (out/"map.ys").write_text("\n".join(tail+steps[7:])+"\n")
    with (out/"map.log").open("xb") as f:
        subprocess.run(["yosys","-T","-s","map.ys"],cwd=out,check=True,stdout=f,stderr=subprocess.STDOUT)
    logic_cut.verify(out)
    logic_cut.check(out)
    net=json.loads((out/"mapped.json").read_text())["modules"]["ExeUnit"]
    ff=sum("DFF" in c["type"] for c in net["cells"].values())
    require(ff==sum(v for k,v in log["cell_counts"].items() if "DFF" in k)==1352,"DFFs after resume")
    receipt=dict(status="RESUMED_FIXTURE",ff=ff,input_change_rejected=True,
                 checkpoint=digest(out/"logic.json"),roundtrip=digest(out/"roundtrip.json"),
                 mapped=digest(out/"mapped.json"),script=digest(Path(__file__)))
    save(out/"tested.json",receipt)
    print(receipt,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("name")
    check(Path.cwd(),ap.parse_args().name)

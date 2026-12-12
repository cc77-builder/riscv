"""Recheck the state cuts, SAT receipts and all 524,288 lane products."""
import argparse
import copy
import json
from pathlib import Path
import zipfile
from check_exu import verify
from common import require, pin, digest, save
from prove_slice import cut
from prove_products import check_net,wrapper


def load(p):
    return json.loads(p.read_text())


def collect(lhs,rhs,proof,products,out):
    require(not out.with_suffix(".json").exists(),"Preserve earlier proof bundles")
    s=load(proof/"result.json")
    p=load(products/"result.json")
    require(s["status"]=="PROVED_MAC_TRANSITION" and p["status"]=="PROVED_E8_PRODUCTS",
            "Both proofs must pass")
    pin(Path(__file__).with_name("prove_slice.py"),s["checker"])
    pin(Path(__file__).with_name("prove_products.py"),p["checker"])
    pin(proof/"result.json",p["proof"])
    for folder,tag,module in ((lhs,"gold","VIMac64b"),(rhs,"gate","VDotMacSlice")):
        verify(folder,"VFEX0")
        raw=s["evidence"][tag]
        for name,h in raw["rtl"].items():
            pin(folder/"VFEX0"/name,h)
        pin(proof/(tag+".v"),raw["sv2v"])
        pin(proof/(tag+".ys"),raw["yosys"]["script"])
        pin(proof/(tag+".log"),raw["yosys"]["log"])
        net,contract=cut(proof/(tag+".json"),module)
        require(net==load(pin(proof/(tag+"-cut.json"),raw["cut"])) and
                json.loads(json.dumps(contract))==s["interface"],"State binding")
    wrong=copy.deepcopy(net)
    pins=wrong["modules"]["VDotMacSlice"]["ports"]["next_walOut_r"]["bits"]
    pins[1],pins[0]=pins[0],pins[1]
    require(wrong==load(proof/"wrong-cut.json") and wrong!=net,"Negative-control wiring")
    for tag,positive in (("same",True),("wrong",False)):
        d=s["evidence"][tag]
        pin(proof/(tag+".ys"),d["script"])
        log=pin(proof/(tag+".log"),d["log"]).read_text()
        require((d["exit"]==0)==positive and
                ("SAT proof finished - no model found: SUCCESS!" in log)==positive and
                ("proof did fail" in log)!=positive,"Unexpected SAT result")
    require(s["evidence"]["gate"]["rtl"]==p["rtl"] and s["state_bits"]==929 and s["inputs"]==216,
            "Slice or interface changed")
    for name,h in p["files"].items():
        pin(products/name,h)
    pin(products/"slice.json",s["evidence"]["gate"]["cut"])
    require(wrapper(contract)==(products/"two.v").read_text(),"Unrolling changed")
    m=load(products/"two.json")["modules"]["TwoEdges"]
    require(check_net(m)==p["lanes"],"Lane verification")
    dest=out.with_suffix(".zip")
    with zipfile.ZipFile(dest,"x",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for folder in (proof,products):
            for f in sorted(folder.iterdir()):
                if f.is_file() and f.name!="slice.json":
                    z.write(f,folder.name+"/"+f.name)
    with zipfile.ZipFile(dest) as z:
        require(z.testzip() is None,"Damaged archive")
    save(out.with_suffix(".json"),dict(status="MAC_AND_E8_CERTIFICATES",archive=digest(dest),
         transition=digest(proof/"result.json"),products=digest(products/"result.json"),
         state_bits=s["state_bits"],inputs=s["inputs"],lanes=p["lanes"],rtl=p["rtl"]))
    print("MAC_AND_E8_CERTIFICATES",dest.stat().st_size)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("old","candidate","slice","products","out"):
        ap.add_argument(k,type=Path)
    a=ap.parse_args()
    collect(a.old,a.candidate,a.slice,a.products,a.out)

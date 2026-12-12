"""Retain a real DiffTest failure and require a same-image, same-DUT retest."""
import argparse
from pathlib import Path
import re
import zipfile
from audit import audit,read
from common import HASHES,REFXS,digest,pin,require,save


def run(root,out):
    before,after,explicit=[root/("mixed-"+s) for s in ("02","03","04")]
    old=root/"mix-prefix-mix16"
    new=root/"mx-prefix-mix16"
    smoke=root/"mix-prefix-mix8"
    group=[root/s for s in ("mt-prefix-mix8","mt-prefix-mix16","mt-f149b-mix8","mt-f149-mix16")]
    runs=[audit(root,before,[smoke]),audit(root,after,[new]),audit(root,explicit,group)]
    require([r["reference"] for r in runs]==[HASHES["reference.so"],REFXS,REFXS],"NEMU profile")
    bad=read(old/"result.json")
    start=read(old/"launch.json")
    good=read(new/"result.json")
    for k in ("hardware","case","hw","image","flash","suite"):
        require(start[k]==bad[k]==good[k],"Changed DUT or input "+k)
    oldref=read(before/"cases.json")
    require(bad["index"]==digest(before/"cases.json") and bad["elf"]==oldref["elf"] and
            bad["image"]==oldref["cases"]["mix16"]["native"] and
            bad["reference"]==start["reference"]==HASHES["reference.so"] and
            bad["status"]=="FAIL" and bad["exit_code"]!=0,"Historical failure")
    require(bad["argv"]==start["argv"] and
            bad["argv"][3:5]+bad["argv"][6:]==good["argv"][3:5]+good["argv"][6:] and
            bad["argv"][5]==f"--diff={root}/inputs/reference.so" and
            good["argv"][5]==f"--diff={root}/refxs16/reference.so","Compare options")
    pin(old/"image.bin",bad["image"])
    require(pin(old/"stderr.log",bad["stderr"]).stat().st_size==0,"Historical stderr")
    log=pin(old/"stdout.log",bad["stdout"]).read_text()
    require("exception pc 00000000800007c4 inst 0e52040b cause 0000000000000002" in log and
            "right= 0x000000000e52040b, wrong = 0x0000000000000000" in log and
            len(re.findall(r"mtval different at pc",log))==1,"Expected mtval mismatch")
    require(runs[2]["meta"]["explicit_tval"] and
            {(x["core"],x["name"]) for x in runs[2]["trials"].values()}==
            {(core,op) for core in ("prefix","f149") for op in ("mix8","mix16")},"Incomplete replay")
    for run in runs:
        for trial in run["trials"].values():
            vl=8 if trial["name"]=="mix8" else 16
            require(trial["fields"]==[vl,16,112,112,8,3840] and trial["instret"]==512,"Test protocol")
    note=dict(status="REPRODUCED_MTVAL_MISMATCH",hardware=bad["hardware"],image=bad["image"],
              old=bad["reference"],xs=good["reference"],cause=2,fault_pc="0x800007c4",
              instruction="0x0e52040b",vl=0,expected_by_old="0x0e52040b",dut="0x0",log=bad["stdout"])
    profile=root/"refxs16"
    files=[profile/f for f in ("hashes.txt","deps.txt","nemu.config","dot8.patch","dot16.patch")]
    for folder in (before,after,explicit,old,new,smoke,*group):
        files.extend(p for p in folder.rglob("*") if p.is_file())
    dest=out.with_suffix(".zip")
    require(not out.with_suffix(".json").exists(),"No overwrites")
    with zipfile.ZipFile(dest,"x",zipfile.ZIP_DEFLATED) as z:
        for f in sorted(files):
            z.write(f,f.relative_to(root))
    save(out.with_suffix(".json"),dict(failure=note,results=runs,evidence=digest(dest)))
    print(note["status"],[(label,t["cycles"]) for row in runs for label,t in row["trials"].items()])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    run(Path.cwd(),ap.parse_args().out.resolve())

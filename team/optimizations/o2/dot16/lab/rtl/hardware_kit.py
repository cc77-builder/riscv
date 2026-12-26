"""Build the two production source patches without editing an existing checkout."""
import argparse
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common import HERE,digest,pin,require,save,sha
from rtl.overlay import RELEASE,git
import byte_overlay as alu
import wide_overlay as fp
from wide_review import review

VENDOR="cadd3c2f43096e253d61296b33ac697be8354e29"
NEMU="a48a11f208ff81ad765591d83271d1b339fb3861"
PATCHES={"dot8.patch":"6c165bf5f94ef0bfb4f894a5f06eb6d620d4a7e0e12f3b1400fa72811f5d24db",
         "dot16.patch":"d803d7bd6c6c89ae759e76477b63e50e680dc6ce56e9e3898259f4e428b91966"}


def vendor(root,work):
    tree=root/"carrytree"
    src=root/"unitwide"
    # Only the first class was separately compiled for the explorations.
    # Restore every unedited class in the production file byte for byte.
    raw=pin(tree/fp.SOURCE,fp.GOLD).read_bytes()
    marker=b"private[vector] class CSA3to2("
    first,tail=raw.split(marker)
    f0=(src/fp.SOURCE.name).read_bytes()
    require(f0==fp.splice(tree).encode(),"FMA proof source")
    f=f0.rstrip()+first[len(first.rstrip()):]+marker+tail
    a=(src/alu.SOURCE.name).read_bytes()
    require(a==alu.chosen_source(tree).encode(),"ALU proof source")
    files={fp.SOURCE:f,fp.SOURCE.with_name(fp.WIDE.name):fp.WIDE.read_bytes(),
           alu.SOURCE:a,alu.SOURCE.with_name(alu.ADDER.name):(src/alu.ADDER.name).read_bytes()}
    after={}
    for p,data in files.items():
        rel=p.relative_to("yunsuan")
        before,updated=[work/d/rel for d in ("a","b")]
        if p in (fp.SOURCE,alu.SOURCE):
            before.parent.mkdir(parents=True,exist_ok=True)
            before.write_bytes((tree/p).read_bytes())
        else:
            require(not (tree/p).exists(),"Would replace a vendor file")
        updated.parent.mkdir(parents=True,exist_ok=True)
        updated.write_bytes(data)
        after[rel.as_posix()]=sha(data)
    result=subprocess.run(["git","diff","--no-index","--no-prefix","--full-index","--binary","--no-ext-diff",
                           "--","a/src","b/src"],cwd=work,stdout=subprocess.PIPE)
    require(result.returncode==1 and result.stdout.count(b"diff --git ")==4,"Vendor patch")
    return result.stdout,after


def assemble(root):
    tree=root/"carrytree"
    base=root/"dot8"
    require(git(base,"rev-parse","HEAD")==RELEASE and git(tree,"rev-parse","HEAD^")==RELEASE and
            git(tree/"yunsuan","rev-parse","HEAD")==git(base/"yunsuan","rev-parse","HEAD")==VENDOR,
            "Wrong release pins")
    widths,_=review(HERE/"evidence")
    for suffix in ("","8"):
        src=root/("unitwide"+suffix)
        require(alu.check_wide(root,src,src/"source.json")==widths[suffix or "16"],"RTL history")
    receipt=json.loads((root/"carry-src/source.json").read_text())
    require(receipt["source_tree"]==git(tree,"rev-parse","HEAD^{tree}"),"Tree identity")
    for name,h in receipt["files"].items():
        pin(tree/name,h)
    files={name:pin(root/"refxs16"/name,h).read_bytes() for name,h in PATCHES.items()}
    files["xiangshan.patch"]=pin(root/"carry-src/shared.patch",receipt["diff"]).read_bytes()
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        files["yunsuan.patch"],after=vendor(root,Path(tmp))
    files["verify.py"]=(HERE/"rtl/verify_kit.py").read_bytes()
    files["README.md"]=(HERE/"rtl/kit-readme.md").read_bytes()
    manifest=dict(revision=RELEASE,vendor=VENDOR,nemu=NEMU,files={k:sha(v) for k,v in files.items()},
                  after=dict(revision=receipt["files"],vendor=after),src=git(tree,"rev-parse","HEAD:src"),
                  control={s:widths[s]["unit"] for s in ("8","16")})
    files["manifest.json"]=(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode()
    return files


def create(root,out):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    files=assemble(root)
    require(files==assemble(root),"Non-deterministic sources")
    with zipfile.ZipFile(out.with_suffix(".zip"),"x") as z:
        for k,v in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(k),v,compress_type=zipfile.ZIP_DEFLATED)
    save(out.with_suffix(".json"),dict(status="DUAL_PATCH_KIT",files={k:sha(v) for k,v in files.items()},
         builder=digest(Path(__file__)),sha256=digest(out.with_suffix(".zip"))))
    print("DUAL_PATCH_KIT",out)


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("out",type=Path)
    create(Path.cwd(),a.parse_args().out)

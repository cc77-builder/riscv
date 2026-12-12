"""Test the distribution in an isolated WSL copy. The originals stay untouched."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common import HERE,digest,pin,require,save,sha
from rtl.overlay import RELEASE,git
from hardware_kit import VENDOR


def commit(folder,title,paths):
    def run(*args):
        subprocess.run(["git","-C",folder,"-c","core.hooksPath=/dev/null","-c","gc.auto=0",
                        "-c","user.name=VDOT local experiment","-c","user.email=vdot@localhost",*args],
                       check=True)
    run("add","--",*paths)
    run("diff","--cached","--check")
    run("commit","--no-gpg-sign","--quiet","-m",title)


def unpack(stem,dest):
    plan=json.loads(stem.with_suffix(".json").read_text())
    require(plan["status"]=="DUAL_PATCH_KIT" and plan["builder"]==digest(HERE/"rtl/hardware_kit.py"),"Kit")
    dest.mkdir()
    with zipfile.ZipFile(pin(stem.with_suffix(".zip"),plan["sha256"])) as z:
        require(z.namelist()==sorted(plan["files"]),"Kit entries")
        for k in z.namelist():
            require(Path(k).name==k and k not in (".",".."),"Kit path")
            data=z.read(k)
            require(sha(data)==plan["files"][k],k)
            (dest/k).write_bytes(data)
    pin(dest/"verify.py",digest(HERE/"rtl/verify_kit.py"))
    return json.loads((dest/"manifest.json").read_text())


def trial(root,stem,dest):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    source=root/"dot8"
    require(git(source,"rev-parse","HEAD")==RELEASE and not git(source,"status","--porcelain"),"Base")
    require(dest.parent==root and not dest.exists(),"Use a fresh directory inside the lab")
    dest.mkdir()
    tree=dest/"tree"
    kit=dest/"kit"
    manifest=unpack(stem,kit)
    tree.mkdir()
    subprocess.run(["rsync","-a","--bwlimit=32768","--exclude=/build/","--exclude=/out/",
                    "--exclude=/team/out/",str(source)+"/",str(tree)+"/"],check=True)
    for repo in (tree,tree/"yunsuan"):
        directory=Path(git(repo,"rev-parse","--absolute-git-dir")).resolve()
        common=Path(git(repo,"rev-parse","--path-format=absolute","--git-common-dir")).resolve()
        require(directory.is_relative_to(tree) and common.is_relative_to(tree),"Nonlocal Git metadata")
    verify=[sys.executable,"-B",str(kit/"verify.py"),str(tree)]
    def run(tag,argv,bad=False):
        with (dest/(tag+".log")).open("xb") as f:
            state=subprocess.run(argv,cwd=dest,stdout=f,stderr=subprocess.STDOUT)
        require(state.returncode!=0 if bad else state.returncode==0,tag)
    run("before",verify)
    run("parent",["git","-C",tree,"apply",kit/"xiangshan.patch"])
    run("vendor",["git","-C",tree/"yunsuan","apply",kit/"yunsuan.patch"])
    run("after",verify+["--applied"])
    # Deliberately change just the fresh copy. Repeat positive verification
    # after restoration. A reversed patch must be checked by the verifier.
    name,=[k for k in manifest["after"]["vendor"] if k.endswith("/VDotWideSum.scala")]
    sample=tree/"yunsuan"/name
    data=sample.read_bytes()
    try:
        sample.write_bytes(data+b"\n")
        run("damaged",verify+["--applied"],True)
        require(("ValueError: "+name) in (dest/"damaged.log").read_text(),"Wrong negative control")
    finally:
        sample.write_bytes(data)
    run("restored",verify+["--applied"])
    commit(tree/"yunsuan","Experiment: preserve byte carries and shorten the FMA sum",
           sorted(manifest["after"]["vendor"]))
    commit(tree,"Experiment: share VIMacU with dot8 and optional dot16",
           sorted(manifest["after"]["revision"])+["yunsuan"])
    require(git(tree,"rev-parse","HEAD^")==RELEASE and git(tree/"yunsuan","rev-parse","HEAD^")==VENDOR and
            git(tree,"rev-parse","HEAD:src")==manifest["src"] and not git(tree,"status","--porcelain") and
            not git(source,"status","--porcelain"),"Checkout changed")
    for prefix,key in ((tree,"revision"),(tree/"yunsuan","vendor")):
        for name,h in manifest["after"][key].items():
            pin(prefix/name,h)
    (dest/"classes.sh").write_bytes((HERE/"classes.sh").read_bytes())
    save(dest/"installation.json",dict(status="PATCH_COPY_PASS",kit=digest(stem.with_suffix(".json")),
         source_tree=git(tree,"rev-parse","HEAD^{tree}"),commit=git(tree,"rev-parse","HEAD"),
         vendor_tree=git(tree/"yunsuan","rev-parse","HEAD^{tree}"),
         vendor_commit=git(tree/"yunsuan","rev-parse","HEAD"),compiler=digest(dest/"classes.sh"),
         logs={p.name:digest(p) for p in sorted(dest.glob("*.log"))}))
    print("PATCH_COPY_PASS",git(tree,"rev-parse","HEAD^{tree}"))


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("stem",type=Path)
    a.add_argument("out",type=Path)
    args=a.parse_args()
    trial(Path.cwd(),args.stem.resolve(),args.out.absolute())

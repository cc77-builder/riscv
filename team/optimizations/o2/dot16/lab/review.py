"""Rebuild and compare the published ledger without a simulation or a build tree."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from common import CC, HERE, pin, require, sha
from compare_micro import BASE, BASE_JSON
from observer import CHECK_SHA
from run import RELEASE


def baseline(root,gitdir):
    cmd=["git","-c","pack.threads=1","-c","core.preloadIndex=false"]
    cmd+=["--git-dir="+str(gitdir)] if gitdir else ["-C",str(HERE)]
    for name,identity in [(BASE,BASE_JSON),(Path("team/workloads/unified-vdot/check.py"),CHECK_SHA)]:
        raw=subprocess.check_output([*cmd,"cat-file","blob",RELEASE+":"+name.as_posix()],
                                    env=dict(os.environ,GIT_NO_LAZY_FETCH="1",GIT_OPTIONAL_LOCKS="0",
                                             GIT_ALLOW_PROTOCOL="",GIT_TERMINAL_PROMPT="0"))
        require(sha(raw)==identity,"Missing or mismatched baseline "+str(name))
        dest=root/"dot8"/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(raw)


def model_inputs(evidence,external,root):
    """One immutable ELF per model cohort can regenerate every variant."""
    from audit import check_ref
    proof=json.loads((evidence/"segment-packing.json").read_text())
    for filename,key in (("model.bin","model"),("coeff.bin","coeff")):
        pin(external/filename,proof[key])
    seen={}
    for p in sorted(evidence.glob("*.json")):
        data=json.loads(p.read_text())
        if data.get("suite")!="bos" or "bundle" not in data:
            continue
        name=data["bundle"]["build"]
        require(name in ("bos-04","bos-05"),"Unknown BOS binary")
        identity=data["elf"],data["index"],data["counter_pcs"]
        if name in seen:
            require(seen[name]==identity,"Different executables for "+name)
            continue
        seen[name]=identity
        exe=pin(external/(name+".elf"),data["elf"])
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            work=Path(temporary)
            (work/"guest.elf").symlink_to(exe)
            subprocess.run([CC+"objcopy","-O","binary",exe,work/"guest.bin"],check=True)
            with zipfile.ZipFile(pin(p.with_suffix(".zip"),data["bundle"]["sha256"])) as z:
                rc=z.read(name+"/cases.json")
                require(sha(rc)==data["index"],"Selector manifest")
                records=json.loads(rc)
                for tag in (*records["cases"],*records["negatives"]):
                    require(tag.isidentifier(),"Unexpected guest label")
                    (work/tag).mkdir()
                    for part in ("reference-result.json","report.bin"):
                        (work/tag/part).write_bytes(z.read(f"{name}/{tag}/{part}"))
            require(check_ref(work,records)==data["counter_pcs"],"BOS guest audit")
        print("VERIFIED",name,len(records["cases"]),"selectors",len(records["negatives"]),"negative controls")
    require(set(seen)=={"bos-04","bos-05"},"Missing external binary proof")


def review(folder,dest=None,tests=False,external=None):
    """Run in a new temporary directory. Do not use the old working directory."""
    evidence=HERE/"evidence"
    if dest:
        require(not dest.exists(),"Supply a fresh output directory")
    with tempfile.TemporaryDirectory(prefix="vdot-verify-") as td:
        root=Path(td)
        baseline(root,folder)
        env=dict(os.environ,RUN=str(root),OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",
                 MKL_NUM_THREADS="1",PYTHONDONTWRITEBYTECODE="1")
        for var in ("OLD","LAB_BUILD_MIB","LAB_ISOLATED","CK","SRC"):
            env.pop(var,None)
        import sys
        if tests:
            subprocess.run([sys.executable,"-B",HERE/"test_lab.py"],env=env,cwd=root,check=True)
        generated=root/"regenerated"
        subprocess.run([sys.executable,"-B",HERE/"report.py",root,generated],env=env,cwd=root,check=True)
        ref=generated/"comparisons.json"
        ledger=json.loads(ref.read_text())
        require(len(ledger["official"])>=8 and len(ledger["workloads"])>=21,"Incomplete result")
        sources=[(ref,evidence/"comparisons.json"),(generated/"总表.md",HERE/"总表.md"),
                 (generated/"对照速览.html",HERE/"对照速览.html")]
        if dest:
            dest.mkdir()
            for p,_ in sources:
                (dest/p.name).write_bytes(p.read_bytes())
            print("Regenerated in",dest)
        else:
            for p,expected in sources:
                require(p.read_bytes()==expected.read_bytes(),"Published document differs: "+p.name)
            print("VERIFIED",len(ledger["inputs"]),"source indexes, exact JSON, Markdown and HTML")
        if external is not None:
            model_inputs(evidence,external,root)
    return ledger


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--git-dir",type=Path,default=os.getenv("GITDB"),
                    help="Local Git object repository if WSL cannot resolve the Windows checkout")
    ap.add_argument("--out",type=Path,help="Write the rebuilt reports to a fresh folder instead of comparing")
    ap.add_argument("--models",type=Path,help="Optional local directory with two guest ELFs, model and witness")
    ap.add_argument("--tests",action="store_true",help="Also run offline checks, including corruption tests")
    args=ap.parse_args()
    review(args.git_dir.resolve() if args.git_dir else None,args.out,args.tests,
           args.models.resolve() if args.models else None)

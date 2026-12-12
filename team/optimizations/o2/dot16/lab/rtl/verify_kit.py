"""Standalone verification of the release base or the two applied hardware patches."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess


def check(ok,message):
    if not ok:
        raise ValueError(message)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(root,*args):
    return subprocess.check_output(["git","-C",root,*args],text=True).strip()


def verify(folder,tree,applied):
    manifest=json.loads((folder/"manifest.json").read_text())
    check(manifest["revision"]=="c0d0a892a8315d34812810445b8d17e32d6050bf" and
          manifest["vendor"]=="cadd3c2f43096e253d61296b33ac697be8354e29","Unrecognized release")
    for name,h in manifest["files"].items():
        p=folder/name
        check(p.resolve().parent==folder.resolve() and not p.is_symlink() and sha(p)==h,name)
    for target,key,patch in ((tree,"revision","xiangshan.patch"),(tree/"yunsuan","vendor","yunsuan.patch")):
        check(Path(git(target,"rev-parse","--show-toplevel")).resolve()==target.resolve(),"Repository")
        check(git(target,"rev-parse","HEAD")==manifest[key],"Expected the pinned uncommitted tree")
        check(not git(target,"diff","--cached","--name-only","--ignore-submodules=all"),"Staged changes")
        modified=set(git(target,"diff","--name-only","--ignore-submodules=all").splitlines())
        added=set(git(target,"ls-files","--others","--exclude-standard").splitlines())
        expected=manifest["after"][key] if applied else {}
        check(modified|added==set(expected),"Wrong file set for "+key)
        for name,h in expected.items():
            p=target/name
            check(p.resolve().is_relative_to(target.resolve()) and not p.is_symlink()
                  and p.is_file() and sha(p)==h,name)
        switches=["--reverse"] if applied else []
        git(target,"apply","--check",*switches,str((folder/patch).resolve()))
    print("PATCHES_VERIFIED" if applied else "RELEASE_VERIFIED")


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("tree",type=Path)
    a.add_argument("--applied",action="store_true")
    ns=a.parse_args()
    verify(Path(__file__).resolve().parent,ns.tree.resolve(),ns.applied)

"""Require the real patched sources and installed compilation products."""
from pathlib import Path
import json
from common import HERE,digest,pin,require,sha
from rtl.overlay import RELEASE,git


def signature(identity):
    return sha(json.dumps(identity,sort_keys=True,separators=(",",":")).encode())


def check_tree(root,tree,identity,qualified=False):
    work=tree.parent
    require(work.parent==root and tree.name=="tree" and not tree.is_symlink() and not work.is_symlink()
            and work.name.startswith("installed-kit-"),"Wrong installation")
    receipt=work/"installation.json"
    stamp=json.loads(receipt.read_text())
    source=HERE/"evidence/hardware-kit.json"
    package=json.loads(pin(source,stamp["kit"]).read_text())
    manifest=json.loads(pin(work/"kit/manifest.json",package["files"]["manifest.json"]).read_text())
    require(package["status"]=="DUAL_PATCH_KIT" and stamp["status"]=="PATCH_COPY_PASS" and
            manifest["revision"]==git(tree,"rev-parse","HEAD^")==RELEASE and
            identity["tree"]==stamp["source_tree"] and identity["commit"]==stamp["commit"] and
            identity["src"]==manifest["src"] and
            manifest["vendor"]==git(tree/"yunsuan","rev-parse","HEAD^") and
            git(tree/"yunsuan","rev-parse","HEAD")==stamp["vendor_commit"] and
            git(tree/"yunsuan","rev-parse","HEAD^{tree}")==stamp["vendor_tree"],"Unverified installation")
    for prefix,key in ((tree,"revision"),(tree/"yunsuan","vendor")):
        for name,h in manifest["after"][key].items():
            pin(prefix/name,h)
    if qualified:
        data=json.loads((HERE/"evidence/kit-check.json").read_text())
        require(data["status"]=="INSTALLED_PAIR_EQUIVALENT" and data["installation"]==digest(receipt)
                and data["source"]==identity["tree"] and data["kit"]==stamp["kit"]
                and data["identity"]==signature(identity),"Unqualified classes")
    return stamp

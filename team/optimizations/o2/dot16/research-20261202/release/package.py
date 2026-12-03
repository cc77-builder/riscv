"""Package verified hardware sources and the archive-linked RV64 example, with one model copy."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import zipfile
from extract_model import extract

HERE=Path(__file__).resolve().parent
BASE="102402089ca063fd2e4b59d374505236e78dca08"
HW="team/optimizations/o2/dot16/rtl-integration/cost/signed8/prefix"


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("git_dir","delivery","out"):ap.add_argument(k,type=Path)
    a=ap.parse_args();b=a.delivery.resolve();meta=json.loads((b/"result.json").read_bytes())
    def frozen(path):
        return subprocess.check_output(["git","--git-dir",a.git_dir,"show",f"{BASE}:{HW}/{path}"])
    items={n:(b/n).read_bytes() for n in ("vdot.elf","libvdot.a")}
    for n,v in items.items():
        if sha256(v).hexdigest()!=meta["files"][n]["sha256"]:raise ValueError(n)
    if sha256(extract(items["vdot.elf"])).hexdigest()!=meta["sha256"]:raise ValueError("Model identity")
    derivation=json.loads(frozen("source/source-derivation.json"));hw={}
    for name,key in [("VDotDatapath.scala","candidate_datapath_sha256"),("VDotElastic.scala","candidate_wrapper_sha256")]:
        blob=frozen("source/"+name);hw[name]=sha256(blob).hexdigest()
        if hw[name]!=derivation[key]:raise ValueError(name)
        items["hardware/"+name]=blob
    meta["hardware"]=dict(name="XiangShan Kunminghu V2 dot16 prefix",source_commit=BASE,
                          source_path=HW+"/source",source_sha256=hw,
                          emu_sha256="6387d998c3f715a9ced1f44c4410f0f29f76780a96ec15c1830c8828ded6f887",
                          emu_archive=HW+"/core/build-02/raw.zip",restore_command="restore_nq.py")
    for name,path in {"vdot_final.h":HERE.parent/"small_layout/vdot_final.h","session.h":HERE.parent/"session_kv/session.h",
                      "vdot_prefix.h":HERE.parent/"small_layout/vdot_prefix.h","cache.h":HERE.parent/"prefix_cache/cache.h",
                      "example.c":HERE.parent/"small_layout/final_app.c","extract_model.py":HERE/"extract_model.py",
                      "README.md":HERE/"复现.md"}.items():items[name]=path.read_bytes()
    items["manifest.json"]=(json.dumps(meta,indent=2)+"\n").encode()
    with zipfile.ZipFile(a.out,"x") as z:
        for name,data in items.items():
            info=zipfile.ZipInfo(name,(2026,12,3,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o100644<<16;z.writestr(info,data,compresslevel=9)
    with zipfile.ZipFile(a.out) as z:
        if z.testzip() or any(z.read(k)!=v for k,v in items.items()):raise ValueError("ZIP readback")
    print(a.out.stat().st_size,sha256(a.out.read_bytes()).hexdigest())


if __name__=="__main__":main()

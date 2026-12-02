"""Extract the production VFEX4 module closure and verify it against both full-core builds."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from prove_prefix_data import digest, require
from restore_nq import BASE, HASHES


def dependencies(top, get, available):
    pending = [top]
    files = {}
    while pending:
        name = pending.pop()
        if name in files:
            continue
        data = get(name+".sv")
        require(re.search(rb"(?m)^module\s+"+name.encode()+rb"\s*\(", data), "Mismatched file/module "+name)
        files[name] = data
        instances = re.findall(rb"(?m)^\s*(\w+)\s+\w+\s*\(", data)
        pending.extend(n.decode() for n in instances if n.decode() in available and n.decode() not in files)
    return files


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("git_dir", type=Path)
    p.add_argument("proof", type=Path, help="Accepted full-core FU evidence root")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    leaf = Path(__file__).resolve().parent
    def frozen(path):
        return subprocess.check_output(["git",f"--git-dir={args.git_dir}","show",f"{BASE}:{path}"])
    meta = json.loads((leaf/"receipts/core-inventories01.json").read_text())
    proof = json.loads((args.proof/"result.json").read_text())
    require(proof["status"]=="PASS" and proof["core_emulators"]==meta["emulators"] and meta["base"]==BASE,
            "Cannot bind to the previously verified cores")
    old = meta["f149_inventory"]
    with zipfile.ZipFile(io.BytesIO(frozen(old["archive"]))) as archive:
        record = archive.read(old["entry"])
        require(digest(record)==old["sha256"],"Wrong original inventory")
        originals = json.loads(record)["generated_files"]
    info = meta["prefix_inventory"]
    index_bytes = frozen(info["index"])
    require(digest(index_bytes)==info["index_sha256"],"Wrong prefix inventory")
    root = "core-build-02/cwd/build/rtl/"
    prefix = {e["name"][len(root):]:e for e in json.loads(index_bytes) if e["name"].startswith(root)}
    names = {n[:-3] for n in prefix if n.endswith(".sv")}
    names.update(n[:-3] for n in meta["f149_only"])
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    manifest = dict(base=BASE,emulators=meta["emulators"],parent="ExeUnit_17",fu="VDotElastic",cores={})
    with zipfile.ZipFile(io.BytesIO(frozen(info["archive"]))) as archive:
        for core in ("prefix","f149"):
            known = proof["sources"][core]["inputs"]
            def get(name):
                if name in known:
                    raw = (args.proof/core/name).read_bytes()
                    require(digest(raw)==known[name]["sha256"],f"Changed recovered input {core} {name}")
                else:
                    raw = archive.read(root+name)
                pinned = originals["rtl/"+name] if core=="f149" else prefix[name]
                require(len(raw)==pinned["bytes"] and digest(raw)==pinned["sha256"],f"Core input changed: {core} {name}")
                return raw
            parent = dependencies(manifest["parent"],get,names)
            unit = dependencies(manifest["fu"],get,names)
            require(set(unit) <= set(parent) and set(unit)=={n[:-3] for n in known}, "Unexpected FU boundary")
            immediate = re.findall(rb"(?m)^  (\w+)\s+\w+\s*\(",parent[manifest["parent"]])
            require(immediate.count(b"ClockGate")==3 and set(immediate)=={b"VDotElastic",b"VFDivSqrt",b"VIDiv",b"ClockGate"},
                    "Unexpected production VFEX4 parent")
            folder = out/core
            folder.mkdir()
            for name,raw in parent.items():
                path = folder/(name+".sv")
                common = out/"prefix"/path.name
                if core=="f149" and common.is_file() and common.read_bytes()==raw:
                    os.link(common,path)
                else:
                    path.write_bytes(raw)
            manifest["cores"][core] = dict(fu=sorted(n+".sv" for n in unit), parent=sorted(n+".sv" for n in parent),
                    pins={n+".sv":digest(b) for n,b in sorted(parent.items())})
    a,b=(manifest["cores"][n]["pins"] for n in ("f149","prefix"))
    manifest["same_sources"] = sorted(n for n in a.keys()&b.keys() if a[n]==b[n])
    manifest["changed_common_names"] = sorted(n for n in a.keys()&b.keys() if a[n]!=b[n])
    require(manifest["changed_common_names"]==["VDotElastic.sv"] and
            a.keys()-b.keys()==meta["f149_only"].keys() and b.keys()-a.keys()==meta["prefix_only"].keys(),
            "Unexpected differing dependency below VFEX4")
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(len(a),len(b),"sources;",len(manifest["same_sources"]),"identical; parent",manifest["parent"])


if __name__=="__main__":
    main()

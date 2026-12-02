"""Reconcile the generated RTL manifests behind the two frozen full-core EMUs."""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

from restore_nq import BASE, HASHES, ROOT


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("git_dir",type=Path)
    p.add_argument("out",type=Path)
    args = p.parse_args()
    project = ROOT+"rtl-integration/"
    original = project+"fullcore/evidence-v1/"
    candidate = project+"cost/signed8/prefix/core/build-02/"

    def frozen(path):
        return subprocess.check_output(["git",f"--git-dir={args.git_dir}","show",BASE+":"+path])

    old_manifest = json.loads(frozen(original+"manifest.json"))
    old_entries = {row["name"]:row for row in old_manifest["members"]}
    new_metadata = frozen(candidate+"archive-members.json")
    new_entries = {row["name"]:row for row in json.loads(new_metadata)}
    selected = "records/native-02/source-snapshot/pre-native-freeze.json"
    with zipfile.ZipFile(io.BytesIO(frozen(original+"raw.zip"))) as z:
        old_emu = sha(z.read("runtime/source/build/emu"))
        record = z.read(selected)
    if old_emu != HASHES["f149"] or sha(record)!=old_entries[selected]["sha256"]:
        raise ValueError("Original emulator or generated inventory mismatch")
    old_files = json.loads(record)["generated_files"]
    old = {k.removeprefix("rtl/"):v for k,v in old_files.items()
           if k.startswith("rtl/") and k.endswith((".sv",".v"))}
    prefix = "core-build-02/cwd/build/rtl/"
    new = {}
    observed = {}
    with zipfile.ZipFile(io.BytesIO(frozen(candidate+"raw.zip"))) as z:
        new_emu = sha(z.read("core-build-02/cwd/build/emu"))
        if new_emu != HASHES["prefix"]:
            raise ValueError("Prefix emulator mismatch")
        for path,meta in new_entries.items():
            if not path.startswith(prefix) or not path.endswith((".sv",".v")):
                continue
            name = path.removeprefix(prefix)
            raw = z.read(path)
            if len(raw)!=meta["bytes"] or sha(raw)!=meta["sha256"]:
                raise ValueError(f"Archived RTL identity mismatch at {name}")
            new[name] = dict(bytes=len(raw),sha256=sha(raw))
            if name in ("LogPerfEndpoint.sv","extern_modules.sv"):
                observed[name] = raw
    same = sorted(k for k in old.keys()&new.keys() if old[k]["sha256"]==new[k]["sha256"])
    changed = (old.keys() & new.keys()) - set(same)
    differing = {k:dict(f149=old[k],prefix=new[k]) for k in sorted(changed)}
    extern = observed["extern_modules.sv"]
    reduced,removed = re.subn(rb"^// external module VDot(?:CarrySaveRows|PrefixFinish20)\n\n",
                              b"",extern,flags=re.MULTILINE)
    if removed!=2 or sha(reduced)!=old["extern_modules.sv"]["sha256"]:
        raise ValueError("Unexpected external-module declarations")
    log_text = observed["LogPerfEndpoint.sv"].decode()
    log_ports = re.search(r"(?s)\bmodule LogPerfEndpoint\((.*?)\);",log_text)[1]
    directions = Counter(re.findall(r"\b(?:input|output|inout)\b",log_ports))
    top_names = [n for n in ("SimTop.sv","XSTop.sv","XSCore.sv") if n in same]
    result = dict(base=BASE,emulators=dict(f149=old_emu,prefix=new_emu),
                  f149_inventory=dict(archive=original+"raw.zip",entry=selected,sha256=sha(record)),
                  prefix_inventory=dict(archive=candidate+"raw.zip",index=candidate+"archive-members.json",
                                        index_sha256=sha(new_metadata),entries_rehashed=len(new)),
                  counts=dict(f149=len(old),prefix=len(new),unchanged=len(same)),
                  unchanged_path_list_sha256=sha("\n".join(same).encode()),unchanged_tops=top_names,
                  differing=differing,
                  f149_only={k:old[k] for k in sorted(old.keys()-new.keys())},
                  prefix_only={k:new[k] for k in sorted(new.keys()-old.keys())},
                  external_manifest_matching_after_removing_two_comment_lines=sha(reduced),
                  prefix_logger_ports={d:directions[d] for d in ("input","output","inout")},
                  prefix_logger_system_tasks=sorted(set(re.findall(r"\$[A-Za-z_][A-Za-z_0-9]*",log_text))),
                  original_logger_bytes_in_f149_bundle="excluded from archive; inventory hash only")
    with args.out.open("x") as f:
        f.write(json.dumps(result,indent=2)+"\n")
    print(result["counts"], sorted(differing), top_names)


if __name__=="__main__":
    main()

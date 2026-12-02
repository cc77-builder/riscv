"""Replay the archived prefix K=768 eight-window guest on the original f149 core."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import subprocess
import time
import zipfile

from restore_nq import BASE, HASHES, ROOT


def sha(data):
    return hashlib.sha256(data).hexdigest()


def module(path):
    spec = importlib.util.spec_from_file_location(path.stem,path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("git_dir",type=Path)
    p.add_argument("inputs",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--cpu",type=int,required=True)
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    inputs = args.inputs.resolve()
    base = "rtl-integration/cost/signed8/prefix/core/k768/"

    def frozen(name):
        return subprocess.check_output(["git",f"--git-dir={args.git_dir}","show",f"{BASE}:{ROOT}{name}"])

    profile = json.loads(frozen(base+"profile.json"))
    with zipfile.ZipFile(io.BytesIO(frozen(base+"raw.zip"))) as z:
        for name in ("run.py","runtime_gate.py"):
            data = z.read("preflight-01/inputs/"+name)
            pin = profile["pins"].get(profile.get("runner" if name=="run.py" else "gate",""))
            # The historical runner is independently pinned by the original archive manifest.
            manifest = json.loads(z.read("MANIFEST.json"))
            item, = [m for m in manifest if m["path"]=="preflight-01/inputs/"+name]
            if sha(data)!=item["sha256"] or (pin and sha(data)!=pin):
                raise ValueError(f"Historical validator mismatch: {name}")
            (out/name).write_bytes(data)
        archived = z.read("target-01/stderr.log")+z.read("target-01/stdout.log")
        original = json.loads(z.read("target-01/checks.json"))
    validate = module(out/"run.py").guest_check
    gate = module(out/"runtime_gate.py")
    if validate(archived,profile["reference"],profile,gate)!=original:
        raise ValueError("Could not reproduce the archived prefix checks")
    with zipfile.ZipFile(io.BytesIO(frozen("whole2/packed-ws/reference-raw.zip"))) as z:
        data = z.read("wsl/reference-02/k768/images/normal/real-w2.bin")
    image = out/"real-w2.bin"
    if sha(data)!=profile["image_sha256"] or profile["pins"][profile["emu"]]!=HASHES["prefix"]:
        raise ValueError("Original guest or prefix identity mismatch")
    image.write_bytes(data)
    for local,key in (("f149",None),("reference.so","reference"),("boot.bin","flash")):
        digest=sha((inputs/local).read_bytes())
        if digest!=HASHES[local] or (key and digest!=profile["pins"][profile[key]]):
            raise ValueError(f"Input identity mismatch: {local}")
    profile["image"] = str(image)
    argv = [str(inputs/"f149"),"-i",str(image),f"--flash={inputs/'boot.bin'}","--ram-size="+profile["ram_size"],
            f"--diff={inputs/'reference.so'}",f"--max-cycles={profile['max_cycles']}",f"--seed={profile['seed']}"]
    os.sched_setaffinity(0,{args.cpu})
    os.nice(5)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_FSIZE,(profile["stream_limit_bytes"],profile["stream_limit_bytes"]))
    env = dict(os.environ, OMP_NUM_THREADS="1", EMU_THREADS="1")
    env.pop("XS_NEGATIVE_VECTOR_TARGET",None)
    with (out/"stdout.log").open("wb") as stdout, (out/"stderr.log").open("wb") as stderr:
        with subprocess.Popen(argv,cwd=out,stdout=stdout,stderr=stderr,env=env) as job:
            launch = dict(argv=argv,pid=job.pid,supervisor=os.getpid(),started_unix=time.time(),cpu=args.cpu)
            (out/"launch.json").write_text(json.dumps(launch,indent=2)+"\n")
            code = job.wait()
    stderr = (out/"stderr.log").read_bytes()
    stdout = (out/"stdout.log").read_bytes()
    result = dict(status="FAIL",exit_code=code,guest_sha256=sha(data),hardware_sha256=HASHES["f149"],
                  reference_sha256=HASHES["reference.so"],flash_sha256=HASHES["boot.bin"],
                  prefix_hardware_sha256=HASHES["prefix"],prefix=original,
                  stdout_sha256=sha(stdout),stderr_sha256=sha(stderr),raw=str(out))
    try:
        if code:
            raise ValueError(f"EMU exit code {code}")
        result["f149"] = validate(stderr+stdout,str(inputs/"reference.so"),profile,gate)
        result["status"]="PASS"
    finally:
        (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    return 0


if __name__=="__main__":
    raise SystemExit(main())

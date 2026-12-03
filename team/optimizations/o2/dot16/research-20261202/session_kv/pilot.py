"""Measure caller-owned state for two interleaved exact-capacity trained-model sessions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.trained_screen import CHECKPOINT_SHA,SOURCE,convert
from reuse_oracle import FROZEN,compile_upstream


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("git_dir","checkpoint","out"):ap.add_argument(n,type=Path)
    a=ap.parse_args();out=a.out.resolve();out.mkdir()
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp);ckpt=tmp/"trained.bin";raw=convert(a.checkpoint,ckpt)
        exe,pins=compile_upstream(a.git_dir,tmp,HERE/"pilot.c")
        data=subprocess.run([exe,ckpt],capture_output=True,text=True)
        (out/"stdout.log").write_text(data.stdout);(out/"stderr.log").write_text(data.stderr)
        data.check_returncode()
    lines=data.stdout.splitlines()
    steps=[list(map(int,v.split()[1:])) for v in lines if v.startswith("STEP ")]
    sizes,=[list(map(int,v.split()[1:])) for v in lines if v.startswith("BYTES ")]
    if [(v[0],v[1]) for v in steps]!=[(0,0),(1,0),(0,1),(1,1),(1,2)] or sizes!=[148388,24,27648,41472]:
        raise ValueError("Unexpected session trace or allocation extent")
    one=FROZEN["host-state-p0.bin"][0];shared,descriptor,*storage=sizes
    total=shared+2*descriptor+sum(storage)
    result=dict(source=SOURCE,fp32_sha256=CHECKPOINT_SHA,gs32_sha256=sha256(raw).hexdigest(),sources=pins,
                workers=1,capacities=[2,3],state_bytes=2*one,shared_bytes=shared,descriptor_bytes=descriptor,
                kv_bytes=storage,candidate_state_bytes=total,percent_state_saved=100*(1-total/(2*one)),
                steps=steps,checks=["all_work_vectors","all_logits","active_attention","every_reached_key_and_value",
                                    "flags","position_and_model","capacities_and_guards","damaged_key"])
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))


if __name__=="__main__":main()

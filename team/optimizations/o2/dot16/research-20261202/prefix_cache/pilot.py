"""Check two divergent continuations of the same cached prefix in frozen upstream code."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from reuse_oracle import REVISION, FROZEN, check_frozen, compile_upstream, read_record


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("git_dir",type=Path)
    ap.add_argument("fixture",type=Path)
    ap.add_argument("out",type=Path)
    a=ap.parse_args()
    out=a.out.resolve()
    out.mkdir()
    size=FROZEN["host-state-p0.bin"][0]
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        binary,pins=compile_upstream(a.git_dir,Path(scratch),HERE/"pilot.c")
        with subprocess.Popen([binary],stdout=subprocess.PIPE) as proc:
            for name in FROZEN:
                data=read_record(proc.stdout,FROZEN[name][0])
                check_frozen(name,data,a.fixture)
            first=sha256(data).hexdigest()
            second=read_record(proc.stdout,size)
            cache_bytes=int.from_bytes(read_record(proc.stdout,8),"little")
            if proc.stdout.read(1) or proc.wait() or second==data:
                raise ValueError("Unexpected continuation results")
    (out/"branch-31999.bin").write_bytes(second)
    result=dict(status="PASS",revision=REVISION,prefix=[1,7],full_bytes_compared=size,
                branch_sha256={"19":first,"31999":sha256(second).hexdigest()},cache_bytes=cache_bytes,
                misses=["different token","different model binding","short buffer"],source_sha256=pins)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))


if __name__=="__main__":main()

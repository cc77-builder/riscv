"""Screen four-row packed dot results on f149 with an exact restricted input.
The optimistic schedule issues one arithmetic instruction per 4x16 dot. The
serial schedule issues four independent dot16s per result and models the data
read issue cost, without implementing a new decoder or architectural operation.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from restore_nq import HASHES
from small_layout.pilot import build, inputs, run


def schedule(kernel, policy, k, tiles):
    first = kernel.index("  vl8re8.v v16, (a2)")
    end = kernel.index("  vfcvt.f.x.v v10, v10", first)
    if kernel[first:end].count(".word") != 16:
        raise ValueError("Original eight-row instruction sequence changed")
    ops = ["  vl8re8.v v16, (a2)", "  addi t6, a2, 128", "  vl8re8.v v24, (t6)"]
    for dest,weight,act in ((0,16,14),(1,20,14),(2,24,15),(3,28,15)):
        if policy == "serial":
            # These architecturally executed lanes are zero in the restricted fixture.
            # Keep each extra register read and arithmetic issue, then issue the useful lane.
            for offset in (1,2,3):
                ops.append(f"  .insn r 0x0b, 0, 7, x{weight+offset}, x{weight+offset}, x{act}")
        ops.append(f"  .insn r 0x0b, 0, 7, x{dest}, x{weight}, x{act}")
    ops.extend(("  vsetivli zero, 8, e32, m2, tu, mu","  vadd.vv v10, v0, v2"))
    return kernel[:first]+"\n".join(ops)+"\n"+kernel[end:]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("policy",choices=("optimistic","serial"))
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args()
    root,out=a.root.resolve(),a.out.resolve()
    os.sched_setaffinity(0,{a.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for name in ("f149","reference.so","boot.bin"):
        if sha256((root/"inputs"/name).read_bytes()).hexdigest()!=HASHES[name]:
            raise ValueError(name)
    out.mkdir()
    k,rows=288,96
    blobs,offline=inputs(root,k,rows)
    original=np.frombuffer(blobs["weights"],dtype="i1").reshape(-1,9,8,2,16).copy()
    original[:,:,[1,2,3,5,6,7],:,:]=0
    blobs["weights"]=original.tobytes()
    gold=np.frombuffer(blobs["expected"],dtype="<u4").copy().reshape(-1,8)
    gold[:,[1,2,3,5,6,7]]=0
    blobs["expected"]=gold.tobytes()
    packed=original.transpose(0,1,3,2,4).copy()
    if not np.array_equal(original,packed.transpose(0,1,3,2,4)):
        raise ValueError("Lossless half-major layout mismatch")
    image,symbols=build(root,out,k,rows//8,blobs,a.policy,transform_variant=schedule)
    baseline=run(root,out/"baseline",image,symbols,2,offline)
    candidate=run(root,out/a.policy,image,symbols,3,offline,weights=packed.tobytes())
    bad=run(root,out/"corrupt_gold",image,symbols,3,offline,negative=True,weights=packed.tobytes())
    if baseline["fcsr"]!=candidate["fcsr"]:
        raise ValueError("FP flags differ")
    result=dict(policy=a.policy,k=k,rows=rows,nonzero_rows=rows//4,
                baseline=baseline,candidate=candidate,negative=bad,new_instruction_executed=False)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))


if __name__=="__main__":
    main()

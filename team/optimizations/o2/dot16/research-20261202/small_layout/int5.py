"""Losslessly encode signed INT5 blocks and measure their inline RVV decode cost."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import sys

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from build_forward import replace_once
from restore_nq import HASHES
from small_layout.pilot import build, inputs, run


def encode(data):
    q=np.frombuffer(data,dtype="i1").reshape(-1,8,2,16)
    if q.min() < -16 or q.max() > 15:
        raise ValueError("Retain the original INT8 block")
    low, high = q[:,:,0,:].reshape(-1,128), q[:,:,1,:].reshape(-1,128)
    packed=np.empty((len(q),160),dtype="u1")
    packed[:,:128] = (low & 15) | ((high & 15) << 4)
    packed[:,128:144] = np.packbits(low < 0,axis=1,bitorder="little")
    packed[:,144:160] = np.packbits(high < 0,axis=1,bitorder="little")
    return packed.tobytes()


def decode(data):
    p=np.frombuffer(data,dtype="u1").reshape(-1,160)
    low=(p[:,:128] & 15).astype("i1")-16*np.unpackbits(p[:,128:144],axis=1,bitorder="little").astype("i1")
    high=(p[:,:128] >> 4).astype("i1")-16*np.unpackbits(p[:,144:160],axis=1,bitorder="little").astype("i1")
    return np.stack((low.reshape(-1,8,16),high.reshape(-1,8,16)),axis=2).tobytes()


def kernel(source, variant, k, tiles):
    start=source.index("  vl8re8.v v16, (a2)")
    end=source.index("  vsetvli t6, zero, e32, m8",start)
    if source[start:end].count(".word")!=16:
        raise ValueError("INT8 baseline changed")
    body=["  vsetvli t6, zero, e8, m8, ta, mu","  vl8re8.v v16, (a2)",
          "  vsrl.vi v24, v16, 4","  vand.vi v16, v16, 15",
          "  addi t6, a2, 128","  vlm.v v0, (t6)","  vadd.vi v16, v16, -16, v0.t",
          "  addi t6, a2, 144","  vlm.v v0, (t6)","  vadd.vi v24, v24, -16, v0.t",
          "  vsetivli zero, 16, e8, m1, ta, mu"]
    for dest_base,weight,activation in ((0,16,14),(16,24,15)):
        for row in range(8):
            body.append(f"  .insn r 0x0b, 0, 7, x{dest_base+row}, x{weight+row}, x{activation}")
    source=source[:start]+"\n".join(body)+"\n"+source[end:]
    source=replace_once(source,"vadd.vv v0, v0, v24","vadd.vv v0, v0, v16")
    return replace_once(source,"addi a2, a2, 256","addi a2, a2, 160")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--cpu",type=int,required=True)
    a=ap.parse_args()
    root,out=a.root.resolve(),a.out.resolve()
    os.sched_setaffinity(0,{a.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE,(64<<20,64<<20))
    for name in ("f149","reference.so","boot.bin"):
        if sha256((root/"inputs"/name).read_bytes()).hexdigest()!=HASHES[name]:raise ValueError(name)
    out.mkdir()
    k,rows=288,96
    blobs,offline=inputs(root,k,rows)
    packed=encode(blobs["weights"])
    corners=np.tile(np.arange(-16,16,dtype="i1"),8).tobytes()
    if decode(packed)!=blobs["weights"] or decode(encode(corners))!=corners:
        raise ValueError("Weight bits changed")
    for val in (-128,-17,16,127):
        bad=np.zeros(256,dtype="i1");bad[37]=val
        try:encode(bad.tobytes())
        except ValueError:pass
        else:raise ValueError("Out-of-range values must use the ordinary format")
    img,syms=build(root,out,k,rows//8,blobs,"int5",transform_variant=kernel)
    base=run(root,out/"int8",img,syms,2,offline)
    candidate=run(root,out/"int5",img,syms,3,offline,weights=packed)
    negative=run(root,out/"corrupt_gold",img,syms,3,offline,negative=True,weights=packed)
    if candidate["fcsr"]!=base["fcsr"]:raise ValueError("FP flags changed")
    result=dict(rows=rows,k=k,int8_bytes=len(blobs["weights"]),int5_bytes=len(packed),
                original=base,candidate=candidate,negative=negative)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n");print(json.dumps(result))


if __name__=="__main__":
    main()

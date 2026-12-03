"""Export the compact model directly from the original fixed-shape weights.bin."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from small_embedding.compact_model import header, MAGIC, SECTION_BYTES
from small_layout.model_layout import MODEL_BYTES, scale_fields


def write_model(raw, stream):
    if raw.stat().st_size != MODEL_BYTES:
        raise ValueError(f"Expected {MODEL_BYTES} bytes for the fixed six-layer model")
    data=np.memmap(raw,mode="r",dtype="u1")
    prefix, offsets, total=header()
    stream.truncate(total)
    stream.write(prefix)
    stream.write(data[:SECTION_BYTES[0]])
    fields=list(scale_fields())
    main_ids=[1+kind*6+layer for kind in (0,1,2,3,4,6) for layer in range(6)]+[0]
    for ids, weight_base, scale_base in ((main_ids,offsets[1],offsets[3]),(range(31,37),offsets[2],offsets[4])):
        panel=0
        for index in ids:
            scale_addr,rows,groups=fields[index]
            k=groups*32
            weights=np.frombuffer(data,dtype="i1",count=rows*k,offset=scale_addr-rows*k).reshape(rows,groups,32)
            scales=np.frombuffer(data,dtype="<u4",count=rows*groups,offset=scale_addr).reshape(rows,groups)
            for row in range(0,rows,288):
                take=min(rows-row,288)
                q=np.zeros((36,groups,8,32),dtype="i1")
                s=np.full((36,groups,8),0x3f800000,dtype="<u4")
                q[:take//8]=weights[row:row+take].reshape(-1,8,groups,32).transpose(0,2,1,3)
                s[:take//8]=scales[row:row+take].reshape(-1,8,groups).transpose(0,2,1)
                stream.seek(weight_base+panel*q.nbytes)
                stream.write(q)
                stream.seek(scale_base+panel*s.nbytes)
                stream.write(s)
                panel+=1
        if panel != (172 if weight_base==offsets[1] else 6):
            raise ValueError("Panel count differs from serialized format")
    return total


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("weights",type=Path,help="R2 raw quantized weights.bin including RMS fields")
    ap.add_argument("out",type=Path,help="new output directory")
    args=ap.parse_args()
    src=args.weights.resolve(strict=True)
    args.out.mkdir()
    tmp=args.out/"model.tmp"
    target=args.out/"model.bin"
    try:
        with tmp.open("xb") as stream:
            size=write_model(src,stream)
        h=sha256()
        with tmp.open("rb") as stream:
            while block:=stream.read(1<<20):h.update(block)
        if tmp.stat().st_size!=size:raise ValueError("Incomplete model")
        tmp.replace(target)
        result=dict(format=MAGIC.decode(),source_bytes=src.stat().st_size,model_bytes=size,sha256=h.hexdigest())
        (args.out/"model.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result))
    finally:
        tmp.unlink(missing_ok=True)


if __name__=="__main__":
    main()

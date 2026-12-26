"""Paired ABI-preserving signed INT8 C8, 8 rows of length 32."""
import argparse
from pathlib import Path
import random
import struct
from common import HERE, digest, fixture, link, pin, qualify, require


def build(root,out,sweep=False):
    out.mkdir()
    gemv=pin(root/"c8/gemv.o","f8bc13daeead98a414f313600a5778c96ac95a66b5bcb5c714ea3b98e0d25ab3")
    rng=random.Random(77819)
    values=[
        [rng.randrange(-128,128) for _ in range(288)],
        [(-128,127,0,-1,1)[(i//32+i%32)%5] for i in range(288)],
        [-128]*32 + [127]*32 + [rng.choice([-128,127]) for _ in range(192)] + [-128]*32,
    ]
    data=bytes(v&255 for block in values for v in block)
    expected=bytearray()
    for block in values:
        for r in range(8):
            score=sum(block[r*32+i]*block[256+i] for i in range(32))
            expected.extend(struct.pack("<i12x",score))
    (out/"ax.bin").write_bytes(data)
    (out/"expected.bin").write_bytes(expected)
    fixture(out,dict(input=out/"ax.bin",copy_input=out/"ax.bin",expected=out/"expected.bin"))
    flags=["-I"+str(root/"c8/include")]
    objects=[HERE/"c8.c",HERE/"c8.S",out/"fixture.S",gemv]
    names=["dot8","rvv","dot16"]
    extras={}
    if sweep:
        flags.append("-DDOT8_SWEEP")
        objects.append(HERE/"c8_dot8.S")
        names.extend(["offset","slide"])
        extras["dot8_kernels"]=digest(objects[-1])
    nm=link(root,out,objects,flags)

    def check(method,rows):
        require(len(rows)==13,"C8 window count")
        for i,r in enumerate(rows):
            require(r[:4]==(method,i,0,0) and r[5]>0 and
                    r[6:]==((i-1)//4 if i else 0,16 if i else 1,8,0,7,128),r)

    cases={name:(i,13) for i,name in enumerate(names)}
    qualify(root,out,nm,cases,"c8",dict(object=digest(gemv),ax=digest(out/"ax.bin"),
            expected=digest(out/"expected.bin"),kernel=digest(HERE/"c8.S"),**extras),check,
            [("corrupt_high","dot16","expected",127,3), ("corrupt_low","dot8","expected",0,3)])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--dot8-designs",action="store_true")
    a=ap.parse_args()
    build(a.root.resolve(),a.out.resolve(),a.dot8_designs)

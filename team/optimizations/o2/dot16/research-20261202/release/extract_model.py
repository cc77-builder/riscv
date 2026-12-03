"""Extract the single deployed model from the included RV64 ELF."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import struct

MODEL_SHA="daaa7f9c93d71e90aa58cc62ab1b77ff3e938e3e614de95f7177305be21f4b4b"
SIZE=12744196


def extract(image):
    if image[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",image,18)[0]!=243:
        raise ValueError("Expected little-endian RV64 ELF")
    phoff=struct.unpack_from("<Q",image,32)[0]
    entsize,count=struct.unpack_from("<HH",image,54)
    for k in range(count):
        kind,flags,where,va,pa,length=struct.unpack_from("<IIQQQQ",image,phoff+k*entsize)
        if kind!=1:continue
        start=where
        while (at:=image.find(b"XSQRB001",start,where+length))>=0:
            blob=image[at:at+SIZE]
            if at+SIZE<=where+length and (va+at-where)%64==0 and sha256(blob).hexdigest()==MODEL_SHA:return blob
            start=at+1
    raise ValueError("Qualified model not found")


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__);ap.add_argument("elf",type=Path);ap.add_argument("out",type=Path)
    a=ap.parse_args();blob=extract(a.elf.read_bytes())
    with a.out.open("xb") as f:f.write(blob)

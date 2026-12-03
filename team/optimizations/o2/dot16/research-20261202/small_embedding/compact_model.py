"""Export one fixed-shape read-only model for the dot16 and standard RVV consumers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from small_layout.model_layout import convert, scale_fields

HEADER = struct.Struct("<8s14I")
MAGIC = b"XSD16C01"
SHAPES = (288, 768, 6, 6, 32000, 32)
SECTION_BYTES = (14976, 172*82944, 6*221184, 172*10368, 6*27648)


def header():
    offsets = []
    size = HEADER.size
    for length in SECTION_BYTES:
        offsets.append(size)
        size += length
    return HEADER.pack(MAGIC,*SHAPES,*offsets,size,0,0), offsets, size


def build(fixture):
    files = ("weights.bin", "embedding.bin", "packed.bin", "tail-scales.bin", "w2-packed.bin")
    lengths = {name: (fixture/name).stat().st_size for name in files}
    original = (fixture/files[0]).read_bytes()
    swizzled, tails = convert(original, (fixture/files[3]).read_bytes())
    fields = list(scale_fields())
    layout = json.loads((fixture/"matrix-layout.json").read_text())
    main_q, w2_q = (fixture/files[2]).read_bytes(), (fixture/files[4]).read_bytes()
    main_s, w2_s = bytearray(), bytearray()
    ids = [1+6*kind+layer for kind in (0,1,2,3,4,6) for layer in range(6)] + [0]
    padded = 0
    def compare_q(stored, offset, source, rows, groups):
        tiles = rows//8
        decoded = np.frombuffer(stored, dtype="i1", count=rows*groups*32, offset=offset)
        decoded = decoded.reshape(tiles,groups,8,32).transpose(0,2,1,3).reshape(rows,-1)
        wanted = np.frombuffer(original,dtype="i1",count=rows*groups*32,offset=source).reshape(rows,-1)
        if not np.array_equal(decoded,wanted):
            raise ValueError("Packed INT8 weights differ from the original")
    for meta, index in zip(layout, ids, strict=True):
        start, rows, groups = fields[index]
        if meta["rows"] != rows or meta["first_block"]*10368 != len(main_s) or groups != 9:
            raise ValueError("Matrix descriptor differs")
        compare_q(main_q, meta["first_block"]*82944, start-rows*288, rows, groups)
        for row in range(0,rows,288):
            panel = swizzled[start+row*36:start+min(rows,row+288)*36]
            if rows-row < 288:
                full = tails[padded*10368:(padded+1)*10368]
                if not full.startswith(panel):
                    raise ValueError("Tail scale prefix differs")
                panel = full
                padded += 1
            main_s.extend(panel)
    for layer, (begin, rows, groups) in enumerate(fields[31:37]):
        compare_q(w2_q, layer*221184, begin-rows*768, rows, groups)
        w2_s.extend(swizzled[begin:begin+rows*groups*4])
    if (padded,len(main_q),len(w2_q),len(main_s),len(w2_s)) != (13,172*82944,6*221184,172*10368,6*27648):
        raise ValueError("Unexpected fixed-model section extent")
    # A tied classifier supplies every coordinate of the omitted FP32 input table.
    original_embeddings = np.memmap(fixture/files[1], dtype="<f4", mode="r", shape=(4000,8,9,32))
    begin = layout[-1]["first_block"]
    q = np.frombuffer(main_q, dtype="i1", count=32000*288, offset=begin*82944).reshape(4000,9,8,32)
    s = np.frombuffer(main_s, dtype="<f4", count=32000*9, offset=begin*10368).reshape(4000,9,8,1)
    for first in range(0,4000,64):
        sl = slice(first,first+64)
        embedded=(q[sl].astype("<f4")*s[sl]).transpose(0,2,1,3)
        if not np.array_equal(embedded.view("<u4"),original_embeddings[sl].view("<u4")):
            raise ValueError("FP32 embedding cannot be reconstructed losslessly")
    sections = [original[:14976],main_q,w2_q,main_s,w2_s]
    prefix, offsets, _ = header()
    if tuple(map(len,sections)) != SECTION_BYTES:
        raise ValueError("Section size differs from the compact format")
    payload = b"".join((prefix,*sections))
    receipt = dict(format=MAGIC.decode(), fields=dict(zip(("rms","q288","q768","s288","s768"),offsets)),
                   input_files=lengths, input_bytes=sum(lengths.values()), model_bytes=len(payload),
                   bytes_saved=sum(lengths.values())-len(payload), tensors_verified=len(fields),
                   embedding_words_verified=9216000, sha256=sha256(payload).hexdigest())
    return payload, receipt


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fixture",type=Path)
    ap.add_argument("out",type=Path,help="new output directory")
    args=ap.parse_args()
    payload, receipt = build(args.fixture)
    args.out.mkdir()
    (args.out/"model.bin").write_bytes(payload)
    (args.out/"model.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(json.dumps(receipt))


if __name__=="__main__":
    main()

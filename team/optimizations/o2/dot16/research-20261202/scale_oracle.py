"""Decode the frozen row-major model into scale-buffer bytes, without using either packer."""
from array import array
import hashlib
import json
from pathlib import Path

W2_METHODS={"w2_packed_nq":0x4e375731,"w2_packed_pq":0x50375731}
FUSED_PACKED = 0x57564631
FUSED_PACKED_CLASS = 0x42564631
TABLE_BYTES={"panel_scales":172*288*9*4,"w2_scales":6*288*24*4}


def expected_scale_bytes(method):
    if method in W2_METHODS.values():
        return TABLE_BYTES["w2_scales"]
    if method in (0x4e575331,0x50575331,0x57434c31,0x51443431,0x51443432,FUSED_PACKED,FUSED_PACKED_CLASS):
        return sum(TABLE_BYTES.values())
    return 0

def buffers(fixture):
    weights=(fixture/"weights.bin").read_bytes()
    table=(fixture/"tail-scales.bin").read_bytes()
    offset=(2*6*288+288)*4
    def read_scales(rows,k):
        nonlocal offset
        offset+=rows*k
        end=offset+rows*k//32*4
        scales=weights[offset:end]
        offset=end
        return scales
    token=read_scales(32000,288)
    layers=[]
    for kind in range(7):
        rows,k=(288,288) if kind<4 else ((288,768) if kind==5 else (768,288))
        layers.append([read_scales(rows,k) for _ in range(6)])
    if offset!=len(weights):raise ValueError("Model extent mismatch")
    def append_panel(dest,data,groups):
        words=memoryview(data).cast("I")
        if len(words)!=288*groups:raise ValueError("Panel extent mismatch")
        for first in range(0,288,8):
            for g in range(groups):
                dest.extend(words[(first+lane)*groups+g] for lane in range(8))
    result=array("I");result2=array("I");tail=0
    matrices=[s for kind in (0,1,2,3,4,6) for s in layers[kind]]+[token]
    layout=json.loads((fixture/"matrix-layout.json").read_text())
    for meta,scales in zip(layout,matrices,strict=True):
        if len(scales)!=meta["rows"]*9*4 or meta["first_block"]!=len(result)//(288*9):
            raise ValueError("Model/fixture matrix layout mismatch")
        for row in range(0,meta["rows"],288):
            panel=scales[row*36:(row+288)*36]
            if len(panel)!=288*36:
                padded=table[tail*288*36:(tail+1)*288*36]
                if not padded.startswith(panel):raise ValueError("Padded rows disagree with model")
                panel=padded;tail+=1
            append_panel(result,panel,9)
    if tail!=13 or len(result)!=172*288*9:raise ValueError("Missing panels")
    for scales in layers[5]:append_panel(result2,scales,24)
    return {"panel_scales":result.tobytes(),"w2_scales":result2.tobytes()}


def compare(out,fixture,tables=TABLE_BYTES):
    audit={}
    for name,expected in buffers(fixture).items():
        if name not in tables: continue
        observed=(out/(name+".bin")).read_bytes()
        audit[name]={"bytes":len(expected),"match":expected==observed,"sha256":hashlib.sha256(observed).hexdigest()}
    return audit

"""Use a restricted, bit-exact stimulus to time group-dot scheduling on original dot16."""
import hashlib
import json
from pathlib import Path
import random
import shutil
import struct


def prepare(source, stream=False):
    here=Path(__file__).resolve().parent
    shutil.copyfile(here/("stream_main.c" if stream else "schedule_main.c"),source/"main.c")
    # The old dot16 writes only lane zero. With zero rows 1..3 in every four-row block,
    # both operations produce exactly the same destination bits at every instruction.
    grouped=(source/"quad_grouped.S").read_text()
    start=grouped.index(".macro inplace ")
    probe=grouped[start:].replace("(9<<25)","(7<<25)").replace("research_quad_grouped","research_quad_schedule")
    probe=probe.replace("vsetivli zero, 4, e32, m1, ta, ma","vsetivli zero, 16, e8, m1, ta, ma")
    assert probe.count("(7<<25)")==1 and probe.count(" 16, e8, m1,")==1
    (source/"schedule.S").write_text(".option push\n.option norvc\n.option norelax\n.text\n"+probe)
    make=source/"Makefile"
    make.write_text(make.read_text().replace("SRCS = quad.S","SRCS = schedule.S quad.S"))

    fixture=source.parent/"schedule-fixture"
    fixture.mkdir()
    asm=['.section .rodata.fixture,"a"']
    hashes={}
    def save(name,data):
        dest=fixture/(name+".bin");dest.write_bytes(data)
        asm.extend([".balign 4096" if stream else ".balign 64",".global "+name,name+":",f'.incbin "{dest}"'])
        hashes[name]=hashlib.sha256(data).hexdigest()
    rng=random.Random(0x47505258)
    for k in ((288,) if stream else (288,768)):
        groups=k//32
        act=[[rng.randrange(-65,65) for _ in range(k)] for _ in range(2)]
        xs=[[2.0**(-1-(i+j)%2) for i in range(groups)] for j in range(2)]
        w=bytearray();transposed=bytearray();scales=[];gold=[[],[]]
        for tile in range(36*(16 if stream else 1)):
            outputs=[[0.0]*8 for _ in range(2)]
            for group in range(groups):
                rows=[[rng.randrange(-65,65) if row%4==0 else 0 for _ in range(32)] for row in range(8)]
                for row in rows: w.extend(x & 255 for x in row)
                for chunk in range(8):
                    for row in rows:transposed.extend(x & 255 for x in row[chunk*4:chunk*4+4])
                for lane,row in enumerate(rows):
                    ws=2.0**(-1-(tile+lane+group)%3);scales.append(ws)
                    for j in (0,1):
                        dot=sum(a*b for a,b in zip(row,act[j][32*group:32*group+32]))
                        outputs[j][lane]+=dot*ws*xs[j][group]
            for j in (0,1):gold[j].extend(outputs[j])
        floats=lambda seq:struct.pack("<%df"%len(seq),*seq)
        save(f"w{k}",w);save(f"trans{k}",transposed);save(f"ws{k}",floats(scales))
        save(f"act{k}",bytes(a & 255 for v in act for a in v))
        save(f"xs{k}",floats(xs[0]+xs[1]));save(f"gold{k}",floats(gold[0]+gold[1]))
    (source/"fixture.S").write_text("\n".join(asm)+"\n")
    (fixture/"sha256.json").write_text(json.dumps(hashes,indent=2)+"\n")

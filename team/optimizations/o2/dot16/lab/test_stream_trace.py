"""Synthetic parser tests on the two real guest ELFs. Never a performance result."""
import json
from pathlib import Path
import unittest
from common import pin
from observer import counters,stock_checker,stream_trace
from stream import memory_schedule


def artificial(path,method,check):
    events=[]
    rows=[]
    for j in range(18):
        samples=[]
        for i,(pc,word) in enumerate(path):
            k=j*len(path)+i
            tick=8*k+3
            ident=f"rob={k//64%2}:{k%64} pc=0x{pc:x} word=0x{word:x}"
            value=0
            if word in check.COUNTERS:
                addr=word>>20
                value=tick if addr==0xc00 else k
                samples.append(value)
                events.extend((f"T13_COUNTER_ENQUEUE cycle={tick-1} {ident} empty=1 wait=1 block=0",
                               f"T13_CSR_SAMPLE cycle={tick} addr=0x{addr:x} data=0x{value:x} wen=0"))
            events.append(f"T13_RETIRE cycle={tick+1} slot=0 {ident} count=1 data=0x{value:x}")
        a,b,c,d=samples
        rows.append(dict(cycles=c-b,instret=d-a,overhead_cycles=0,
                         fields=[method,j,0,0,c-b,d-a,j//6,j%6,64,8,7,1024]))
    return "\n".join(events)+"\n",rows


class StreamObserver(unittest.TestCase):
    def test_addresses(self):
        check=stock_checker()
        root=Path.cwd()/"stream-03"
        d=json.loads((root/"cases.json").read_text())
        kernels=check.elf_kernels(pin(root/"guest.elf",d["elf"]))
        for name in ("flat","rvvequal"):
            method=d["cases"][name]["method"]
            path=[w for _,w in check.walk(kernels[method])]
            schedule=memory_schedule(path)
            self.assertEqual(schedule,d["meta"]["matched_memory"])
            self.assertEqual((len(schedule),sum(s[3] for s in schedule)),(30,3488))
            flipped=0
            for i in range(path.index(0xc0002873)+2,path.index(0xc00028f3)-1):
                if path[i]&127 in (7,39):
                    with self.assertRaises(ValueError):
                        memory_schedule(path[:i]+[path[i]^32]+path[i+1:])
                    flipped+=1
                if path[i]&127==19 and (path[i]>>7)&31 in (2,5,6,7,28,29):
                    with self.assertRaises(ValueError):
                        memory_schedule(path[:i]+[path[i]^(1<<20)]+path[i+1:])
            self.assertEqual(flipped,30)

    def test_markers(self):
        check=stock_checker()
        for version in ("stream-01","stream-02","stream-03"):
            root=Path.cwd()/version
            build=json.loads((root/"cases.json").read_text())
            guest=pin(root/"guest.elf",build["elf"])
            kernels=check.elf_kernels(guest)
            for name,case in build["cases"].items():
                method=case["method"]
                path=check.walk(kernels[method])
                text,rows=artificial(path,method,check)
                args=(method,name,guest,build["elf"])
                result=stream_trace(text,rows,*args)
                self.assertEqual((result["retire"],result["reads"]),(18*len(path),72))
                self.assertEqual(rows[0]["instret"],case["records"][0][5])
                if name not in ("quad","rvvflat","rvvequal"):
                    continue
                self.assertEqual(result,stream_trace(text,rows,method,name,guest.read_bytes(),build["elf"]))
                with self.assertRaises(ValueError):
                    counters(text,rows)
                with self.assertRaises(ValueError):
                    stream_trace(text,rows,method,"rvv" if name=="quad" else "flat",guest,build["elf"])
                with self.assertRaises(ValueError):
                    stream_trace(text,[dict(rows[0],cycles=1)]+rows[1:],*args)
                pc,word=path[15]
                for s in (text.replace(f"pc=0x{pc:x} ", "pc=0x0 ",1),
                          text.replace(f"word=0x{word:x} ","word=0x13 ",1),
                          text.replace("count=1 ","count=2 ",1),
                          text.replace("word=0x51400013 ","word=0x51300013 ",1),
                          text.replace("word=0x330000f ","word=0x13 ",1),
                          text.replace("wen=0","wen=1",1),text+"warning\n",text[:-1]):
                    with self.assertRaises(ValueError):
                        stream_trace(s,rows,*args)


if __name__=="__main__":
    unittest.main()

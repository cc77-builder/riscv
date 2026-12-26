"""Exercise both trace readers on historical fixtures. This is not a new CPU measurement."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import re
import sys
import zipfile
from common import digest,pin,require,save,sha
from micro import parse
from observer import CHECK_SHA,counters,micro_trace

INDEX="6150897c1b225d2b9bd6591aec442a299b8c3e63d2bda3141c3cdd23c2ce6f0f"
PREFIX="team/evidence/unified-vdot-20261017/archive/验证证据/ours/"


def run(root,dest):
    suite=root/"dot8/team/workloads/unified-vdot"
    pin(suite/"check.py",CHECK_SHA)
    sys.path.insert(0,str(suite))
    import check
    logs=root/"dot8/submission/logs"
    index=pin(logs/"index.tsv",INDEX)
    with index.open() as f:
        records={r["original_path"]:r for r in csv.DictReader(f,delimiter="\t")
                 if r["original_path"].startswith(PREFIX)}
    with zipfile.ZipFile(logs/"logs-002.zip") as z:
        def read(name,which):
            path=PREFIX+name+"/"+which+".log.gz"
            metadata=records[path]
            blob=z.read(path)
            require(metadata["archive"]=="logs-002.zip" and sha(blob)==metadata["sha256"],"Historical input")
            return gzip.decompress(blob).decode()
        data={}
        mutations=[]
        for item in json.loads((root/"micro/images.json").read_text())["images"]:
            name=item["name"]
            build=root/"micro"/name
            manifest=json.loads((build/"data/manifest.json").read_text())
            elf=build/"vdot-perf.elf"
            stdout=read(name,"stdout")
            mixed=read(name,"stderr")
            # Only test code isolates the stream in this older, mixed log.
            # A new observed build emits T13 alone. Its whole stderr is checked.
            t13="".join(s for s in mixed.splitlines(keepends=True) if s.startswith("T13_"))
            uart=parse(check,manifest,stdout)
            trace=micro_trace(check,manifest,elf,uart,t13)
            def selected(line):
                return not line.startswith("T13_RETIRE") or int(re.search(r"word=0x([0-9a-f]+)",line)[1],16) in check.COUNTERS
            app="".join(s for s in t13.splitlines(keepends=True) if selected(s))
            wanted=[dict(overhead_cycles=0,cycles=x["cycles"],instret=x["instructions"]) for x in uart]
            result=counters(app,wanted)
            if name=="performance-d0-s00":
                def reject(label,fn):
                    try:
                        fn()
                    except ValueError:
                        mutations.append(label)
                    else:
                        raise ValueError("Corrupt evidence accepted "+label)
                reject("mixed",lambda:micro_trace(check,manifest,elf,uart,mixed))
                reject("truncated",lambda:counters(app[:-1],wanted))
                reject("missing",lambda:counters(app.split("\n",1)[1],wanted))
                reject("unexpected",lambda:counters(app+"T13_UNKNOWN\n",wanted))
                reject("write",lambda:counters(app.replace("wen=0","wen=1",1),wanted))
                reject("delta",lambda:counters(app,[dict(wanted[0],cycles=1)]+wanted[1:]))
                reject("ROB",lambda:counters(re.sub(r"rob=\d+:\s*\d+","rob=0:99999",app,count=1),wanted))
                reject("PC",lambda:micro_trace(check,manifest,elf,uart,
                       re.sub(r"(T13_RETIRE [^\n]+ pc=0x)[\da-f]+",r"\g<1>dead",t13,count=1)))
            data[name]=dict(elf=digest(elf),trace_counts=trace["counts"],counter_only=result,
                            historical_text=sha(mixed.encode()),isolated_t13=sha(t13.encode()))
            del mixed,t13,trace,app
    count=sum(d["counter_only"]["windows"] for d in data.values())
    require(len(data)==16 and count==215 and len(mutations)==8,"Incomplete fixture test")
    require(not dest.exists(),"No overwrite")
    save(dest,dict(status="T13_FIXTURES_CHECKED",scope="historical October observer tests only",
                   archive_index=INDEX,prefix=PREFIX,tester=digest(Path(__file__)),
                   reader=digest(Path(__file__).with_name("observer.py")),check=CHECK_SHA,
                   windows=count,mutations=mutations,logs=data))
    print("T13_FIXTURES_CHECKED",len(data),count,len(mutations))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    run(Path.cwd(),p.parse_args().out)

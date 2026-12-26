"""Isolate repeated output loads with real, area-charged, non-inverting cells."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import re
from check_exu import require

NAME="BUF_X4"
FANOUT=8


def spec(lib):
    # Caller pins the Nangate45 file by SHA256 before this lookup.
    cell=Path(lib).read_text().split("  cell ("+NAME+") {",1)[1].split("\n  }",1)[0]
    a,z=cell.split("pin (A) {",1)[1].split("pin (Z) {")
    require(re.search(r"direction\s*:\s*input\s*;",a) and re.search(r"direction\s*:\s*output\s*;",z)
            and re.search(r'function\s*:\s*"A"\s*;',z),"Not a non-inverting buffer")
    def number(text,name):
        return float(re.search(r"\b"+name+r"\s*:\s*([.0-9]+);",text)[1])
    return dict(cell=NAME,area=number(cell,"area"),input_ff=number(a,"capacitance"),
                max_ff=number(z,"max_capacitance"),group=FANOUT)


def insert(m):
    locations=defaultdict(list)
    for label,p in m["ports"].items():
        if p["direction"]=="output":
            for i,b in enumerate(p["bits"]):
                if isinstance(b,int):
                    locations[b].append((label,i))
    nets=set(locations)
    for c in m["cells"].values():
        for bits in c["connections"].values():
            nets.update(x for x in bits if isinstance(x,int))
    for p in m["ports"].values():
        nets.update(p["bits"])
    next_id=max(b for b in nets if isinstance(b,int))+1
    result=dict(m,cells=dict(m["cells"]),ports=deepcopy(m["ports"]))
    index={}
    for b,aliases in sorted(locations.items()):
        if len(aliases)<=FANOUT:
            continue
        for start in range(0,len(aliases),FANOUT):
            group=aliases[start:start+FANOUT]
            name=f"output_drive_{b}_{start}"
            require(name not in result["cells"],"Cell name collision")
            result["cells"][name]=dict(type=NAME,parameters={},attributes={},port_directions={"A":"input","Z":"output"},
                                       connections={"A":[b],"Z":[next_id]})
            index[name]=dict(driver=b,fanout=len(group),net=next_id,pins=group)
            for label,i in group:
                result["ports"][label]["bits"][i]=next_id
            next_id+=1
    require(index,"No repeated port loads")
    return result,index


def contract(m,buffered,index):
    """Removing ONLY the new buffer cells must recover the exact pre-buffer graph."""
    require(set(buffered["cells"])==set(m["cells"])|set(index) and not set(m["cells"])&set(index),
            "Cell set changed")
    ports=deepcopy(buffered["ports"])
    replaced=set()
    for label,tag in index.items():
        c=buffered["cells"][label]
        source,=c["connections"]["A"]
        target,=c["connections"]["Z"]
        require(c["type"]==NAME and c["parameters"]=={} and
                c["port_directions"]=={"A":"input","Z":"output"} and
                source==tag["driver"] and target==tag["net"] and
                len(tag["pins"])==tag["fanout"] and 0<tag["fanout"]<=FANOUT,"Unexpected buffer")
        for name,i in tag["pins"]:
            require((name,i) not in replaced and ports[name]["direction"]=="output" and
                    ports[name]["bits"][i]==target,"Wrong endpoint")
            ports[name]["bits"][i]=source
            replaced.add((name,i))
    require(ports==m["ports"] and all(buffered["cells"][k]==v for k,v in m["cells"].items()),
            "Functional netlist changed")

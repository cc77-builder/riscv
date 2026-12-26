"""Fail closed on missing setup reports, except proven empty combinational path groups."""
import re
from common import require
from hardware_cost import worst_setup_path

GROUPS=("global","r2r","i2r","r2o","i2o","ready")
# Check the actual mapped functional NAND, NOR, AOI, etc. Clock gates
# and latches are deliberately unsupported as combinational data drivers.
LOGIC=re.compile(r"(?:N?AND[234]|N?OR[234]|X(?:N)?OR2|(?:AOI|OAI)[2-9][1-9]{1,2}|MUX2|INV|(?:CLK)?BUF)_X[0-9]+")
FF=re.compile(r"DFF_X[0-9]+")


def absent(module,name):
    require(name in ("i2o","ready"),"Unexpected empty path group")
    ports=module["ports"]
    inputs={b for p in ports.values() if p["direction"]=="input" for b in p["bits"]}
    require(all(type(b) is int for b in inputs),"Invalid mapped input")
    if name=="ready":
        src,sink="io_out_ready","io_in_ready"
        for label,side in ((src,"input"),(sink,"output")):
            require(ports[label]["direction"]==side and len(ports[label]["bits"])==1,"Ready pin")
        selected=set(ports[src]["bits"])
        targets=set(ports[sink]["bits"])
    else:
        selected=inputs-set(ports["clock"]["bits"])
        targets={b for p in ports.values() if p["direction"]=="output" for b in p["bits"]}
    require(selected and targets,"No data ports")
    drivers={}
    for ident,c in module["cells"].items():
        direct=c["port_directions"]
        require(set(direct)==set(c["connections"]) and set(direct.values())=={"input","output"},
                "Incomplete mapped directions")
        for port,way in direct.items():
            if way=="output":
                for bit in c["connections"][port]:
                    require(type(bit) is int and bit not in inputs and bit not in drivers,"Multiple drivers")
                    drivers[bit]=ident
    visiting=set()
    seen=set()
    registers=set()
    reached=set()
    def walk(bit):
        if bit in ("0","1"):
            return
        require(type(bit) is int and bit not in visiting,"Unknown bit or combinational cycle")
        if bit in seen:
            return
        if bit in inputs:
            require(bit not in selected,"Physical path exists for "+name)
            reached.add(bit)
            return
        visiting.add(bit)
        c=module["cells"][drivers[bit]]
        typ=c["type"]
        if FF.fullmatch(typ):
            registers.add(drivers[bit])
        else:
            require(LOGIC.fullmatch(typ),"Unexpected combinational data cell "+typ)
            for pin,way in c["port_directions"].items():
                if way=="input":
                    for b in c["connections"][pin]:
                        walk(b)
        visiting.remove(bit)
        seen.add(bit)
    for bit in targets:
        walk(bit)
    return dict(group=name,source_bits=len(selected),target_nets=len(targets),visited=len(seen),
                register_boundaries=len(registers),other_input_bits=len(reached),reachable_source_bits=0)


def check(folder,module):
    slack={}
    empty={}
    for name in GROUPS:
        report=(folder/(name+".rpt")).read_text()
        if report.strip()=="No paths found.":
            empty[name]=absent(module,name)
            slack[name]=None
        else:
            slack[name]=worst_setup_path(report)[0]
    return slack,empty

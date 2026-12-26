"""Verify each complete EXU in the integrated candidate against the tested prototypes."""
import argparse
import json
import re
from pathlib import Path
import zipfile
from check_exu import verify
from common import digest,pin,require,save
from rtl.overlay import RELEASE,git


def log_events(path):
    # Only this simulation logger has per-JVM strings. Match complete print
    # statements, retaining every condition, argument and message. Preserve
    # the header, synthesis guards, port order, clock edge and footer verbatim.
    source=path.read_text()
    start="  `ifndef SYNTHESIS\n    always @(posedge clock) begin\n"
    end="    end // always @(posedge)\n  `endif // not def SYNTHESIS\n"
    prefix,body=source.split(start)
    events,suffix=body.split(end)
    pattern=(r"      if \(\(`PRINTF_COND_\) & x1_bore(?:_\d+)? & ~reset\)\n"
             r"        \$fwrite\(32'h80000002,\n"
             r'                "\[ERROR\]\[time=%d\] xiangshan\.[\w.]+@[0-9a-f]+: [^"\n]*",\n'
             r"                64'h0(?:, x2_bore(?:_\d+)?)?\);\n")
    parts=re.findall(pattern,events)
    require(parts and events=="".join(parts),"Unrecognized simulation code")
    return prefix,sorted(re.sub(r"@[0-9a-f]+: ","@: ",s,count=1) for s in parts),suffix


def compare(root,dest):
    src=root/"carrytree"
    stamped=root/"carry-src/source.json"
    receipt=json.loads(stamped.read_text())
    patch=pin(stamped.with_name("shared.patch"),receipt["diff"])
    require(git(src,"rev-parse","HEAD^")==receipt["release"]==RELEASE and
            git(src,"rev-parse","HEAD^{tree}")==receipt["source_tree"] and
            not git(src,"status","--porcelain"),"Source identity")
    for name,h in receipt["files"].items():
        pin(src/name,h)
    results=[]
    members={stamped,patch}
    for suffix in ("8",""):
        folder=root/("installed"+suffix)
        proto=root/("unitcarry"+suffix)
        source=json.loads((folder/"source.json").read_text())
        require(source["tree"]==receipt["source_tree"] and source["commit"]==git(src,"rev-parse","HEAD"),
                "Installed tree changed")
        for unit,base,oldname in (("VFEX0",proto,"carry"+suffix),("VFEX4",root/"unit16","shared")):
            a=verify(base,unit)
            b=verify(folder,unit)
            require(a["profile"]==oldname and b["profile"]=="installed"+suffix and
                    b["flags"]["VDOT_DOT16"]==str(int(not suffix)) and not b.get("extra"),
                    "Unexpected profile or class overlay")
            require(a["generator"]==b["generator"],"Different harness")
            def hardware(d):
                return {p.name:digest(p) for p in (d/unit).iterdir()
                        if p.is_file() and p.suffix in (".v",".sv",".svh",".vh")}
            x,y=hardware(base),hardware(folder)
            require(x and set(x)==set(y),"Different module list")
            diff=[k for k in sorted(x) if x[k]!=y[k]]
            require(not diff or diff==["LogPerfEndpoint.sv"],("RTL differs",diff))
            log="LogPerfEndpoint.sv"
            old,new=base/unit/log,folder/unit/log
            before,after=log_events(old),log_events(new)
            require(before==after,"Different diagnostic predicates, signals or messages")
            members.update([old,new])
            results.append(dict(unit=unit,mode=b["profile"],rtl=y,byte_differences=diff,
                                print_events=len(before[1]),logger_before=x[log],
                                baseline=digest(base/"result.json"),installed=digest(folder/"result.json")))
            members.update(folder/n for n in ("result.json","plan.json",unit+".log","scalac.log"))
    zip_path=dest.with_suffix(".zip")
    with zipfile.ZipFile(zip_path,"x",zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(members):
            z.write(p,p.relative_to(root))
    save(dest.with_suffix(".json"),dict(status="INSTALLED_DESIGN_IDENTICAL",receipt=digest(stamped),
         patch=digest(patch),source=receipt["source_tree"],commit=git(src,"rev-parse","HEAD"),
         units=results,archive=digest(zip_path)))
    print("INSTALLED_DESIGN_IDENTICAL",[(x["unit"],len(x["rtl"]),x["byte_differences"]) for x in results])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    compare(Path.cwd(),p.parse_args().out)

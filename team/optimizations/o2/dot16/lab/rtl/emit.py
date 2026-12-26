"""Emit real VFEX0 and VFEX4 instances before the more expensive full-core build."""
import argparse
import json
from pathlib import Path
import os
import sys
import subprocess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common import HERE,digest,require,save
from core import capture
from rtl.overlay import ADDER,RELEASE,TAP,W,tap_source


def emit(root,src,out,profile,units):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive build")
    out.mkdir()
    classes=out/"classes"
    classes.mkdir()
    index=src/"out/xiangshan/test/runClasspath.json"
    identity=capture(src,index)
    kit=profile in ("kit","kit8")
    byte_adder=profile in ("paired","paired8","look","look8","wide","wide8") or kit
    installed=profile in ("installed","installed8") or byte_adder
    if profile=="release":
        require(identity["commit"]==RELEASE,"Wrong base")
    elif kit:
        from production import check_tree
        check_tree(root,src,identity)
    else:
        kind="carry-src" if installed else "shared-src"
        receipt=json.loads((root/kind/"source.json").read_text())
        require(receipt["source_tree"]==identity["tree"] and receipt["release"]==RELEASE,"Wrong overlay")
        if installed:
            require((src/W/TAP.name).read_text()==tap_source(True) and
                    digest(src/W/ADDER.name)==digest(ADDER),"Carry implementation")
    save(out/"source.json",identity)
    source=HERE/"rtl/LabUnit.scala"
    def paths(name):
        return [s.split(":",3)[3] for s in json.loads((src/("out/xiangshan/"+name+".json")).read_text())["value"]]
    compiler=paths("scalaCompilerClasspath")
    plugin,=[p for p in paths("scalacPluginClasspath") if "chisel-plugin_" in p]
    cp=":".join(identity["classpath"])
    env=dict(os.environ,VDOT_O2_ELASTIC="1",VDOT_T14_FUSED_INPUT="1",VDOT_O1_HANDOFF="0",
             VDOT_O1_TRACE="0",VDOT_O2_TRACE="0",VDOT_T12_TRACE="0",VDOT_T13_TRACE="0",
             VDOT_DOT16=str(int(profile in ("shared","carry","installed","paired","look","wide","kit"))),
             NOOP_HOME=str(src),OMP_NUM_THREADS="1")
    extra=[]
    if profile.startswith("wide"):
        from wide_overlay import generate
        extra=generate(src,out)
    elif byte_adder and not kit:
        from byte_overlay import generate
        extra=generate(src,out,profile.startswith("look"))
    # Evaluate the replacement carry network without changing the base
    # checkout. Include the two new Scala inputs in the elaboration receipt.
    if profile in ("carry","carry8"):
        require((src/W/TAP.name).read_text()==tap_source(),"Recheck original shared slice")
        extra=[out/TAP.name,out/ADDER.name]
        extra[0].write_text(tap_source(True))
        extra[1].write_bytes(ADDER.read_bytes())
    java=[str(Path(env["JAVA_HOME"])/"bin/java"),"-Xmx1408m","-Xss8m","-XX:ActiveProcessorCount=2",
          "-XX:+UseSerialGC","-XX:+ExitOnOutOfMemoryError"]
    steps=[("scalac",java+["-cp",":".join(compiler),"scala.tools.nsc.Main","-classpath",cp,
            "-Xplugin:"+plugin,"-d",str(classes),str(source),*map(str,extra)])]
    for unit in units:
        (out/unit).mkdir()
        steps.append((unit,java+["-cp",str(classes)+":"+cp,"team.lab.Emit",str(out/unit),unit]))
    plan=dict(profile=profile,source=digest(out/"source.json"),generator=digest(source),steps=steps,
              compiler={p:digest(Path(p)) for p in compiler+[plugin]},extra={p.name:digest(p) for p in extra},
              flags={k:v for k,v in env.items() if k.startswith("VDOT_")})
    save(out/"plan.json",plan)
    rtl={}
    for name,cmd in steps:
        with (out/(name+".log")).open("xb") as log:
            subprocess.run(cmd,cwd=out,env=env,check=True,stdout=log,stderr=subprocess.STDOUT)
        if name!="scalac":
            require((out/name/"ExeUnit.sv").is_file(),"Missing real EXU")
            if name=="VFEX0":
                require((out/name/"VDotSegmentAdder.sv").exists()==bool(extra or installed),"Adder identity")
                require((out/name/"VDotByteAdder.sv").exists()==byte_adder,"Byte carry network not selected")
                require((out/name/"VDotWideSum.sv").exists()==(kit or profile.startswith("wide")),"FMA identity")
            rtl[name]={p.name:digest(p) for p in sorted((out/name).iterdir()) if p.is_file()}
            print(name,len(rtl[name]),flush=True)
    require(capture(src,index)==identity,"Different source after elaboration")
    save(out/"result.json",dict(status="LAB_EXU_READY",plan=digest(out/"plan.json"),rtl=rtl))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("src",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("profile",choices=["release","shared8","shared","carry","carry8","installed","installed8",
                                      "paired","paired8","look","look8","wide","wide8","kit","kit8"])
    ap.add_argument("units",nargs="+",choices=["VFEX0","VFEX4"])
    a=ap.parse_args()
    emit(Path.cwd(),a.src.resolve(),a.out.resolve(),a.profile,a.units)

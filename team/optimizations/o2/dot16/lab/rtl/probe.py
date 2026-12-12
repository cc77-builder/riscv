"""Check the two-stage generator on a small real EXU before attempting SimTop."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from check_exu import verify
from common import digest, pin, require, save
from core import capture, lower


def probe(root,src,base,out):
    require((root/"exclusive").is_file() and 1 <= len(os.sched_getaffinity(0)) <= 4,"Exclusive build")
    plan=verify(base,"VFEX0")
    require(plan["profile"] in ("shared","release") and not plan.get("extra"), "Expected a compiled tree")
    index=src/"out/xiangshan/test/runClasspath.json"
    identity=capture(src,index)
    require(json.loads((base/"source.json").read_text())==identity,"Source changed")
    out.mkdir()
    for part in ("classes","VFEX0","lowered"):
        (out/part).mkdir()
    source=pin(Path(__file__).with_name("LabUnit.scala"),plan["generator"])
    wrapper=out/source.name
    first=source.read_text().split("    ChiselStage.emitSystemVerilogFile(")
    require(len(first)==2,"Unexpected wrapper")
    wrapper.write_text(first[0]+'''    top.Generator.execute(Array("--target-dir",args(0),"--target","chirrtl",
      "--dump-fir","--full-stacktrace"),new LabUnit(args(1)),Array.empty[String])
  }
}
''')
    cp=":".join(identity["classpath"])
    compiler,plugin=([item.split(":",3)[3] for item in
                      json.loads((src/("out/xiangshan/"+key+".json")).read_text())["value"]]
                     for key in ("scalaCompilerClasspath","scalacPluginClasspath"))
    chisel,=[p for p in plugin if "chisel-plugin_" in p]
    for p in compiler+[chisel]:
        pin(Path(p),plan["compiler"][p])
    java=[str(Path(os.environ["JAVA_HOME"])/"bin/java"),"-Xmx1216m","-Xss8m","-XX:ActiveProcessorCount=2",
          "-XX:+UseSerialGC","-XX:+ExitOnOutOfMemoryError"]
    stages=[
        ("compile",java+["-cp",":".join(compiler),"scala.tools.nsc.Main","-classpath",cp,
                         "-Xplugin:"+chisel,"-d",str(out/"classes"),str(wrapper)]),
        ("generate",java+["-cp",str(out/"classes")+":"+cp,"team.lab.Emit",str(out/"VFEX0"),"VFEX0"])]
    env=dict(os.environ,**plan["flags"])
    env["NOOP_HOME"]=str(out)
    def step(name,cmd):
        with (out/(name+".log")).open("xb") as fp:
            subprocess.run(cmd,cwd=out,env=env,stdout=fp,stderr=subprocess.STDOUT,check=True)
    for name,cmd in stages:
        step(name,cmd)
    fir,=(out/"VFEX0").glob("*.fir")
    rtldir=out/"lowered"
    cmd=lower(root,fir,rtldir)
    step("lower",cmd)
    require(all((rtldir/name).is_file() for name in ("LabUnit.sv","ExeUnit.sv","VIMacU.sv","filelist.f")),
            "Missing EXU in split elaboration")
    def modules(path):
        return sorted({p.name for p in path.glob("*.sv")})
    require(modules(rtldir)==modules(base/"VFEX0"),"Split module set")
    save(out/"result.json",dict(status="LAB_SPLIT_VERIFIED",plan=digest(base/"plan.json"),
         wrapper=digest(wrapper),commands=stages+[("lower",cmd)],fir=digest(fir),
         sv={p.name:digest(p) for p in rtldir.glob("*.sv")}))
    print("LAB_SPLIT_VERIFIED",fir.name,fir.stat().st_size,len(modules(rtldir)))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("src","base","out"):
        ap.add_argument(key,type=Path)
    args=ap.parse_args()
    probe(Path.cwd(),args.src.resolve(),args.base.resolve(),args.out.resolve())

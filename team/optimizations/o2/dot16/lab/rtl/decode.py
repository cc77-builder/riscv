"""Build, drive and archive the actual decoder, uop split and vector exception generator."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import zipfile
from check_exu import verify
from common import HERE,digest,pin,require,save
from core import capture
from production import check_tree

SCALA=HERE/"rtl/LabDecode.scala"
TB=HERE/"rtl/DecodeCheck.cpp"


def execute(out,phase,cmd,env=None):
    with (out/(phase+".log")).open("xb") as f:
        subprocess.run(cmd,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True,env=env,timeout=720)


def emit(root,src,out):
    index=src/"out/xiangshan/test/runClasspath.json"
    identity=capture(src,index)
    check_tree(root,src,identity,True)
    out.mkdir()
    classes=out/"classes"
    classes.mkdir()
    save(out/"source.json",identity)
    def paths(name):
        return [s.split(":",3)[3] for s in json.loads((src/("out/xiangshan/"+name+".json")).read_text())["value"]]
    compiler=paths("scalaCompilerClasspath")
    plugin,=[p for p in paths("scalacPluginClasspath") if "chisel-plugin_" in p]
    cp=":".join(identity["classpath"])
    java=[str(Path(os.environ["JAVA_HOME"])/"bin/java"),"-Xmx1440m","-Xss8m","-XX:ActiveProcessorCount=2",
          "-XX:+UseSerialGC","-XX:+ExitOnOutOfMemoryError"]
    cmd=java+["-cp",":".join(compiler),"scala.tools.nsc.Main","-classpath",cp,
              "-Xplugin:"+plugin,"-d",str(classes),str(SCALA)]
    execute(out,"compile",cmd)
    proof=dict(kit=digest(HERE/"evidence/kit-check.json"),generator=digest(SCALA),source=digest(out/"source.json"),
               scala=cmd,compiler={p:digest(Path(p)) for p in compiler+[plugin]},results={})
    for width in ("8","16"):
        ref=root/("unitkit8" if width=="8" else "unitkit")
        dec=verify(ref,"VFEX0")
        require(dec["source"]==proof["source"] and proof["compiler"]==dec["compiler"] and
                dec["flags"]["VDOT_DOT16"]==str(int(width=="16")),"Wrong source or compiler")
        flags=dict(dec["flags"],VDOT_O2_ELASTIC="0")
        output=out/width
        output.mkdir()
        generate=java+["-cp",str(classes)+":"+cp,"team.lab.EmitDecode",str(output)]
        execute(out,"generate"+width,generate,dict(os.environ,NOOP_HOME=str(src),**flags))
        files={p.name:digest(p) for p in output.iterdir() if p.is_file()}
        require({"LabDecode.sv","DecodeUnit.sv","DecodeUnitComp.sv","VecExceptionGen.sv","filelist.f"}<=set(files),
                "Decode modules missing")
        proof["results"][width]=dict(files=files,cmd=generate,flags=flags,exu=digest(ref/"result.json"))
        print("DECODE_READY",width,len(files),flush=True)
    require(capture(src,index)==identity and digest(SCALA)==proof["generator"],"Changed inputs")
    save(out/"emitted.json",proof)


def verified(folder):
    info=json.loads((folder/"emitted.json").read_text())
    pin(HERE/"evidence/kit-check.json",info["kit"])
    pin(SCALA,info["generator"])
    pin(folder/"source.json",info["source"])
    for w,v in info["results"].items():
        for k,h in v["files"].items():
            pin(folder/w/k,h)
    return info


def simulate(folder,out):
    info=verified(folder)
    out.mkdir()
    exe=Path(shutil.which("verilator")).resolve()
    for w,v in info["results"].items():
        d=out/w
        d.mkdir()
        for k in v["files"]:
            shutil.copyfile(folder/w/k,d/k)
        cmd=[str(exe),"--cc","--exe","--build","-j","2","--assert","--threads","1","-Wno-fatal",
             "--top-module","LabDecode","--Mdir",str(d/"obj"),"-f","filelist.f",str(TB)]
        run=[str(d/"obj/VLabDecode"),w]
        save(d/"plan.json",dict(cmd=cmd,run=run,harness=digest(TB),generated=digest(folder/"emitted.json"),
             verilator=digest(exe),bin=digest(exe.with_name("verilator_bin")),
             version=subprocess.check_output([exe,"--version"],text=True).strip()))
        execute(d,"build",cmd)
        execute(d,"check",run)
        line=(d/"check.log").read_text().strip()
        require(line.startswith("PASS width="+w+" ") and "\n" not in line,line)
        print(line,flush=True)
        save(d/"result.json",dict(binary=digest(Path(run[0])),plan=digest(d/"plan.json"),
                                  build=digest(d/"build.log"),log=digest(d/"check.log"),
                                  coverage=dict(x.split("=") for x in line.split()[1:])))
    require(info==verified(folder),"Changed RTL")


def archive(folder,out,stem):
    info=verified(folder)
    files={p.name:p for p in (folder/"emitted.json",folder/"compile.log",SCALA,TB)}
    tests={}
    for w,v in info["results"].items():
        d=out/w
        trial=json.loads((d/"result.json").read_text())
        record=json.loads(pin(d/"plan.json",trial["plan"]).read_text())
        pin(TB,record["harness"])
        pin(folder/"emitted.json",record["generated"])
        pin(d/"obj/VLabDecode",trial["binary"])
        pin(d/"check.log",trial["log"])
        pin(d/"build.log",trial["build"])
        files["generate"+w+".log"]=folder/("generate"+w+".log")
        for k,h in v["files"].items():
            files[w+"/"+k]=pin(d/k,h)
        for key in ("build.log","check.log","plan.json","result.json"):
            files[w+"/"+key]=d/key
        tests[w]=trial["coverage"]
    with zipfile.ZipFile(stem.with_suffix(".zip"),"x") as z:
        for k,p in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(k),p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    save(stem.with_suffix(".json"),dict(status="DECODE_SPLIT_PASS",kit=info["kit"],tests=tests,
         files={k:digest(p) for k,p in files.items()},checker=digest(Path(__file__)),
         sha256=digest(stem.with_suffix(".zip"))))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("emit","test"))
    ap.add_argument("source",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("stem",type=Path,nargs="?")
    args=ap.parse_args()
    require(Path("exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    if args.mode=="emit":
        emit(Path.cwd(),args.source.resolve(),args.out.resolve())
    else:
        simulate(args.source.resolve(),args.out.resolve())
        archive(args.source.resolve(),args.out.resolve(),args.stem.resolve())

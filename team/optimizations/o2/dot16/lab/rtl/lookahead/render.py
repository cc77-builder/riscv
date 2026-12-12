"""Emit standalone alternatives to the same byte-adder interface."""
from pathlib import Path
import json
import os
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from check_exu import verify
from common import digest,require,save
from core import capture

# At one-bit spacing the three sum reconstructions are identical.
MODES=list(range(18))+[18,21]


def render(root,out):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    src=root/"carrytree"
    plan=verify(root/"unitpaired","VFEX0")
    identity=capture(src,src/"out/xiangshan/test/runClasspath.json")
    require(json.loads((root/"unitpaired/source.json").read_text())==identity,"EXU identity")
    home=Path(__file__).resolve().parent
    out.mkdir()
    classes=out/"classes"
    classes.mkdir()
    files=[home/"VDotByteAdder.scala",home/"EmitBytes.scala"]
    def paths(name):
        return [s.split(":",3)[3] for s in json.loads((src/("out/xiangshan/"+name+".json")).read_text())["value"]]
    compiler=paths("scalaCompilerClasspath")
    plugin,=[p for p in paths("scalacPluginClasspath") if "chisel-plugin_" in p]
    cp=":".join(identity["classpath"])
    require(plan["compiler"]=={p:digest(Path(p)) for p in compiler+[plugin]},"Compiler changed")
    java=[str(Path(os.environ["JAVA_HOME"])/"bin/java"),"-Xmx768m","-Xss8m","-XX:ActiveProcessorCount=2",
          "-XX:+UseSerialGC","-XX:+ExitOnOutOfMemoryError"]
    commands={"scalac":java+["-cp",":".join(compiler),"scala.tools.nsc.Main","-classpath",cp,
           "-Xplugin:"+plugin,"-d",str(classes),*map(str,files)],
           "emit":java+["-cp",str(classes)+":"+cp,"team.lab.EmitBytes",str(out),*map(str,MODES)]}
    hashes={p.name:digest(p) for p in files}
    for label,cmd in commands.items():
        with (out/(label+".log")).open("xb") as log:
            subprocess.run(cmd,cwd=out,check=True,stdout=log,stderr=subprocess.STDOUT,timeout=180)
    outputs={str(i):digest(out/("m"+str(i))/"VDotByteAdder.sv") for i in MODES}
    require(hashes=={p.name:digest(p) for p in files},"Changed source")
    save(out/"inputs.json",dict(compiler=plan["compiler"],commands=commands,inputs=hashes,rtl=outputs,
                                source=plan["source"],script=digest(Path(__file__))))
    print("EMITTED",len(outputs),len(set(outputs.values())),flush=True)


if __name__=="__main__":
    render(Path.cwd(),Path(sys.argv[1]).resolve())

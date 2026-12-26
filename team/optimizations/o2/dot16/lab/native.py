"""Build an EMU from a completed, hashed SV directory. Keep staged RTL read-only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from common import digest,pin,require,save
from core import capture


def inputs(root,base):
    require((root/"exclusive").exists() and 1<=len(os.sched_getaffinity(0))<=4,"Exclusive build required")
    state=json.loads((base/"build-state.json").read_text())
    for name,key in (("source","source"),("plan","plan"),("rtl-index","rtl_index")):
        pin(base/(name+".json"),state[key])
    src=Path(state["source_root"])
    if state["profile"]=="kitT":
        from production import check_tree
        check_tree(root,src,json.loads((base/"source.json").read_text()),True)
    else:
        require(src.parent==root and not src.is_symlink(),"Wrong source root")
    require(capture(src,src/"out/xiangshan/test/runClasspath.json")==
            json.loads((base/"source.json").read_text()),"Source checkout changed")
    if state["profile"] in ("pairedT","lookT","wideT"):
        from rtl.byte_overlay import classpath
        require(state["bytecode"]==classpath(root,base/"source.json",state["profile"]),"Changed ALU overlay")
    files=json.loads((base/"rtl-index.json").read_text())
    for rel,h in files.items():
        pin(base/"cwd/build"/rel,h)
    return state


def translate(root,base,out,optimization,jobs):
    state=inputs(root,base)
    require(state["status"]=="LAB_RTL_READY","Incomplete RTL")
    require(1<=jobs<=len(os.sched_getaffinity(0)),"Job count")
    out.mkdir()
    work=out/"cwd/build"
    work.mkdir(parents=True)
    (out/"cwd/tmp").mkdir()
    for rel in ("source.json","rtl-index.json"):
        shutil.copyfile(base/rel,out/rel)
    files=json.loads((base/"rtl-index.json").read_text())
    for rel,h in files.items():
        target=work/rel
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(base/"cwd/build"/rel,target)
        pin(target,h)
    plan=json.loads((base/"plan.json").read_text())
    name,args,env=plan["commands"][-1]
    require(name=="native" and args[3]=="emu" and args[-1].startswith("-j") and
            "OPT_FAST=-O3" in args and "NO_DIFF=0" in args and "EMU_THREADS=1" in args,"Plan")
    def relocate(s):
        return s.replace(str(base/"cwd"),str(out/"cwd"))
    cmd=[relocate(v) for v in args[:-1]]+["-j"+str(jobs)]
    env={k:relocate(v) for k,v in env.items()}
    cmd.append("EMU_OPTIMIZE="+optimization)
    mk=work/"emu-compile/VSimTop.mk"
    vcmd=cmd.copy()
    vcmd[3]=str(mk)
    # Limit allocator fragmentation in the single Verilator process. Keep the
    # compiled simulator and the C++ compiler on their default allocator.
    lib=Path("/usr/lib/x86_64-linux-gnu/libjemalloc.so.2")
    gen=dict(env,LD_PRELOAD=str(lib),
             MALLOC_CONF="narenas:1,dirty_decay_ms:100,muzzy_decay_ms:100,background_thread:false")
    save(out/"plan.json",dict(parent=str(base),previous=state["plan"],allocator=digest(lib),
                             commands=[("translate",vcmd,gen),("native",cmd,env)]))
    state.update(status="TRANSLATING",plan=digest(out/"plan.json"),rtl_receipt=digest(base/"build-state.json"))
    save(out/"build-state.json",state)
    stage(out,state,"translate",vcmd,gen)
    require(mk.is_file() and (mk.parent/"VSimTop.cpp").is_file(),"Missing C++ output")
    require(all(p.is_file() and not p.is_symlink() for p in mk.parent.iterdir()),
            "Inspect unexpected translation output")
    generated={str(p.relative_to(work)):digest(p) for p in sorted(mk.parent.iterdir()) if p.is_file()}
    require(not any(p.endswith((".o",".a",".gch",".pch")) for p in generated),"Unexpected object at translation")
    save(out/"cpp-index.json",generated)
    state.update(status="LAB_CPP_READY",cpp_index=digest(out/"cpp-index.json"),finished=time.time())
    save(out/"build-state.json",state)
    print(state["status"],len(generated),flush=True)


def stage(out,state,name,cmd,env):
    log=out/(name+".log")
    print(time.ctime(),name,flush=True)
    with log.open("xb") as f:
        started=time.time()
        p=subprocess.run(["/usr/bin/time","-v","-o",str(out/(name+".time")),*cmd],cwd=out/"cwd",
                         env=env,stdout=f,stderr=subprocess.STDOUT)
    state["stages"][name]=dict(started=started,finished=time.time(),exit=p.returncode,log=digest(log))
    if p.returncode:
        state.update(status="FAILED",error=name)
    save(out/"build-state.json",state)
    require(p.returncode==0,f"{name} failed")


def compile_cpp(root,out):
    state=inputs(root,out)
    require(state["status"]=="LAB_CPP_READY","Missing complete translation")
    work=out/"cwd/build"
    cindex=json.loads(pin(out/"cpp-index.json",state["cpp_index"]).read_text())
    require(not (work/"emu").exists() and not (out/"native.log").exists() and
            {str(p.relative_to(work)) for p in (work/"emu-compile").iterdir()}==set(cindex),
            "Unexpected build products, use a fresh translation")
    for rel,h in cindex.items():
        require(Path(rel).parent==Path("emu-compile") and not (work/rel).is_symlink(),"Translation path")
        pin(work/rel,h)
    name,cmd,env=json.loads((out/"plan.json").read_text())["commands"][-1]
    require(name=="native" and f"BUILD_DIR={work}" in cmd and cmd[3]=="emu","Other workspace")
    state.update(status="COMPILING")
    # SIGTERM from the memory watchdog may stop the whole cgroup before we
    # can run any cleanup. Never treat partial objects as reusable C++ input.
    save(out/"build-state.json",state)
    stage(out,state,"native",cmd,env)
    inputs(root,out)
    for rel,h in cindex.items():
        pin(work/rel,h)
    emu=work/"emu"
    require(emu.is_file() and os.access(emu,os.X_OK),"Missing executable")
    state.update(status="LAB_FULLCORE_PASS",emu_sha256=digest(emu),finished=time.time())
    save(out/"build-state.json",state)
    print(state["status"],state["emu_sha256"],flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base",type=Path)
    ap.add_argument("--translate",type=Path,help="Output path for a separate translation stage")
    ap.add_argument("--optimization",choices=["-O3","-O2","-O1"],default="-O3")
    ap.add_argument("--jobs",type=int,default=3)
    a=ap.parse_args()
    if a.translate:
        translate(Path.cwd(),a.base.resolve(),a.translate.resolve(),a.optimization,a.jobs)
    else:
        compile_cpp(Path.cwd(),a.base.resolve())

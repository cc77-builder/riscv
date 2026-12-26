"""Reproduce the archived MinimalConfig TRACE0 build in separate, memory-limited phases."""
import argparse
from pathlib import Path
import os
import subprocess
import sys
import time
import json
import zipfile
import shutil

from common import digest, require, save, pin
from rtl.overlay import git, RELEASE

PLAN="2349b27a4f5ef7ad8cba3dd451e6fb49adcb7c1a5733b43f7b1810a9043829f8"
PLAN_FILE="core-build-02/plan.json"


def java_heap(mebibytes):
    """Keep the JVM inside the same exclusive service as the other stages.
    Use a smaller young generation when host RAM limits the available heap.
    Only anonymous JVM memory is allowed. Keep native/code space outside Xmx.
    """
    require(4096<=mebibytes<=6144,"Elaboration budget must be 4 to 6 GiB")
    if mebibytes==6144:
        return ["-Xms1024m","-Xmx5728m","-XX:+UseG1GC","-XX:+UseStringDeduplication"]
    return ["-Xms896m",f"-Xmx{mebibytes-384}m","-XX:+UseSerialGC",
            "-XX:NewSize=192m","-XX:MaxNewSize=384m","-XX:MinHeapFreeRatio=8","-XX:MaxHeapFreeRatio=20"]


def capture(root,classes):
    require(not git(root,"status","--porcelain"),"Dirty hardware checkout")
    subs=git(root,"submodule","status","--recursive").splitlines()
    require(len(subs)>10 and all(not s.startswith(("+","-","U")) for s in subs),"Dependency pins")
    paths=[]
    for x in json.loads(classes.read_text())["value"]:
        p=Path(x.split(":",3)[3])
        require(p.is_absolute(),"Non-absolute classpath")
        if "compile.dest" in str(p):
            require(p.is_relative_to(root) and p.is_dir(),"Wrong Mill work tree")
        paths.append(p)
    require(any((p/"top/SimTop.class").is_file() for p in paths),"SimTop not compiled")
    files={}
    for p in paths:
        if p.is_file():
            files[str(p)]=digest(p)
        elif p.is_dir():
            files.update({str(q):digest(q) for q in sorted(p.rglob("*")) if q.is_file()})
    return dict(commit=git(root,"rev-parse","HEAD"), tree=git(root,"rev-parse","HEAD^{tree}"),
                src=git(root,"rev-parse","HEAD:src"),dependencies=subs,classpath=list(map(str,paths)),
                materials=files,cp_index=digest(classes))


def archived_fir(root,src,identity,work,variant):
    """Reuse the release's finished FIR emission. The parent job did NOT finish
    the FIR-to-SV stage. Ignore any partial SV and re-run that entire stage."""
    old=root/"cost8e"
    require(variant=="cost" and src==root/"dot8","Not the matching release")
    pin(old/"build-state.json","40d4abbba9e85228c905667c4477aded39cbe5725b10ce994d34958f41e284ad")
    pin(old/"plan.json","3342b10125da2e4b7f2a5cbc1050329278ae094d408bfb54b905c66104970e4f")
    pin(old/"source.json","3d15b68523e4c3811777008872e900d1106e077a5566e94410661486c4c22e2b")
    require(identity==json.loads((old/"source.json").read_text()),"Different elaboration source")
    prior=old/"cwd/build"
    fir=pin(prior/"rtl/SimTop.fir","1a8e10ec9eaf77401b5d5d2ce9733c31783858bf0d1b85ec7606bea664737bae")
    shutil.copytree(prior/"generated-src",work/"generated-src")
    return fir


def lower(root,fir,rtl,short=False):
    # Debug source positions are already omitted in the release SV. Discard
    # them during FIR parsing, and run MLIR serially to reduce peak RSS.
    path=Path(os.environ["CHISEL_FIRTOOL_PATH"])/"firtool"
    return [str(path),str(fir),"-warn-on-unprocessed-annotations","-output-annotation-file",
            "circt.anno.json","--repl-seq-mem","--repl-seq-mem-file=SimTop.sv.conf","-O=release",
            "--disable-annotation-unknown",
            "--lowering-options=explicitBitcast,disallowLocalVariables,disallowPortDeclSharing,locationInfoStyle=none",
            "--prefer-info-locators" if short else "--ignore-info-locators",
            "--mlir-disable-threading","--split-verilog",f"-o={rtl}"]


def restore_fir(root,prior,work,identity,variant,flags):
    require(prior.parent==root and not prior.is_symlink(),"Foreign FIR directory")
    state=json.loads((prior/"build-state.json").read_text())
    require(state["status"]=="LAB_FIR_READY" and state["profile"]==variant and state["flags"]==flags,
            "Different FIR variant")
    require(identity==json.loads(pin(prior/"source.json",state["source"]).read_text()),
            "Different elaboration input")
    plan=json.loads(pin(prior/"plan.json",state["plan"]).read_text())
    require(plan["plan_sha"]==PLAN and plan["variant"]==variant and
            plan["commands"][0][0]=="generate","Elaboration options")
    pin(prior/"generate.log",state["stages"]["generate"]["log"])
    prior_work=prior/"cwd/build"
    for name,h in state["generated"].items():
        require(Path(name).name==name,"Generated filename")
        pin(prior_work/"generated-src"/name,h)
    require(set(p.name for p in (prior_work/"generated-src").iterdir())==set(state["generated"]),
            "Generated files changed")
    shutil.copytree(prior_work/"generated-src",work/"generated-src")
    return pin(prior_work/"rtl/SimTop.fir",state["fir"])


def build(root,archive,src,out,variant,jobs,reuse_fir=False,emit_only=False,prior=None,probe=None):
    require(jobs in (1,2,3,4) and jobs<=len(os.sched_getaffinity(0))<=4, "CPU budget")
    require((root/"exclusive").is_file(),"Invoke with exclusive.py")
    out.mkdir()
    cwd=out/"cwd"
    work=cwd/"build"
    rtl=work/"rtl"
    tmp=cwd/"tmp"
    rtl.mkdir(parents=True)
    tmp.mkdir()
    classes=src/"out/xiangshan/test/runClasspath.json"
    identity=capture(src,classes)
    save(out/"source.json",identity)
    if variant=="kitT":
        from production import check_tree
        check_tree(root,src,identity,True)
    elif variant in ("shared","carry","carry8","carryT","pairedT","lookT","wideT"):
        receipt="shared-src" if variant=="shared" else "carry-src"
        overlay=json.loads((root/receipt/"source.json").read_text())
        require(identity["tree"]==overlay["source_tree"] and overlay["release"]==RELEASE,
                "Wrong shared build")
    else:
        require(identity["commit"]==RELEASE and identity["src"]=="78a0c93852dced038f645205e33d36a520fedfcd",
                "Wrong release")
    # Only the fixed plan, rehashed above, supplies options. Do not run archived shell text.
    with zipfile.ZipFile(pin(archive,PLAN)) as z:
        saved=json.loads(z.read(PLAN_FILE))
    env={k:v for k,v in saved["environment"].items() if k not in ("NOOP_HOME","PATH","TMPDIR","TMP","TEMP",
                                                                    "CHISEL_FIRTOOL_PATH")}
    path=str(Path.home()/"riscv-tools/verilator-5.052/bin")+":/usr/bin:/bin"
    env.update(NOOP_HOME=str(src),PATH=path,TMPDIR=str(tmp),TMP=str(tmp),TEMP=str(tmp),
               CHISEL_FIRTOOL_PATH=os.environ["CHISEL_FIRTOOL_PATH"],
               VDOT_DOT16=str(int(variant in ("shared","carry","carryT","pairedT","lookT","wideT","kitT"))))
    if variant=="observe":
        env.update(VDOT_O2_TRACE="1",VDOT_T13_TRACE="1")
    if variant in ("carryT","pairedT","lookT","wideT","kitT"):
        # No VDotCfg remains in this design. The O2-specific observer relies
        # on the retired elastic slots. Only enable the stock ROB/CSR stream.
        env.update(VDOT_O2_ELASTIC="0",VDOT_O2_TRACE="0",VDOT_T13_TRACE="1")
    gen=dict(env,NOOP_HOME=str(cwd),PATH=path+":"+str(src/"src/main/resources"))
    cp=":".join(identity["classpath"])
    bytecode=None
    if variant in ("pairedT","lookT","wideT"):
        from rtl.byte_overlay import classpath,fir_modules
        bytecode=classpath(root,out/"source.json",variant)
        cp=bytecode["path"]+":"+cp
        if prior:
            require(json.loads((prior/"build-state.json").read_text())["bytecode"]==bytecode,"FIR bytecode")
    opts=saved["java"][14:].copy()
    require(opts[opts.index("--target")+1]=="systemverilog" and "--dump-fir" in opts,"Generation plan")
    opts[opts.index("--target")+1]="chirrtl"
    opts.remove("--split-verilog")
    while "--firtool-opt" in opts:
        i=opts.index("--firtool-opt")
        del opts[i:i+2]
    # A normal anonymous heap. Generate and lower in separate processes.
    heap=[] if reuse_fir or prior else java_heap(int(os.environ["LAB_BUILD_MIB"]))
    java=[str(Path(os.environ["JAVA_HOME"])/"bin/java"),*heap,
          "-Xlog:gc,gc+heap=info","-Xss16m","-XX:ActiveProcessorCount=3","-XX:+ExitOnOutOfMemoryError",
          "-Djava.io.tmpdir="+str(tmp),"-cp",cp,"top.SimTop","--target-dir",str(rtl),*opts]
    memory=["/usr/bin/bash","-e",str(src/"scripts/gen_sep_mem.sh"),str(src/"scripts/vlsi_mem_gen"),
            str(rtl/"SimTop.sv.conf"),str(rtl)]
    native=["/usr/bin/make","-C",str(src/"difftest"),"emu",f"BUILD_DIR={work}",f"NOOP_HOME={src}",
            f"DESIGN_DIR={src}",*saved["native"][7:-2],f"TIME_CMD=/usr/bin/time -avp -o {work}/time.log",f"-j{jobs}"]
    require("MinimalConfig" in java and "--enable-difftest" in java and
            {"EMU_THREADS=1","NO_DIFF=0","NUM_CORES=1","OPT_FAST=-O3","OPT_SLOW=-O0"}<=set(native),
            "Build flags")
    lower_env=dict(gen,LD_PRELOAD="/usr/lib/x86_64-linux-gnu/libjemalloc.so.2",
                   MALLOC_CONF="narenas:1,dirty_decay_ms:10,muzzy_decay_ms:0,background_thread:false")
    flags={k:v for k,v in env.items() if k.startswith("VDOT_")}
    if prior is not None:
        fir=restore_fir(root,prior,work,identity,variant,flags)
    else:
        fir=archived_fir(root,src,identity,work,variant) if reuse_fir else rtl/"SimTop.fir"
    short={}
    if probe is not None:
        from fir_text import compact
        require(reuse_fir or prior is not None,"Use a separate, finished FIR stage")
        ref=json.loads((probe/"result.json").read_text())
        require(ref["status"]=="SOURCE_LOCATIONS_ONLY" and len(ref["rtl"])>=39 and
                ref["stats"]["script"]==digest(Path(__file__).with_name("fir_text.py")) and
                ref["firtool"]==digest(Path(env["CHISEL_FIRTOOL_PATH"])/"firtool"),"Wrong compact probe")
        for name,h in ref["rtl"].items():
            pin(probe/"lowered"/name,h)
        shrunk=out/"SimTop.fir"
        short=compact(fir,shrunk)
        short.update(probe=digest(probe/"result.json"),original=str(fir))
        require(short["raw"]==(json.loads((prior/"build-state.json").read_text())["fir"] if prior else
                              "1a8e10ec9eaf77401b5d5d2ce9733c31783858bf0d1b85ec7606bea664737bae"),
                "FIR input changed")
        pin(shrunk,short["packed"])
        print(time.ctime(),"compact",short["original_bytes"],"to",short["bytes"],flush=True)
        fir=shrunk
    stages=[] if reuse_fir or prior is not None else [("generate",java,gen)]
    stages.extend([("lower",lower(root,fir,rtl,short=bool(short)),lower_env),("memory",memory,env),
                   ("native",native,dict(env,MALLOC_ARENA_MAX="2"))])
    save(out/"plan.json",dict(variant=variant,plan_sha=PLAN,commands=stages,
          source_locations=short,
          prior=digest(prior/"build-state.json") if prior is not None else None))
    status=dict(status="BUILDING",source_commit=identity["commit"],src_tree=identity["src"],
                source_root=str(src),profile=variant,flags={k:v for k,v in env.items() if k.startswith("VDOT_")},
                plan=digest(out/"plan.json"),source=digest(out/"source.json"),started=time.time(),stages={})
    try:
        for name,cmd,context in (stages[:1] if emit_only else stages[:-1]):
            if bytecode is not None:
                status["bytecode"]=bytecode
            if name=="lower":
                status["fir"]=digest(fir)
                status["firtool"]=digest(Path(cmd[0]))
                status["previous_emission"]=reuse_fir or prior is not None
            print(time.ctime(),name,flush=True)
            save(out/"build-state.json",status)
            log=out/(name+".log")
            with log.open("wb") as f:
                s=time.time()
                proc=subprocess.run(["/usr/bin/time","-v","-o",str(out/(name+".time")),*cmd],
                                    cwd=cwd,env=context,stdout=f,stderr=subprocess.STDOUT)
            status["stages"][name]=dict(started=s,finished=time.time(),exit=proc.returncode,log=digest(log))
            require(proc.returncode==0,f"{name} failed")
            if name=="generate":
                require(fir.stat().st_size>100000000,"Incomplete FIR")
                status["fir"]=digest(fir)
                if bytecode is not None:
                    status["adder_modules"]=fir_modules(fir,wide=variant=="wideT")
                if variant=="kitT":
                    from rtl.byte_overlay import fir_modules
                    status["adder_modules"]=fir_modules(fir,wide=True)
                generated=work/"generated-src"
                status["generated"]={p.name:digest(p) for p in sorted(generated.iterdir()) if p.is_file()}
                require({"difftest_profile.json","difftest-dpic.cpp","DifftestMacros.v","diffstate.h"}<=
                        set(status["generated"]),"DiffTest generation incomplete")
            if name=="lower":
                require((rtl/"SimTop.sv").is_file(),"No top")
            if name=="memory":
                files={p.relative_to(work).as_posix():digest(p) for p in sorted(work.rglob("*"))
                       if p.is_file() and p.suffix in {".sv",".v",".cpp",".h",".json",".conf",".f"}}
                save(out/"rtl-index.json",files)
                status["rtl_index"]=digest(out/"rtl-index.json")
        if not emit_only:
            for rel,h in files.items():
                pin(work/rel,h)
        require(capture(src,classes)==identity,"Source changed during build")
        if bytecode is not None:
            require(bytecode==classpath(root,out/"source.json",variant),"Changed bytecode")
        status.update(status="LAB_FIR_READY" if emit_only else "LAB_RTL_READY",finished=time.time())
    except BaseException as exc:
        status.update(status="FAILED",error=repr(exc),finished=time.time())
        raise
    finally:
        save(out/"build-state.json",status)
    print(status["status"],status.get("rtl_index",status["fir"]),flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("src",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("variant",choices=("cost","observe","shared","carry","carry8","carryT","pairedT","lookT","wideT","kitT"))
    ap.add_argument("--jobs",type=int,default=3)
    ap.add_argument("--compact-probe",type=Path,help="Location-only reduction verified on a real VFEX0")
    g=ap.add_mutually_exclusive_group()
    g.add_argument("--reuse-fir",action="store_true",help="Use the pinned, already emitted release FIR")
    g.add_argument("--emit-only",action="store_true",help="Stop after successful Chisel elaboration")
    g.add_argument("--from-fir",type=Path,help="Resume a checked LAB_FIR_READY run in a fresh directory")
    a=ap.parse_args()
    build(Path.cwd(),Path.cwd()/"prefix-raw.zip",a.src.resolve(),a.out.resolve(),a.variant,a.jobs,
          a.reuse_fir,a.emit_only,a.from_fir.resolve() if a.from_fir else None,
          a.compact_probe.resolve() if a.compact_probe else None)

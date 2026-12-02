"""Build a private NEMU with the group-dot opcode using the archived tool configuration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

PINS = {
    "include/isa-all-instr.h":"a99d39ba7679ac8fa289fa69c6dfa3dbd01120b4f04f02585846545645e2d880",
    "instr/decode.c":"e4f60c8241641755a9fd83437b06a42b85458e8bfc11a732f0495c15babfa75d",
    "instr/rvv/exec.h":"fd3275e37423756c9cf9ee7c6059c18d2bbef5bfc82ea2990aad75166c3f9ef6",
    "instr/rvv/vdot16.h":"2f41e8a42a9d8c39ceea8e9c6d855b941fff257daa4abbdc067f36c118c16e00",
}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    original=args.frozen.resolve(strict=True)
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    src=out/"source"
    # Copy relative dependencies into the private tree. The historic softfloat archive
    # link is absolute and may be stale; regenerate it with the private build.
    def ignore(directory,names):
        skip={".git"}
        if Path(directory)==original/"source/resource/softfloat/build":
            skip.add("softfloat.a")
        return skip
    shutil.copytree(original/"source",src,ignore=ignore)
    riscv=src/"src/isa/riscv64"
    for name,digest in PINS.items():
        if hashlib.sha256((riscv/name).read_bytes()).hexdigest()!=digest:
            raise ValueError(name)
    def edit(name,before,after):
        file=riscv/name
        text=file.read_text()
        if text.count(before)!=1:raise ValueError(name)
        file.write_text(text.replace(before,after))
    edit("include/isa-all-instr.h","f(vdot16)","f(vdot16) f(vquad4)")
    insn='def_INSTR_IDTAB("0000111 ????? ????? 000 ????? 00010 11", R, vdot16);'
    edit("instr/decode.c",insn,insn+'\n  def_INSTR_IDTAB("0001001 ????? ????? 000 ????? 00010 11", R, vquad4);')
    edit("instr/rvv/exec.h",'#include "vdot16.h"','#include "vdot16.h"\n#ifdef CONFIG_CUSTOM_VDOT16\n#include "quad4.h"\n#endif')
    shutil.copyfile(Path(__file__).with_name("quad4.h"),riscv/"instr/rvv/quad4.h")
    config=original/"feature1-01/nemu.config"
    if hashlib.sha256(config.read_bytes()).hexdigest()!="fd61833b10efdf2cc1378196bc76c98ae10ea8db7a97f78516e46d5745889e67":
        raise ValueError("Unexpected feature configuration")
    shutil.copyfile(config,src/".config")
    env=dict(os.environ,NEMU_HOME=str(src),CCACHE_DISABLE="1")
    with (out/"build.log").open("w") as log:
        for cmd in ([str(src/"tools/kconfig/build/conf"),"--syncconfig","Kconfig"],
                    ["make","-j2","__NOT_DEFINED=","CPT_CROSS_COMPILE=riscv64-linux-gnu-"]):
            subprocess.run(cmd,cwd=src,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    binary=src/"build/riscv64-nemu-interpreter-so"
    sha=hashlib.sha256(binary.read_bytes()).hexdigest()
    (out/"identity.json").write_text(json.dumps(dict(binary=str(binary),sha256=sha,base_files=PINS),indent=2)+"\n")
    print(sha)


if __name__=="__main__":
    main()

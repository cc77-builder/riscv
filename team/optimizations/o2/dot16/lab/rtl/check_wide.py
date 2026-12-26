"""Compare the two emitted FP pipelines bitwise on every clock, including stalls."""
import argparse
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import zipfile
from prove_wide import MOD,ADD,SV_GOLD,checked_replace,identity
from common import HERE,digest,pin,require,save

SOURCES=(MOD,ADD,"CSA3to2.sv","CSA4to2.sv","CSA_Nto2With3to2MainPipeline.sv",
         "BoothEncoderF64F32F16.sv")
CPP=Path(__file__).with_name("WideCheck.cpp")
WRAPPER="""module Pair(
  input clock, reset, io_fire,
  input [63:0] io_fp_a, io_fp_b, io_fp_c,
  input io_uop_idx,
  input [63:0] io_widen_a, io_widen_b,
  input [2:0] io_round_mode,
  input [1:0] io_fp_format,
  input [3:0] io_op_code,
  input io_res_widening,
  output [63:0] oldResult, newResult,
  output [19:0] oldFlags, newFlags
);
  RefFma ref0 (.io_fp_result(oldResult), .io_fflags(oldFlags), .*);
  VectorFloatFMA dut (.io_fp_result(newResult), .io_fflags(newFlags), .*);
endmodule
"""


def test(root,out,stem):
    require((root/"exclusive").is_file() and len(os.sched_getaffinity(0))<=4,"Exclusive")
    proof=HERE/"evidence/wide-proof.json"
    record=json.loads(proof.read_text())
    pin(proof.with_suffix(".zip"),record["sha256"])
    require(record["status"]=="WIDE_SUM_EQUIVALENT" and
            record["variants"]=={s or "16":identity(root,s) for s in ("","8")},"Unproven RTL")
    out.mkdir()
    src=root/"unitwide/VFEX0"
    ref=pin(root/"unitlook/VFEX0"/MOD,SV_GOLD)
    (out/"RefFma.sv").write_text(checked_replace(ref.read_text(),"module VectorFloatFMA(","module RefFma("))
    (out/"Pair.sv").write_text(WRAPPER)
    for name in SOURCES:
        shutil.copyfile(src/name,out/name)
    shutil.copyfile(CPP,out/CPP.name)
    exe=Path(shutil.which("verilator")).resolve()
    cmd=[str(exe),"--cc","--exe","--build","-j","2","--assert","--threads","1","-Wno-fatal",
         "--top-module","Pair","--Mdir",str(out/"obj"),"Pair.sv","RefFma.sv",*SOURCES,str(out/CPP.name)]
    binary=out/"obj/VPair"
    save(out/"plan.json",dict(cmd=cmd,proof=digest(proof),reference=digest(ref),harness=digest(CPP),
         verilator=digest(exe),verilator_bin=digest(exe.with_name("verilator_bin")),
         version=subprocess.check_output([exe,"--version"],text=True).strip()))
    for name,argv in (("compile",cmd),("check",[str(binary)])):
        with (out/(name+".log")).open("xb") as f:
            subprocess.run(argv,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=480)
    line=(out/"check.log").read_text().strip()
    require(re.fullmatch(r"PASS clocks=196621 requests=196608 enabled=\d+ nonzero=\d+ flagged=\d+ "
                         r"flag_mask=[a-f0-9]{5} fingerprint=[a-f0-9]{16}",line),line)
    stats=dict(x.split("=") for x in line.split()[1:])
    require(150000<int(stats["enabled"])<196608 and int(stats["flagged"])>=5000 and
            int(stats["nonzero"])>=10000,"Insufficient coverage")
    require(record["variants"]=={s or "16":identity(root,s) for s in ("","8")},"Changed RTL")
    files={p.name:digest(p) for p in sorted(out.iterdir()) if p.is_file()}
    require(all(files[k]==record["variants"]["16"]["rtl"][k] for k in SOURCES),"TP mismatch")
    with zipfile.ZipFile(stem.with_suffix(".zip"),"x") as z:
        for name in files:
            z.writestr(zipfile.ZipInfo(name),(out/name).read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    save(stem.with_suffix(".json"),dict(status="VFMA_PAIR_PASS",checker=digest(Path(__file__)),
         binary=digest(binary),coverage=stats,files=files,sha256=digest(stem.with_suffix(".zip"))))
    print(line)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("stem",type=Path)
    args=ap.parse_args()
    test(Path.cwd(),args.out.resolve(),args.stem.resolve())

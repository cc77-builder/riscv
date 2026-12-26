"""Offline checks for the local integer sum, its connections, and FP regressions."""
import json
import re
from common import HERE,digest,pin,require,sha
from alu_review import open_archive

RTL=HERE/"rtl"
MOD="VectorFloatFMA.sv"
ADD="VDotWideSum.sv"
GOLD="586a73f0af1e725bd6aa7e1b115fd6839d3545855559ac9647fb315789043bbb"


def connections(old,new):
    decl="wire [106:0] _adder_lowbit_f64_T = 107'(_U_CSA3to2_io_out_sum + _U_CSA3to2_io_out_car);"
    alias="wire [106:0] _wideSum_z;"
    inst=("VDotWideSum wideSum ( .a (_U_CSA3to2_io_out_sum), .b (_U_CSA3to2_io_out_car), "
          ".z (_wideSum_z) );")
    first,second=(" ".join(x.decode().split()) for x in (old,new))
    require(first.count(decl)==second.count(alias)==second.count(inst)==1 and
            "_wideSum_z" not in first and "_adder_lowbit_f64_T" not in second,"FMA wiring")
    before=" ".join(first.replace(decl,"").split())
    after=" ".join(second.replace(alias,"").replace(inst,"").replace("_wideSum_z","_adder_lowbit_f64_T").split())
    require(before==after and before.count("_adder_lowbit_f64_T")==208,"Other FMA edits")
    return dict(tokens=len(before.split()),references=208,context=sha(before.encode()))


def arithmetic(proof,z):
    require(proof["status"]=="WIDE_SUM_EQUIVALENT" and proof["inputs"]==214 and proof["outputs"]==107
            and proof["wiring_fault_rejected"] and set(proof["variants"])=={"16","8"},"Wide proof")
    pin(RTL/"prove_wide.py",proof["checker"])
    require(sha(z["old.sv"])==GOLD,"Unknown reference FMA")
    ctx=connections(z["old.sv"],z["new.sv"])
    m=(RTL/"WideMiter.sv").read_bytes()
    fault=b".b(b ^ (107'd1 << 80))"
    require(z["all.sv"]==m and z["bad.sv"]==m.replace(b".b(b)",fault) and
            b"SAT proof finished - no model found: SUCCESS!" in z["all.log"] and
            b"proof did fail" in z["bad.log"],"Wide SAT result")
    require(z["all.v"].replace(b".b(b)",fault)==z["bad.v"] and fault in z["bad.v"] and
            b"wire [106:0] reference = a + b;" in z["all.v"] and
            b"assign different = actual != reference;" in z["all.v"],"Converted proof")
    for key in ("all","bad"):
        expected=f"read_verilog {key}.v\nprep -top WideMiter -flatten\ncheck -assert\n"
        expected+="sat -verify -prove different 0 -show-inputs -show-outputs\n"
        require(z[key+".ys"]==expected.encode(),"Unexpected solver script")
    dual=proof["variants"]["16"]
    for variant in proof["variants"].values():
        require(variant["common"]==ctx and variant["rtl"][MOD]==sha(z["new.sv"])
                and variant["rtl"][ADD]==sha(z[ADD]) and variant["classes"]==dual["classes"] and
                variant["inputs"]==dual["inputs"] and variant["inputs"]["VDotWideSum.scala"]==
                digest(RTL/"VDotWideSum.scala"),"Wrong emitted FMA")


def regression(folder,proof,z,run,r):
    plan=json.loads(r["plan.json"])
    require(run["status"]=="VFMA_PAIR_PASS" and plan["reference"]==GOLD and
            plan["proof"]==digest(folder/"wide-proof.json") and
            sha(r["WideCheck.cpp"])==plan["harness"]==digest(RTL/"WideCheck.cpp") and
            run["checker"]==digest(RTL/"check_wide.py"),"Wrong FP harness")
    require(r["RefFma.sv"]==z["old.sv"].replace(b"module VectorFloatFMA(",b"module RefFma(")
            and r[MOD]==z["new.sv"] and r[ADD]==z[ADD] and
            b"RefFma ref0 (.io_fp_result(oldResult), .io_fflags(oldFlags), .*);" in r["Pair.sv"] and
            b"VectorFloatFMA dut (.io_fp_result(newResult), .io_fflags(newFlags), .*);" in r["Pair.sv"],
            "FP comparison wiring")
    for key in (MOD,ADD,"BoothEncoderF64F32F16.sv","CSA3to2.sv","CSA4to2.sv","CSA_Nto2With3to2MainPipeline.sv"):
        require(all(sha(r[key])==p["rtl"][key] for p in proof["variants"].values()) and
                key in plan["cmd"],"FP RTL mismatch")
    line=r["check.log"].decode().strip()
    require(re.fullmatch(r"PASS clocks=196621 requests=196608 enabled=178358 nonzero=196123 flagged=177350 "
                         r"flag_mask=bdef7 fingerprint=d74569061b0d0513",line) and
            dict(v.split("=") for v in line.split()[1:])==run["coverage"],"FP trace mismatch")


def review(folder):
    proof,z=open_archive(folder,"wide-proof")
    run,r=open_archive(folder,"wide-fp")
    arithmetic(proof,z)
    regression(folder,proof,z,run,r)
    prior=json.loads((folder/"alu-integration.json").read_text())
    for width,meta in proof["variants"].items():
        before=prior["variants"][width]
        files={"filelist.f","firrtl_black_box_resource_files.f"}
        old=before["rtl"]
        require(meta["before"]==before["unit"] and meta["source"]==before["source"] and
                set(old)-set(meta["rtl"])==files and set(meta["rtl"])-set(old)=={ADD} and
                all(meta["rtl"][k]==old[k] for k in set(old)-files-{MOD,"LogPerfEndpoint.sv"}),
                "Unrelated changes")
    return proof["variants"],run["coverage"]

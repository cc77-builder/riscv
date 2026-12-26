"""Tie the instruction tests to the installed hardware, emitted files and run logs."""
import json
from common import HERE,digest,require,sha
from alu_review import open_archive


def validate(folder,d,z):
    info=json.loads(z["emitted.json"])
    require(d["status"]=="DECODE_SPLIT_PASS" and d["kit"]==info["kit"]==digest(folder/"kit-check.json")
            and d["checker"]==digest(HERE/"rtl/decode.py") and
            info["generator"]==sha(z["LabDecode.scala"])==digest(HERE/"rtl/LabDecode.scala") and
            sha(z["DecodeCheck.cpp"])==digest(HERE/"rtl/DecodeCheck.cpp"),"Decoder inputs")
    require(set(info["results"])==set(d["tests"])=={"8","16"},"Modes")
    kit,compiled=open_archive(folder,"kit-check")
    result={}
    for width,v in info["results"].items():
        dual=width=="16"
        code="unitkit" if dual else "unitkit8"
        plan=json.loads(compiled[code+"/plan.json"])
        require(info["source"]==plan["source"] and info["compiler"]==plan["compiler"] and
                sha(compiled[code+"/result.json"])==v["exu"] and
                v["flags"]==dict(plan["flags"],VDOT_O2_ELASTIC="0") and
                v["flags"]["VDOT_DOT16"]==str(int(dual)),"Wrong decoder mode")
        def raw(k):
            return z[width+"/"+k]
        require({"DecodeUnit.sv","DecodeUnitComp.sv","VecExceptionGen.sv","UopInfoGen.sv","LabDecode.sv"}
                <=set(v["files"]) and all(sha(raw(k))==h for k,h in v["files"].items()),"Decoder files")
        r=json.loads(raw("result.json"))
        p=json.loads(raw("plan.json"))
        require(r["log"]==sha(raw("check.log")) and r["plan"]==sha(raw("plan.json")) and
                r["build"]==sha(raw("build.log")) and p["generated"]==sha(z["emitted.json"]) and
                p["harness"]==sha(z["DecodeCheck.cpp"]) and p["run"][-1]==width and
                "--assert" in p["cmd"],"Decoder simulation")
        line=raw("check.log").decode().strip()
        metrics=dict(x.split("=") for x in line.split()[1:])
        require(line.startswith("PASS width="+width+" ") and "\n" not in line and
                d["tests"][width]==r["coverage"]==metrics,"Decoder summary")
        m={k:int(s) for k,s in metrics.items()}
        count=2 if dual else 1
        require(m["legal_tuples"]==count*131072 and m["rejected_wide"]==(2-count)*131072 and
                m["out"]>=count*196611 and m["exceptions"]>=count*65535 and
                m["custom_fields"]==m["opv_fields"]==8192 and m["vmuls"]==8 and m["discarded"]>100 and
                m["bubbles"]>1000 and m["stalls"]>1000,"Insufficient instruction coverage")
        result[width]=m
    return result


def review(folder):
    return validate(folder,*open_archive(folder,"decode"))

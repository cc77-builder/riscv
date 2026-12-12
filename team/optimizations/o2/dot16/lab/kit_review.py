"""Check the distribution against actual parent mapping, regression logs and the emitted source tree."""
import json
import re
import zipfile
from common import HERE,digest,pin,require,sha
from alu_review import open_archive
from rtl.overlay import RELEASE


def logger(text):
    prefix,body=text.split(b"    always @(posedge clock) begin\n")
    events,suffix=body.split(b"    end // always @(posedge)\n")
    lines=re.findall(rb"      if \(\(\x60PRINTF_COND_\) & x1_bore(?:_\d+)? & ~reset\)\n"
                     rb"        \$fwrite\(32'h80000002,\n"
                     rb'                "\[ERROR\]\[time=%d\] xiangshan\.[\w.]+@[0-9a-f]+: [^"\n]*",\n'
                     rb"                64'h0(?:, x2_bore(?:_\d+)?)?\);\n",events)
    require(lines and b"".join(lines)==events,"Unknown logging code")
    return prefix,sorted(re.sub(rb"@[0-9a-f]+: ",b"@: ",s,count=1) for s in lines),suffix


def validate(folder,kit,source,d,z):
    manifest=json.loads(source["manifest.json"])
    require(kit["status"]=="DUAL_PATCH_KIT" and
            kit["builder"]==digest(HERE/"rtl/hardware_kit.py") and
            d["checker"]==digest(HERE/"rtl/check_kit.py") and
            d["status"]=="INSTALLED_PAIR_EQUIVALENT" and d["kit"]==digest(folder/"hardware-kit.json"),
            "Package receipt")
    require(manifest["revision"]==RELEASE and manifest["vendor"]=="cadd3c2f43096e253d61296b33ac697be8354e29"
            and manifest["files"]=={k:sha(v) for k,v in source.items() if k!="manifest.json"} and
            manifest["files"]["xiangshan.patch"]==json.loads((folder/"installed.json").read_text())["patch"]
            and source["verify.py"]==(HERE/"rtl/verify_kit.py").read_bytes() and
            source["README.md"]==(HERE/"rtl/kit-readme.md").read_bytes(),"Source kit")
    file,=[k for k in z if k.endswith("/installation.json")]
    directory=file.removesuffix("installation.json")
    install=json.loads(z[file])
    require(sha(z[file])==d["installation"] and install["status"]=="PATCH_COPY_PASS" and
            install["source_tree"]==d["source"] and install["kit"]==d["kit"] and
            z[directory+"before.log"]==b"RELEASE_VERIFIED\n" and
            z[directory+"after.log"]==z[directory+"restored.log"]==b"PATCHES_VERIFIED\n" and
            b"ValueError: src/main/scala/yunsuan/vector/VDotWideSum.scala" in z[directory+"damaged.log"],
            "Installation check")
    require(all(sha(z[directory+k])==v for k,v in install["logs"].items()),"Installation logs")
    parents=json.loads((folder/"parents.json").read_text())
    expected={(width,unit) for width in ("8","16") for unit in ("VFEX0","VFEX4")}
    require(len(d["units"])==4 and {(p["width"],p["unit"]) for p in d["units"]}==expected,"Unit coverage")
    total=changed=events=0
    with zipfile.ZipFile(pin(folder/"parents.zip",parents["sha256"])) as p:
        for row in d["units"]:
            width,unit=row["width"],row["unit"]
            s="8" if width=="8" else ""
            name="unitkit"+s+"/"
            base="unitwide"+s if unit=="VFEX0" else "unit16"
            mapped=base+("-ex0" if unit=="VFEX0" else "-ex4")
            ident=json.loads(p.read("map-"+mapped+"/identity.json"))
            installed=z[name+"result.json"]
            emitted=json.loads(installed)
            spec=json.loads(z[name+"plan.json"])
            require(emitted["plan"]==sha(z[name+"plan.json"]) and
                    spec["profile"]=="kit"+s and spec["flags"]["VDOT_DOT16"]==str(int(width=="16"))
                    and not spec["extra"] and spec["generator"]==digest(HERE/"rtl/LabUnit.scala"),
                    "Wrong compiler inputs")
            require(row["installed"]==sha(installed) and row["baseline"]==ident["exu"]==
                    sha(z[base+"/result.json"]) and row["rtl"]==
                    {k:v for k,v in emitted["rtl"][unit].items() if k.endswith(".sv")},"Unit receipt")
            if unit=="VFEX0":
                require(manifest["control"][width]==ident["exu"],"Wrong VFEX0 elaboration")
            previous=json.loads(z[base+"/result.json"])["rtl"][unit]
            diff=sorted(k for k,h in row["rtl"].items() if previous[k]!=h)
            require(set(row["rtl"])=={k for k in previous if k.endswith(".sv")} and
                    all(sha(z[name+unit+"/"+k])==h for k,h in row["rtl"].items()) and
                    diff==row["byte_differences"] and set(diff)<={"LogPerfEndpoint.sv"},
                    "Different hardware")
            require(all(previous[k]==v for k,v in ident["rtl_sha256"].items() if k!="ClockGate.map.v"),
                    "Unmapped original")
            log=unit+"/LogPerfEndpoint.sv"
            require(sha(z[base+"/"+log])==row["log_before"]==previous["LogPerfEndpoint.sv"] and
                    logger(z[base+"/"+log])==logger(z[name+log]) and
                    len(logger(z[name+log])[1])==row["events"],"Print events")
            total+=len(row["rtl"])
            changed+=len(diff)
            events+=row["events"]
            if unit=="VFEX0":
                path="exukit"+s+"/"
                test=json.loads(z[path+"result.json"])
                require(test["status"]=="EXU_COMPONENT_PASS" and test["plan"]==sha(z[path+"plan.json"])
                        and json.loads(z[path+"plan.json"])["rtl"]==sha(installed)
                        and test["check"]==sha(z[path+"check.log"]) and
                        d["tests"][width]==test["coverage"]==parents["tests"]["wide"+s]
                        ==dict(w.split("=") for w in z[path+"check.log"].decode().split()[1:]),
                        "Installation test")
    return dict(files=total,identical=total-changed,loggers=changed,events=events,
                issued=sum(int(r["issued"]) for r in d["tests"].values()))


def review(folder):
    return validate(folder,*open_archive(folder,"hardware-kit"),*open_archive(folder,"kit-check"))

"""Derive one temporary Yunsuan compilation unit without editing the submodule."""
from pathlib import Path
import json
import re
from common import digest,pin,require

SOURCE=Path("yunsuan/src/main/scala/yunsuan/vector/VectorALU/VIntAdder64b.scala")
ORIGINAL="e4308e00dd776065b0be0f485a6222fa52ae141890d562f3b66240d461ca79ab"
ADDER=Path(__file__).with_name("VDotByteAdder.scala")

def splice(root):
    text=pin(root/SOURCE,ORIGINAL).read_text()
    begin=text.index("  /**\n    * Chain all eight 8bit-adders")
    keep=text.index("  val cout = Wire(Vec(8, Bool()))",begin)
    change=text.index("  for (i <- 0 until 8) {",keep)
    stop=text.index("  /**\n    * Integer Compare",change)
    require(text[change:stop].count("adder_8b")==3 and "cin(i)" in text[change:stop],"Source changed")
    return text[:begin]+text[keep:change]+"""  private val selectWidth = Wire(new SewOH)
  selectWidth.oneHot := Mux(opcode.isAddSub, eewVd.oneHot, eewVs1.oneHot)
  private val boundaries = (1 until 8).map { i =>
    if (i == 4) selectWidth.is64
    else if (i % 2 == 0) selectWidth.is64 || selectWidth.is32
    else !selectWidth.is8
  }
  private val add = Module(new VDotByteAdder)
  add.a := vs1_adjust
  add.b := vs2_adjust
  add.link := Cat(boundaries.reverse)
  add.seed := carryIn.asUInt
  for (i <- 0 until 8) {
    carryIn(i) := Mux(addWithCarry, Mux(vm, sub, vmask_adjust(i) ^ sub), sub)
    cout(i) := add.carries(i)
    vd(i) := add.bytes(i*8+7, i*8)
  }

"""+text[stop:]


def generate(root,out):
    files=[out/SOURCE.name,out/ADDER.name]
    require(not any(p.exists() for p in files),"Fresh temporary inputs required")
    files[0].write_text(splice(root))
    files[1].write_bytes(ADDER.read_bytes())
    return files


def classpath(root,source):
    """Select only the loader used for the two successful EXU elaborations."""
    classes=None
    proof={}
    for width,suffix in ((16,""),(8,"8")):
        base=root/("unitpaired"+suffix)
        spec=json.loads((base/"result.json").read_text())
        plan=json.loads(pin(base/"plan.json",spec["plan"]).read_text())
        require(plan["profile"]=="paired"+suffix and pin(base/"source.json",plan["source"]).read_bytes()
                ==source.read_bytes(),"EXU tree changed")
        require(plan["flags"]["VDOT_DOT16"]==str(int(width==16)) and
                plan["steps"][1][1][plan["steps"][1][1].index("-cp")+1].split(":")[0]
                ==str(base/"classes"),"EXU classpath")
        require(plan["extra"]=={SOURCE.name:digest(base/SOURCE.name),ADDER.name:digest(ADDER)} and
                (base/SOURCE.name).read_text()==splice(root/"carrytree"),"Different EXU sources")
        pin(base/ADDER.name,plan["extra"][ADDER.name])
        receipt=json.loads((root/("evidence/byte-proof-"+("01" if width==16 else "02")+".json")).read_text())
        require(receipt["status"]=="PROVED_BYTE_ADDER" and
                receipt["source"]["candidate"]==digest(base/"result.json"),"No byte-adder proof")
        for name in ("VDotByteAdder.sv","VIntAdder64b.sv"):
            pin(base/"VFEX0"/name,receipt["source"]["new"][name])
        folder=base/"classes"
        entries={p.relative_to(folder).as_posix():digest(p) for p in sorted(folder.rglob("*")) if p.is_file()}
        backend={k:v for k,v in entries.items() if k.startswith("yunsuan/")}
        require(set(backend)=={"yunsuan/vector/alu/"+s+".class" for s in
                ("VDotByteAdder","VIntAdder64b","VIntAdder64b$$anon$1")} and
                all(k in backend or k.startswith("team/lab/") for k in entries),"Unexpected class files")
        require(classes is None or backend==classes,"Two compilers disagree")
        classes=backend
        proof[str(width)]=dict(unit=digest(base/"result.json"),classes=entries)
    return dict(path=str(root/"unitpaired/classes"),proof=proof)


def fir_modules(fir):
    """Check module definitions, independent of annotations and source paths."""
    targets={"VIntAdder64b","VDotByteAdder","VDotSegmentAdder","VDotFold","VDotMacSlice"}
    found=set()
    match=re.compile(rb"^  (?:public )?module (\w+)(?:_\d+)?\s*:")
    with fir.open("rb") as f:
        for line in f:
            if line.startswith((b"  module ",b"  public module ")):
                m=match.match(line)
                if m:
                    found.add(re.sub(r"_\d+$","",m[1].decode()))
    require(targets<=found,sorted(targets-found))
    return sorted(targets)

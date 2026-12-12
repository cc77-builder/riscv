"""Change only the carry-propagation expression, retaining all FP decisions."""
from pathlib import Path
from byte_overlay import generate as integers
from common import pin,require

WIDE=Path(__file__).with_name("VDotWideSum.scala")
SOURCE=Path("yunsuan/src/main/scala/yunsuan/vector/VectorFloatFMA.scala")
GOLD="7b9fd9da02ec798d5b01d29f9641eeef678ab5ca781adde11b0e7fd194293c11"
SV_GOLD="586a73f0af1e725bd6aa7e1b115fd6839d3545855559ac9647fb315789043bbb"


def splice(root):
    raw=pin(root/SOURCE,GOLD).read_text()
    # All other classes in this file are taken unmodified from the verified classpath.
    text=raw.split("private[vector] class CSA3to2(",1)[0].rstrip()+"\n"
    key="  val adder_lowbit_f64 = U_CSA3to2.io.out_sum + U_CSA3to2.io.out_car"
    require(text.endswith("}\n") and text.count(key)==1,"Unexpected FMA")
    return text.replace(key,"""  require(U_CSA3to2.io.out_sum.getWidth == 107 && U_CSA3to2.io.out_car.getWidth == 107)
  private val wideSum = Module(new VDotWideSum)
  wideSum.a := U_CSA3to2.io.out_sum
  wideSum.b := U_CSA3to2.io.out_car
  val adder_lowbit_f64 = wideSum.z""")


def generate(root,out):
    src=integers(root,out,True)
    names=[out/SOURCE.name,out/WIDE.name]
    names[0].write_text(splice(root))
    names[1].write_bytes(WIDE.read_bytes())
    return src+names

"""Install the shared-multiplier experiment ONLY on an idle, separate release checkout."""
import argparse
from pathlib import Path
import hashlib
import json
import subprocess

RELEASE="c0d0a892a8315d34812810445b8d17e32d6050bf"
XS=Path("src/main/scala/xiangshan")
W=XS/"backend/fu/wrapper"
D=XS/"backend/decode"
Y=Path("yunsuan/src/main/scala/yunsuan")
TAP=Path(__file__).with_name("VDotMac.scala")
ADDER=TAP.with_name("VDotSegmentAdder.scala")


def tap_source(carry=False):
    text=TAP.read_text()
    if not carry:
        return text
    pos="  val fullProducts = IO(Output(UInt(128.W)))"
    if text.count(pos)!=1:
        raise ValueError("Changed product interface")
    return text.replace(pos,"""  // Chisel's last connection replaces the producer of the existing wire
  // for both standard instructions and reductions, at the same register.
  // Its inputs, fire condition and width predicates are unchanged.
  private val finish = Module(new VDotSegmentAdder)
  finish.a := wallaceOutReg(0)
  finish.b := wallaceOutReg(1)
  finish.pass := Cat(sewS1.is64, sewS1.is64 || sewS1.is32, !sewS1.is8)
  walOut := RegEnable(finish.out,fireS1)
"""+pos)


def git(root,*argv):
    return subprocess.check_output(["git","-C",root,*argv],text=True).strip()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def install(root,out,carry=False):
    if (root/"build").exists() or out.exists() or out.is_relative_to(root):
        raise FileExistsError("Need an unbuilt candidate and external receipt")
    if git(root,"rev-parse","HEAD")!=RELEASE or git(root,"status","--porcelain"):
        raise RuntimeError("Only a clean competition release is accepted")
    if (git(root/"yunsuan","rev-parse","HEAD")!="cadd3c2f43096e253d61296b33ac697be8354e29" or
        sha((root/Y/"vector/vectorIMAC/VIMac64b.scala").read_bytes())!=
            "1924b97cb17e9311f315a9055dc630498afbf825bec05ee11d0f8a6092fc80fa" or
        sha((root/Y/"package.scala").read_bytes())!=
            "0de45bd22d2461078730230f4af29175869c2d6aab7136ddf8ddde931705da1a"):
        raise RuntimeError("Check Yunsuan source, opcode and tap before porting")
    changed={}
    def swap(path,a,b):
        text=changed.get(path,(root/path).read_text())
        if text.count(a)!=1:
            raise ValueError(f"Unexpected context {path}: {a}")
        changed[path]=text.replace(a,b)
    swap(XS/"Parameters.scala",'Seq(VfdivCfg, VidivCfg, VDotCfg)','Seq(VfdivCfg, VidivCfg)')
    swap(D/"Instructions.scala",'  def VDOT_VV = BitPat("b0000001??????????000?????0001011")',
         '''  def VDOT_VV = BitPat("b0000001??????????000?????0001011")
  def VDOT16_VV = BitPat("b0000111??????????000?????0001011")''')
    swap(D/"isa/bitfield/RiscvInst.scala",
         '  def isVDot = xiangshan.backend.decode.VDotInstructions.VDOT_VV === this.ALL',
         '''  def isVDot = {
    import xiangshan.backend.decode.VDotInstructions._
    if (xiangshan.backend.fu.wrapper.VDotMac.extended)
      (VDOT_VV === this.ALL) || (VDOT16_VV === this.ALL)
    else VDOT_VV === this.ALL
  }''')
    swap(D/"VecDecoder.scala","import xiangshan.backend.fu.wrapper.VDotOpType",
         "import xiangshan.backend.fu.wrapper.VDotMac")
    swap(D/"VecDecoder.scala",'''  val customVdot: Array[(BitPat, XSDecodeBase)] = Array(
    VDOT_VV -> OPIVV(FuType.vdot, VDotOpType.s8x8, T, F, F,
      uopSplitType = UopSplitType.VEC_VDOT, src3 = SrcType.no),
  )''','''  val customVdot: Array[(BitPat, XSDecodeBase)] = {
    val base = Array[(BitPat, XSDecodeBase)](
      VDOT_VV -> OPIVV(FuType.vimac, VDotMac.eight, T, F, F,
        uopSplitType = UopSplitType.VEC_VDOT, src3 = SrcType.no))
    if (VDotMac.extended) base ++ Array[(BitPat, XSDecodeBase)](
      VDOT16_VV -> OPIVV(FuType.vimac, VDotMac.sixteen, T, F, F,
        uopSplitType = UopSplitType.VEC_VDOT, src3 = SrcType.no))
    else base
  }''')
    u=W/"VIMacU.scala"
    swap(u,"import yunsuan.vector.mac.VIMac64b","import xiangshan.backend.fu.vector.Bundles.VLmul")
    swap(u,"private val vimacs = Seq.fill(numVecModule)(Module(new VIMac64b))",
         """require(dataWidth == 128 && numVecModule == 2 && VLEN == 128 && latency == 2)
  private val vimacs = Seq.fill(numVecModule)(Module(new VDotMacSlice))""")
    swap(u,"""  io.out.bits.res.data := mgu.io.out.vd
  io.out.bits.res.vxsat.get := (outVxsat & mgu.io.out.active).orR
  io.out.bits.ctrl.exceptionVec.get(ExceptionNO.illegalInstr) := mgu.io.out.illegal""",
         """  // The scheduled operation, VL source and write enables all come from the
  // output stage. No live decoder inputs are allowed to steer a prior result.
  private val wide = if (VDotMac.extended) outCtrl.fuOpType === VDotMac.sixteen else false.B
  private val dot = (outCtrl.fuOpType === VDotMac.eight) || wide
  private val bad = outVecCtrl.vill || outVecCtrl.vsew =/= VSew.e8 ||
    outVlmul =/= VLmul.m1 || !outVm || outVstart =/= 0.U || outVl =/= Mux(wide,16.U,8.U)
  private val fold = Module(new VDotFold(if (VDotMac.extended) 16 else 8))
  fold.products := (if (VDotMac.extended) Cat(vimacs.reverse.map(_.fullProducts))
                    else vimacs.head.fullProducts)
  fold.wide := wide
  private val value = Cat(0.U(96.W), Mux(bad, 0.U(32.W), fold.word))
  io.out.bits.res.data := Mux(dot, value, mgu.io.out.vd)
  io.out.bits.res.vxsat.get := !dot && (outVxsat & mgu.io.out.active).orR
  io.out.bits.ctrl.vecWen.get := outCtrl.vecWen.get && !(dot && bad)
  io.out.bits.ctrl.v0Wen.get := outCtrl.v0Wen.get && !(dot && bad)
  io.out.bits.ctrl.exceptionVec.get(ExceptionNO.illegalInstr) := Mux(dot, bad, mgu.io.out.illegal)""")
    changed[W/TAP.name]=tap_source(carry)
    if carry:
        changed[W/ADDER.name]=ADDER.read_text()
    out.mkdir()
    for path,text in changed.items():
        (root/path).write_text(text)
    names=sorted(map(str,changed))
    subprocess.run(["git","-C",root,"add","--",*names],check=True)
    git(root,"diff","--cached","--check")
    patch=subprocess.check_output(["git","-C",root,"diff","--cached","--full-index","--binary"])
    (out/"shared.patch").write_bytes(patch)
    record=dict(release=RELEASE,source_tree=git(root,"write-tree"),diff=sha(patch),
                overlay=sha(Path(__file__).read_bytes()),files={k:sha((root/k).read_bytes()) for k in names})
    (out/"source.json").write_text(json.dumps(record,indent=2)+"\n")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("checkout",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--carry",action="store_true")
    args=ap.parse_args()
    install(args.checkout.resolve(),args.out.resolve(),args.carry)

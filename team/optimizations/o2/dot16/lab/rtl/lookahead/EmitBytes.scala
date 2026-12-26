package team.lab

import _root_.circt.stage.ChiselStage
import yunsuan.vector.alu.VDotByteAdder

object EmitBytes {
  def main(args: Array[String]): Unit = {
    val flags = Array("-disable-all-randomization","-strip-debug-info","--mlir-disable-threading",
        "--lowering-options=explicitBitcast,disallowLocalVariables,disallowPortDeclSharing,locationInfoStyle=none")
    for (arg <- args.tail) {
      ChiselStage.emitSystemVerilogFile(new VDotByteAdder(arg.toInt),
        args=Array("--target-dir",args(0)+"/m"+arg,"--split-verilog"),firtoolOpts=flags)
    }
  }
}

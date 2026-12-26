package team.lab

import chisel3._
import _root_.circt.stage.ChiselStage
import freechips.rocketchip.diplomacy.LazyModule
import org.chipsalliance.cde.config.Parameters
import top.MinimalConfig
import utility.{ClockGate, XSLog}
import xiangshan._
import xiangshan.backend.exu.{ExeUnit, ExeUnitIO}
import xiangshan.backend.fu.FuType

/** Expose every EXU port. Keep the production latency, control pipes,
  * clock gate and issue queue bindings even in the small component test.
  */
class LabUnit(unit: String)(implicit p: Parameters) extends XSModule {
  require(EnableClockGate && RobSize == 48 && VLEN == 128)
  backendParams.configChecks
  backendParams.allSchdParams.foreach(_.bindBackendParam(backendParams))
  backendParams.allIssueParams.foreach(_.bindBackendParam(backendParams))
  backendParams.allExuParams.zipWithIndex.foreach { case (c,i) =>
    c.bindBackendParam(backendParams)
    c.updateIQWakeUpConfigs(backendParams.iqWakeUpParams)
    c.updateExuIdx(i)
  }
  private val cfg = backendParams.allExuParams.find(_.name == unit).get
  require(cfg.backendParam eq backendParams)
  val io = IO(new ExeUnitIO(cfg))
  val testEnable = IO(Input(Bool()))
  val macType = IO(Output(UInt(FuType.vimac.U.getWidth.W)))
  macType := FuType.vimac.U
  val dut = Module(LazyModule(new ExeUnit(cfg)).module)
  dut.io <> io
  println("LAB_EXU " + unit + " " + cfg.fuConfigs.map(_.name).mkString(",") +
    " vec=" + cfg.wbVecIndex + " v0=" + cfg.wbV0Index + " copies=" + cfg.numCopySrc)
  private val te = ClockGate.genTeSrc
  te.cgen := testEnable
  dontTouch(te)
  XSLog.collect(0.U(64.W),false.B,false.B,false.B)
}

object Emit {
  def main(args: Array[String]): Unit = {
    require(args.length == 2 && Set("VFEX0","VFEX4").contains(args(1)))
    val base = new MinimalConfig(1)
    val core = base(XSTileKey).head
    implicit val p: Parameters = base.alterPartial {
      case XSCoreParamsKey => core
      case utility.LogUtilsOptionsKey => utility.LogUtilsOptions(
        enableDebug=false, enablePerf=false, fpgaPlatform=false)
      case utility.PerfCounterOptionsKey => utility.PerfCounterOptions(
        enablePerfPrint=false, enablePerfDB=false,
        perfLevel=utility.XSPerfLevel.VERBOSE, perfDBHartID=0)
    }
    ChiselStage.emitSystemVerilogFile(new LabUnit(args(1)),
      args=Array("--target-dir",args(0),"--split-verilog"),
      firtoolOpts=Array("-disable-all-randomization","-strip-debug-info","--mlir-disable-threading",
                        "--lowering-options=explicitBitcast,disallowLocalVariables,disallowPortDeclSharing,locationInfoStyle=none"))
  }
}

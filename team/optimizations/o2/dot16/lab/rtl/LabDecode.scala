package team.lab

import chisel3._
import chisel3.util._
import _root_.circt.stage.ChiselStage
import org.chipsalliance.cde.config.Parameters
import top.MinimalConfig
import utility.XSLog
import xiangshan._
import xiangshan.backend.decode.{DecodeUnit, DecodeUnitComp}
import xiangshan.backend.fu.FuType

/** Observe the production decode and complex split BEFORE DecodeStage's
  * remapping of architectural v0 to the dedicated physical register class.
  * No inputs to the data path are derived from a golden decoder.
  */
class LabDecode(implicit p: Parameters) extends XSModule {
  require(RobSize == 48 && VLEN == 128)
  backendParams.configChecks
  backendParams.allSchdParams.foreach(_.bindBackendParam(backendParams))
  backendParams.allIssueParams.foreach(_.bindBackendParam(backendParams))
  backendParams.allExuParams.zipWithIndex.foreach { case (c,i) =>
    c.bindBackendParam(backendParams)
    c.updateIQWakeUpConfigs(backendParams.iqWakeUpParams)
    c.updateExuIdx(i)
  }
  private val front = Module(new DecodeUnit)
  private val split = Module(new DecodeUnitComp)
  val inst = IO(Input(UInt(32.W)))
  val specBits = IO(Input(UInt(8.W)))
  val start = IO(Input(UInt(8.W)))
  val vsOff = IO(Input(Bool()))
  val fetchIllegal = IO(Input(Bool()))
  val validIn = IO(Input(Bool()))
  val allow = IO(Input(Bool()))
  val redirect = IO(Input(Bool()))
  val canTake = IO(Output(Bool()))
  val illegal = IO(Output(Bool()))
  val isComplexOp = IO(Output(Bool()))
  val uops = IO(Output(UInt(8.W)))
  val writes = IO(Output(UInt(8.W)))
  val route = IO(Output(Bool()))
  val tag = IO(Output(UInt(12.W)))
  val part = IO(Output(Bool()))
  val oldDest = IO(Output(Bool()))
  val nout = IO(Output(UInt(8.W)))
  val take = IO(Output(Bool()))
  val bitFields = IO(Output(UInt(32.W)))
  val targetMac = IO(Output(Bool()))
  val op = IO(Output(UInt(12.W)))
  val srcA = IO(Output(UInt(8.W)))
  val srcB = IO(Output(UInt(8.W)))
  val dest = IO(Output(UInt(8.W)))
  val sources = IO(Output(UInt(20.W)))
  val vlSource = IO(Output(Bool()))
  val fullWrite = IO(Output(Bool()))
  val first = IO(Output(Bool()))
  val invalid = IO(Output(Bool()))
  val flush = IO(Output(Bool()))
  val vstartOut = IO(Output(UInt(8.W)))

  front.io.enq.ctrlFlow := 0.U.asTypeOf(front.io.enq.ctrlFlow)
  front.io.enq.ctrlFlow.instr := inst
  front.io.enq.ctrlFlow.exceptionVec(ExceptionNO.illegalInstr) := fetchIllegal
  front.io.enq.vtype.illegal := specBits(7)
  front.io.enq.vtype.vma := specBits(6)
  front.io.enq.vtype.vta := specBits(5)
  front.io.enq.vtype.vsew := specBits(4,3)
  front.io.enq.vtype.vlmul := specBits(2,0)
  front.io.enq.vstart := start
  front.io.csrCtrl := 0.U.asTypeOf(front.io.csrCtrl)
  front.io.fromCSR := 0.U.asTypeOf(front.io.fromCSR)
  front.io.fromCSR.illegalInst.vsIsOff := vsOff
  private val di = front.io.deq.decodedInst
  illegal := di.exceptionVec(ExceptionNO.illegalInstr)
  isComplexOp := front.io.deq.isComplex
  uops := front.io.deq.uopInfo.numOfUop
  writes := front.io.deq.uopInfo.numOfWB
  route := di.fuType === FuType.vimac.U
  tag := di.fuOpType
  part := di.vpu.isWritePartVd
  oldDest := di.vpu.isDependOldVd

  split.io.csrCtrl := 0.U.asTypeOf(split.io.csrCtrl)
  split.io.vtypeBypass := front.io.enq.vtype
  split.io.redirect := redirect
  split.io.in.valid := validIn && isComplexOp
  split.io.in.bits.simpleDecodedInst := di
  split.io.in.bits.uopInfo := front.io.deq.uopInfo
  canTake := split.io.in.ready
  split.io.out.complexDecodedInsts.foreach(_.ready := allow)
  nout := split.io.complexNum
  take := split.io.out.complexDecodedInsts.head.valid
  private val result = split.io.out.complexDecodedInsts.head.bits
  bitFields := result.instr
  targetMac := result.fuType === FuType.vimac.U
  op := result.fuOpType
  srcA := result.lsrc(0)
  srcB := result.lsrc(1)
  dest := result.ldest
  sources := Cat((0 to 4).reverse.map(i => result.srcType(i)))
  vlSource := result.lsrc(4) === Vl_IDX.U
  fullWrite := result.vecWen && !result.rfWen && !result.vpu.isDependOldVd && !result.vpu.isWritePartVd
  first := result.uopIdx === 0.U && result.vpu.vuopIdx === 0.U
  invalid := result.exceptionVec(ExceptionNO.illegalInstr)
  flush := result.flushPipe || result.blockBackward
  vstartOut := result.vpu.vstart
  XSLog.collect(0.U(64.W),false.B,false.B,false.B)
}

object EmitDecode {
  def main(args: Array[String]): Unit = {
    require(args.length == 1)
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
    ChiselStage.emitSystemVerilogFile(new LabDecode(),
      args=Array("--target-dir",args(0),"--split-verilog"),
      firtoolOpts=Array("-disable-all-randomization","-strip-debug-info","--mlir-disable-threading",
                        "--lowering-options=explicitBitcast,disallowLocalVariables,disallowPortDeclSharing,locationInfoStyle=none"))
  }
}

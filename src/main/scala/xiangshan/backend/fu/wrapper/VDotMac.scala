package xiangshan.backend.fu.wrapper

import chisel3._
import chisel3.util._
import yunsuan.vector.mac.VIMac64b

/** The low seven bits ARE the existing signed, non-widening VMUL configuration.
  * Only the two formerly-zero padding bits designate a reduction. These tags
  * live inside the vimac FU, not in the user-visible instruction encoding.
  */
object VDotMac {
  def eight: UInt = "b101100000".U(9.W)
  def sixteen: UInt = "b111100000".U(9.W)
  def extended: Boolean = sys.env.get("VDOT_DOT16") match {
    case None | Some("0") => false
    case Some("1") => true
    case _ => throw new IllegalArgumentException("VDOT_DOT16 must be 0 or 1")
  }
}

/** Read the two-cycle, full-width product register BEFORE the ordinary
  * instruction's narrowing, rounding and saturation logic. No Yunsuan patch,
  * no replicated multiplier, no second write port, no new queue entry.
  */
class VDotMacSlice extends VIMac64b {
  // Chisel's last connection replaces the producer of the existing wire
  // for both standard instructions and reductions, at the same register.
  // Its inputs, fire condition and width predicates are unchanged.
  private val finish = Module(new VDotSegmentAdder)
  finish.a := wallaceOutReg(0)
  finish.b := wallaceOutReg(1)
  finish.pass := Cat(sewS1.is64, sewS1.is64 || sewS1.is32, !sewS1.is8)
  walOut := RegEnable(finish.out,fireS1)
  val fullProducts = IO(Output(UInt(128.W)))
  fullProducts := walOut
}

/** Fold either the low eight lanes or all sixteen into a single signed word.
  * Each signed 16-bit lane is translated to offset binary. For N=2^k lanes
  * the total offset N*2^15 is just the top bit of the 16+k bit result.
  * In eight-of-sixteen mode the eight unused products contribute biased zero.
  * This avoids replicating every lane's sign across the compressor inputs.
  */
class VDotFold(val lanes: Int) extends RawModule {
  require(lanes == 8 || lanes == 16)
  private val width = 16 + log2Ceil(lanes)
  val products = IO(Input(UInt((16*lanes).W)))
  val wide = IO(Input(Bool()))
  val word = IO(Output(UInt(32.W)))

  private val terms = (0 until lanes).map { i =>
    val raw = products(16*i+15, 16*i)
    val x = if (i < 8) raw else Mux(wide, raw, 0.U(16.W))
    Cat(!x(15), x(14,0)).pad(width)
  }

  // All triples in one layer consume only the preceding layer. No carry
  // propagates between columns at that layer. Trim only multiples of 2^width.
  private def compress(xs: Seq[UInt]): Seq[UInt] = {
    if (xs.length <= 2) xs
    else {
      val pairs = xs.grouped(3).flatMap {
        case Seq(a,b,c) =>
          val ab = a ^ b
          val carry = (a & b) | (ab & c)
          Seq(ab ^ c, Cat(carry(width-2,0), false.B))
        case leftovers => leftovers
      }.toSeq
      compress(pairs)
    }
  }
  private val rows = compress(terms)
  private val sum = rows.head +% rows.last
  private val sign = !sum(width-1)
  word := Cat(Fill(33-width,sign),sum(width-2,0))
}

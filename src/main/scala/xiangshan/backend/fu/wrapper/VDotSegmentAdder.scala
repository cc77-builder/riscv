package xiangshan.backend.fu.wrapper

import chisel3._
import chisel3.util._

/** One carry-propagate addition for all 8/16/32/64-bit element widths.
  *
  * Insert a separator bit after every 16 product bits except the top lane.
  * A separator receives (pass, 0). Thus the carry emerging from it is
  * pass & incomingCarry. The separator sum is discarded. A single ordinary
  * unsigned adder now exposes the full carry network to technology mapping.
  */
class VDotSegmentAdder extends RawModule {
  val a = IO(Input(UInt(128.W)))
  val b = IO(Input(UInt(128.W)))
  val pass = IO(Input(UInt(3.W))) // boundaries after 16, 32 and 64 bits
  val out = IO(Output(UInt(128.W)))

  private def insert(x: UInt, enable: UInt): UInt = {
    val fields = (0 until 8).map { i =>
      val block = x(16*i+15,16*i)
      if (i == 7) block
      else Cat(enable(if (i == 3) 2 else if (i % 2 == 1) 1 else 0),block)
    }
    Cat(fields.reverse)
  }
  private val sum = insert(a,pass) +% insert(b,0.U(3.W))
  require(sum.getWidth == 135)
  out := Cat((0 until 8).reverse.map(i => sum(i*17+15,i*17)))
}

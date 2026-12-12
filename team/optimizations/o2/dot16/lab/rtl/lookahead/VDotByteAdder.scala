package yunsuan.vector.alu

import chisel3._
import chisel3.util._

/** Precompute independent group generate/propagate summaries, including seed injection.
  * Codes 0..23 select group width, propagate equation, and the sum reconstruction.
  * There is no run-time option or additional hardware control input.
  */
class VDotByteAdder(mode: Int) extends RawModule {
  val a = IO(Input(UInt(64.W)))
  val b = IO(Input(UInt(64.W)))
  val seed = IO(Input(UInt(8.W)))
  val link = IO(Input(UInt(7.W)))
  val bytes = IO(Output(UInt(64.W)))
  val carries = IO(Output(UInt(8.W)))
  require(mode >= 0 && mode < 24)
  private val width = Seq(8,4,2,1)(mode / 6)
  private val count = 64 / width
  private val inclusive = mode % 6 >= 3
  private val result = mode % 3
  private def low(x: UInt, i: Int): UInt = x(i*width+width-1,i*width)
  private val group = 8/width
  private val through = (0 until count).map { i =>
    if (i == 0) false.B else if (i % group != 0) true.B else link(i/group-1)
  }
  private val start = (0 until count).map(i =>
    if (i % group == 0) seed(i/group) else false.B)
  private val zeroIn = (0 until count).map(i => low(a,i) +& low(b,i))

  // For a group, f(c) = g | (p & c). If the boundary is closed,
  // f is constant and includes that group's own carry-in.
  private val local = (0 until count).map { i =>
    val x = low(a,i)
    val y = low(b,i)
    val p = (if (inclusive) x | y else x ^ y).andR
    val g = zeroIn(i)(width) || (p && !through(i) && start(i))
    (g, p && through(i))
  }

  // Compose 1,2,4,... neighbouring groups. Each round only depends on
  // the preceding round. No generated carry is needed to build a group.
  private val prefix = Iterator.iterate(1)(_ * 2).takeWhile(_ < count).foldLeft(local) {
    (prev,step) => prev.indices.map { i =>
      if (i < step) prev(i)
      else {
        val (hiG,hiP) = prev(i)
        val (loG,loP) = prev(i-step)
        (hiG || (hiP && loG), hiP && loP)
      }
    }
  }
  private val sums = (0 until count).map { i =>
    val c = if (i == 0) start(0) else Mux(through(i),prefix(i-1)._1,start(i))
    val x = low(a,i)
    val y = low(b,i)
    val z = zeroIn(i)(width-1,0)
    if (width == 1) z ^ c
    else if (result == 0) (Cat(x,c) +% Cat(y,c))(width,1)
    else if (result == 1) Mux(c, z +% 1.U, z)
    else Cat((0 until width).reverse.map { j =>
      if (j == 0) z(0) ^ c else z(j) ^ (c && z(j-1,0).andR)
    })
  }
  bytes := Cat(sums.reverse)
  carries := Cat((1 to 8).reverse.map(i => prefix(i*group-1)._1))
}

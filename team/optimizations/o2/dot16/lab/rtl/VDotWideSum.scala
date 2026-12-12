package yunsuan.vector

import chisel3._
import chisel3.util._

/** The single 107-bit *integer* addition after 3:2 compression in VectorFloatFMA.
  * The sum wraps at bit 107. Carries cross every boundary. Only the original
  * format selectors decide which slices of this same sum are observed.
  */
class VDotWideSum extends RawModule {
  val a = IO(Input(UInt(107.W)))
  val b = IO(Input(UInt(107.W)))
  val z = IO(Output(UInt(107.W)))

  // Bits 22,48,80,106 steer the high halves in the various format paths.
  // Start new groups there so those selects need no serial local carry.
  private val points = Seq(0,8,15,22,30,39,48,56,64,72,80,88,97,106,107)
  private val ranges = points.zip(points.tail)
  private val base = ranges.map { case (lo,end) =>
    a(end-1,lo) +& b(end-1,lo)
  }
  private val local = ranges.zip(base).map { case ((lo,end),s) =>
    (s(end-lo), (a(end-1,lo) | b(end-1,lo)).andR)
  }
  private val prefix = Seq(1,2,4,8).foldLeft(local) { (prev,step) =>
    prev.indices.map { i =>
      if (i < step) prev(i)
      else {
        val (g,p) = prev(i)
        val (g0,p0) = prev(i-step)
        (g || (p && g0),p && p0)
      }
    }
  }
  private val values = ranges.indices.map { i =>
    val w = ranges(i)._2 - ranges(i)._1
    val low = base(i)(w-1,0)
    if (i == 0) low
    else Mux(prefix(i-1)._1, low +% 1.U, low)
  }
  z := Cat(values.reverse)
}

package yunsuan.vector.alu

import chisel3._
import chisel3.util._

/** Carry and sum of every byte, including non-final bytes used by fixed point.
  * Each boundary has two functions. It can pass the preceding carry or
  * inject an independent seed, and records the preceding carry in its sum.
  * Nothing here interprets an instruction or changes an element boundary.
  */
class VDotByteAdder extends RawModule {
  val a = IO(Input(UInt(64.W)))
  val b = IO(Input(UInt(64.W)))
  val seed = IO(Input(UInt(8.W)))
  val link = IO(Input(UInt(7.W))) // bit i: byte i and byte i+1 are connected
  val bytes = IO(Output(UInt(64.W)))
  val carries = IO(Output(UInt(8.W)))

  // If passing, the pair is (1,0). Otherwise it is (seed,seed).
  // The bit below byte zero always supplies the initial carry.
  private val pass = Cat(link, false.B)
  private def insert(x: UInt, control: UInt): UInt =
    Cat((0 until 8).reverse.map(i => Cat(x(i*8+7,i*8),control(i))))
  private val sum = insert(a,seed | pass) +& insert(b,seed & ~pass)
  require(sum.getWidth == 73)
  bytes := Cat((0 until 8).reverse.map(i => sum(i*9+8,i*9+1)))
  private val tags = Cat((1 until 8).reverse.map(i => sum(i*9)))
  carries := Cat(sum(72), tags ^ link)
}

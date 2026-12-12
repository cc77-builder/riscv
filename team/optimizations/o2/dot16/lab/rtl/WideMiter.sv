// The exact addition used by VectorFloatFMA. Inputs are arbitrary, even the
// carry row's low bit. The high and low format slices are all observable.
module WideMiter(
  input [106:0] a,
  input [106:0] b,
  output different
);
  wire [106:0] actual;
  wire [106:0] reference = a + b;
  VDotWideSum dut (.a(a), .b(b), .z(actual));
  assign different = (actual != reference);
endmodule

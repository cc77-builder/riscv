// An independent 8-step specification. Arbitrary links include non-RVV patterns.
module ByteMiter(
  input [63:0] a, b,
  input [7:0] seed,
  input [6:0] link,
  output different
);
  wire [7:0] expectedC, actualC;
  wire [63:0] expected, actual;
  VDotByteAdder dut (.a(a), .b(b), .seed(seed), .link(link), .bytes(actual), .carries(actualC));
  genvar i;
  generate
    for (i=0; i<8; i=i+1) begin : byteSum
      wire initialBit;
      if (i == 0)
        assign initialBit = seed[0];
      else
        assign initialBit = link[i-1] ? expectedC[i-1] : seed[i];
      assign { expectedC[i], expected[8*i +: 8] } =
        { 1'b0, a[8*i +: 8] } + { 1'b0, b[8*i +: 8] } + { 8'd0, initialBit };
    end
  endgenerate
  assign different = ({ expected, expectedC } != { actual, actualC });
endmodule

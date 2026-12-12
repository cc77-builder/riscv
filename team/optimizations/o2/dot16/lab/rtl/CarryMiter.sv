// Same 16-bit cell and cut positions as the inherited Yunsuan final adder.
// Prove for all data and ALL 8 enable combinations, including non-SEW masks.
module CarryMiter (
  input [127:0] a, b,
  input [2:0] pass,
  output different
);
  wire [127:0] reference, test;
  wire [8:0] carries;
  assign carries[0] = 1'b0;
  generate
    for (genvar i=0; i<8; i=i+1) begin: g
      wire cin;
      if (i==0) assign cin=1'b0;
      else if (i==4) assign cin=pass[2] & carries[i];
      else if ((i%2)==0) assign cin=pass[1] & carries[i];
      else assign cin=pass[0] & carries[i];
      wire [17:0] bits = {1'b0, a[i*16+:16], cin} + {1'b0, b[i*16+:16], cin};
      assign carries[i+1] = bits[17];
      assign reference[i*16+:16] = bits[16:1];
    end
  endgenerate
  VDotSegmentAdder dut (.a(a), .b(b), .pass(pass), .out(test));
  assign different = |(reference ^ test);
endmodule

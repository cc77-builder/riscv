// One combinational reduction bank for a vector of full products.
// The producer has already selected signed 8/16/32-bit multiplication.
// Mode 0 is the competition operation, independent of the upper lanes.
// Other modes are experiments. No ISA encoding or decode is implied.
//   mode   SEW   products   result (two's complement, upper bits cleared)
//     0      8       8       low 32
//     1      8    VLEN/8     low 32
//     2     16    VLEN/16    low 64
//     3     32    VLEN/32    all 128
module VDotColumns #(
    parameter integer VLEN = 128
) (
    input  wire [2*VLEN-1:0] products,
    input  wire [1:0]        mode,
    output wire [127:0]      value
);
    localparam integer N = VLEN / 32;
    localparam integer L = $clog2(N);
    localparam integer C = 16 + L;
    localparam integer W8 = 18 + L;
    localparam integer W16 = 33 + L;
    localparam integer W32 = 64 + L;

    if (VLEN != 128 && VLEN != 256 && VLEN != 512) begin : unsupported
        initial $fatal(1,"Choose VLEN = 128, 256, or 512");
    end

    // Each 64-bit group contains four 16-bit pieces. The most significant
    // piece of *each product* is signed. Convert just those pieces to offset
    // binary. Fill inactive products with signed zero before this conversion.
    wire narrow = !mode[1];
    wire largest = &mode;
    wire [3:0] flip = {1'b1, narrow, !largest, narrow};
    wire [C-1:0] column [0:3];
    for (genvar j = 0; j < 4; j = j+1) begin : col
        wire [C-1:0] node [1:2*N-1];
        for (genvar i = 0; i < N; i = i+1) begin : leaf
            wire [15:0] limb = products[64*i+16*j +: 16];
            wire [15:0] part = (i >= 2 && mode == 0) ? 16'd0 : limb;
            assign node[N+i] = {{L{1'b0}},part[15]^flip[j],part[14:0]};
        end
        // A level k result is exactly 16+k bits. No carry is discarded.
        for (genvar k = 1; k <= L; k = k+1) begin : level
            for (genvar b = N>>k; b < (N>>(k-1)); b = b+1) begin : pair
                assign node[b] = {{(L-k){1'b0}},
                    ({1'b0,node[2*b][14+k:0]} + {1'b0,node[2*b+1][14+k:0]})};
            end
        end
        assign column[j] = node[1];
    end

    // For SEW=32, even columns have disjoint bit ranges, as do odd ones.
    // For smaller products, sum like-weight columns before the final adder.
    wire [C:0] even = {1'b0,column[0]} + {1'b0,column[2]};
    wire [C:0] odd  = {1'b0,column[1]} + {1'b0,column[3]};
    wire [W32-1:0] left = largest
        ? {16'b0,column[2],{(32-C){1'b0}},column[0]}
        : {{(W32-C-1){1'b0}},even};
    wire [W32-1:0] right = largest
        ? {column[3],{(32-C){1'b0}},column[1],16'b0}
        : narrow ? {{(W32-C-1){1'b0}},odd}
                 : {{(W32-C-17){1'b0}},odd,16'b0};
    wire [W32-1:0] sum = left + right;

    // N is a power of two. The sum of the sign biases is the top bit in
    // the corresponding exact-width sum. Subtract it by complementing it.
    wire [31:0] word = {{(33-W8){~sum[W8-1]}},sum[W8-2:0]};
    wire [63:0] dword = {{(65-W16){~sum[W16-1]}},sum[W16-2:0]};
    wire [127:0] qword = {{(129-W32){~sum[W32-1]}},sum[W32-2:0]};
    assign value = narrow ? {96'b0,word} : largest ? qword : {64'b0,dword};
endmodule

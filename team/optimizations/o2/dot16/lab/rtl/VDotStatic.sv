// Late mode selection. Unsigned and biased signed sums share all low bits.
// The sign count and complemented-sign count are accumulated in parallel.
// No mode bit drives a product input, or appears inside a carry chain.
module DotSum #(parameter integer N=4, W=16)(
    input wire [N*W-1:0] parts,
    output wire [W+$clog2(N)-1:0] total
);
    localparam integer L=$clog2(N);
    wire [W+L-1:0] node [1:2*N-1];
    for (genvar i=0; i<N; i=i+1) begin : leaf
        assign node[N+i]={{L{1'b0}},parts[W*i +: W]};
    end
    for (genvar k=1; k<=L; k=k+1) begin : level
        for (genvar b=N>>k; b<(N>>(k-1)); b=b+1) begin : pair
            assign node[b]={{(L-k){1'b0}},
                ({1'b0,node[2*b][W+k-2:0]}+{1'b0,node[2*b+1][W+k-2:0]})};
        end
    end
    assign total=node[1];
endmodule

module VDotStatic #(parameter integer VLEN=128)(
    input wire [2*VLEN-1:0] products,
    input wire [1:0] mode,
    output wire [127:0] value
);
    localparam integer N=VLEN/32;
    localparam integer L=$clog2(N);
    localparam integer C=16+L;
    localparam integer W8=18+L, W16=33+L, W32=64+L;
    if (VLEN!=128 && VLEN!=256 && VLEN!=512) begin : unsupported
        initial $fatal(1,"Unsupported VLEN");
    end
    wire [C-1:0] u [0:3];
    wire [C-1:0] s [0:3];
    for (genvar j=0; j<4; j=j+1) begin : column
        wire [N*15-1:0] mantissas;
        wire [N-1:0] signs;
        for (genvar i=0; i<N; i=i+1) begin : leaf
            assign mantissas[15*i +: 15]=products[64*i+16*j +: 15];
            assign signs[i]=products[64*i+16*j+15];
        end
        wire [14+L:0] low;
        wire [L:0] ones,zeros;
        DotSum #(N,15) magnitude(mantissas,low);
        DotSum #(N,1) positive(signs,ones);
        DotSum #(N,1) negative(~signs,zeros);
        assign u[j]={1'b0,low}+{ones,15'b0};
        assign s[j]={1'b0,low}+{zeros,15'b0};
    end
    // The competition operation is small, fixed and independent of VLEN.
    wire [127:0] eight;
    for (genvar i=0; i<8; i=i+1) begin : leaf8
        assign eight[16*i +: 16]={~products[16*i+15],products[16*i +: 15]};
    end
    wire [18:0] low8;
    DotSum #(8,16) base(eight,low8);
    wire [31:0] basic={{14{~low8[18]}},low8[17:0]};

    wire [C:0] ss02={1'b0,s[0]}+{1'b0,s[2]};
    wire [C:0] ss13={1'b0,s[1]}+{1'b0,s[3]};
    wire [C:0] uu02={1'b0,u[0]}+{1'b0,u[2]};
    wire [W8-1:0] sum8={1'b0,ss02}+{1'b0,ss13};
    wire [W16-1:0] sum16={16'b0,uu02}+{ss13,16'b0};
    wire [W32-1:0] sum32={16'b0,u[2],{(32-C){1'b0}},u[0]}
                       +{s[3],{(32-C){1'b0}},u[1],16'b0};
    wire [31:0] word={{(33-W8){~sum8[W8-1]}},sum8[W8-2:0]};
    wire [63:0] dword={{(65-W16){~sum16[W16-1]}},sum16[W16-2:0]};
    wire [127:0] qword={{(129-W32){~sum32[W32-1]}},sum32[W32-2:0]};
    assign value=mode==3 ? qword : mode==2 ? {64'b0,dword}
                        : {96'b0,mode==1 ? word : basic};
endmodule

// Direct reference. Each signed product width uses a balanced reduction.
// Let synthesis share any logic it can, including the eight-product subtree.
module Tree #(
    parameter integer VLEN=128, SEW=8, ACTIVE=8
)(
    input wire [2*VLEN-1:0] products,
    output wire [4*SEW-1:0] out
);
    localparam integer W=2*SEW;
    localparam integer N=VLEN/SEW;
    localparam integer L=$clog2(N);
    wire [W+L-1:0] node [1:2*N-1];
    for (genvar i=0; i<N; i=i+1) begin : leaf
        wire [W-1:0] p=(i<ACTIVE) ? products[W*i +: W] : {W{1'b0}};
        assign node[N+i]={{L{1'b0}},~p[W-1],p[W-2:0]};
    end
    for (genvar k=1; k<=L; k=k+1) begin : level
        for (genvar b=N>>k; b<(N>>(k-1)); b=b+1) begin : pair
            assign node[b]={{(L-k){1'b0}},
                ({1'b0,node[2*b][W+k-2:0]}+{1'b0,node[2*b+1][W+k-2:0]})};
        end
    end
    assign out={{(4*SEW-W-L+1){~node[1][W+L-1]}},node[1][W+L-2:0]};
endmodule

module VDotTrees #(parameter integer VLEN=128)(
    input wire [2*VLEN-1:0] products,
    input wire [1:0] mode,
    output wire [127:0] value
);
    wire [31:0] basic, full;
    wire [63:0] halfwords;
    wire [127:0] words;
    Tree #(VLEN,8,8)       d0(products,basic);
    Tree #(VLEN,8,VLEN/8)  d1(products,full);
    Tree #(VLEN,16,VLEN/16) d2(products,halfwords);
    Tree #(VLEN,32,VLEN/32) d3(products,words);
    assign value=mode==3 ? words : mode==2 ? {64'b0,halfwords}
                        : {96'b0,mode==1 ? full : basic};
endmodule

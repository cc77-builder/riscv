/* Standalone two-stage arithmetic boundary. Flush or reset cancels both stages. */
module GroupDot #(parameter FOUR_RESULTS = 1) (
    input wire clock, reset, flush,
    input wire in_valid, in_four, output wire in_ready,
    input wire [127:0] lhs, rhs,
    output wire out_valid, input wire out_ready,
    output reg [127:0] result
);
    reg stage_valid, result_valid;
    wire advance = !result_valid || out_ready;
    assign in_ready = (!stage_valid || advance) && !flush && !reset;
    assign out_valid = result_valid && !flush && !reset;
    reg signed [17:0] sums[0:3];
    genvar g;
    generate for (g=0; g<4; g=g+1) begin : lane
        wire signed [15:0] product[0:3];
        for (genvar k=0; k<4; k=k+1) begin : mul
            wire signed [7:0] a = lhs[(4*g+k)*8 +: 8];
            wire signed [7:0] b = rhs[(4*g+k)*8 +: 8];
            assign product[k] = a*b;
        end
        wire signed [16:0] pair0 = $signed(product[0]) + $signed(product[1]);
        wire signed [16:0] pair1 = $signed(product[2]) + $signed(product[3]);
        always @(posedge clock)
            if (in_ready && in_valid)
                sums[g] <= $signed(pair0) + $signed(pair1);
    end endgenerate

    generate if (FOUR_RESULTS == 1) begin : four
        for (g=0; g<4; g=g+1) begin : write_lane
            always @(posedge clock)
                if (advance && stage_valid)
                    result[32*g +: 32] <= {{14{sums[g][17]}},sums[g]};
        end
    end else begin : single
        wire signed [18:0] pair0 = $signed(sums[0]) + $signed(sums[1]);
        wire signed [18:0] pair1 = $signed(sums[2]) + $signed(sums[3]);
        wire signed [19:0] total = $signed(pair0) + $signed(pair1);
        if (FOUR_RESULTS == 2) begin : selectable
            reg select_four;
            always @(posedge clock)
                if (in_ready && in_valid) select_four <= in_four;
            wire [127:0] four_lanes;
            for (g=0; g<4; g=g+1) begin : pack
                assign four_lanes[32*g +: 32] = {{14{sums[g][17]}},sums[g]};
            end
            always @(posedge clock)
                if (advance && stage_valid)
                    result <= select_four ? four_lanes : {96'd0,{12{total[19]}},total};
        end else begin : scalar_only
            always @(posedge clock)
                if (advance && stage_valid)
                    result <= {96'd0,{12{total[19]}},total};
        end
    end endgenerate

    always @(posedge clock) begin
        if (reset || flush) begin
            stage_valid <= 0;
            result_valid <= 0;
        end else begin
            if (in_ready) stage_valid <= in_valid;
            if (advance) result_valid <= stage_valid;
        end
    end
endmodule

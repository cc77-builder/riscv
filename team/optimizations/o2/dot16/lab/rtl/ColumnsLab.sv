// Standalone two-edge pipeline experiment. The multiplier and the segmented
// adder beneath it are the emitted production-candidate modules, unedited.
// All three reductions observe the same physical multiplier outputs.
module ColumnsLab (
    input  wire          clock,
    input  wire          reset,
    input  wire          fire,
    input  wire [1:0]    mode,
    input  wire [511:0]  a,
    input  wire [511:0]  b,
    input  wire [63:0]   other,
    output reg           valid,
    output reg  [1:0]    result_mode,
    output wire [1023:0] products,
    output wire [127:0]  result128,
    output wire [127:0]  result256,
    output wire [127:0]  result512
);
    reg valid_s1;
    reg [1:0] mode_s1;
    always @(posedge clock) begin
        if (reset) begin
            valid_s1 <= 1'b0;
            valid <= 1'b0;
            mode_s1 <= 0;
            result_mode <= 0;
        end else begin
            valid_s1 <= fire;
            valid <= valid_s1;
            if (fire) mode_s1 <= mode;
            if (valid_s1) result_mode <= mode_s1;
        end
    end
    wire [3:0] src_type = mode[1] ? (mode[0] ? 4'd6 : 4'd5) : 4'd4;
    for (genvar k = 0; k < 8; k = k+1) begin : multiplier
        VDotMacSlice slice(
            .clock(clock), .reset(reset), .io_fire(fire),
            .io_info_uopIdx(other[5:0]), .io_info_vxrm(other[7:6]),
            .io_srcType_0(src_type), .io_srcType_1(src_type),
            .io_vs1(a[64*k+:64]), .io_vs2(b[64*k+:64]), .io_oldVd(other),
            .io_highHalf(1'b0), .io_isMacc(1'b0), .io_isSub(1'b0),
            .io_widen(1'b0), .io_isFixP(1'b0),
            .io_vd(), .io_vxsat(), .fullProducts(products[128*k+:128]));
    end
    VDotColumns #(.VLEN(128)) for128 (products[255:0], result_mode, result128);
    VDotColumns #(.VLEN(256)) for256 (products[511:0], result_mode, result256);
    VDotColumns #(.VLEN(512)) for512 (products, result_mode, result512);

    // Reuse the exact same registered products in the late-select design.
    wire [127:0] late128,late256,late512;
    VDotStatic #(.VLEN(128)) second128 (products[255:0], result_mode, late128);
    VDotStatic #(.VLEN(256)) second256 (products[511:0], result_mode, late256);
    VDotStatic #(.VLEN(512)) second512 (products, result_mode, late512);
    always @(negedge clock)
        if (valid) begin
            assert (result128 == late128);
            assert (result256 == late256);
            assert (result512 == late512);
        end
endmodule

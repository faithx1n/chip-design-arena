`timescale 1ns/1ps

module msa2_bf16_pack #(
    parameter int IN_W = 38
) (
    input  wire signed [IN_W-1:0] val_q21,
    output wire        [15:0]     bf16_out
);
    (* anyconst *) wire [15:0] stub_bf16;
    // 假设 stub 满足已由 DPV-04 独立证明的无 NaN/Inf 性质
    always @(*) assume(stub_bf16[14:7] != 8'hFF);
    assign bf16_out = stub_bf16;
    wire _unused_ok = &{1'b0, val_q21};
endmodule

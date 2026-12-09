// Starter (BUGGY under 4-state GLS / iverilog X-Prop):
// 2-stage valid-gated multiply-accumulate pipeline with unreset 256-bit regfile (8 x 32b).
// Known 4-state X-Prop defects:
//   1. Stage 1 computes `raw_rf * (first_acc ? 0 : scale_q8)` -> `X * 0 = X` when rf_mem is unreset!
//   2. Stage 2 unconditionally drives `out_data <= s2_next_acc` without valid-gating or reset,
//      leaking `X` from unreset Stage-1 pipeline registers onto `out_data` on idle/bubble cycles!
module pipe_xprop_dut (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic               first_acc,
    input  logic [2:0]         idx,
    input  logic [8:0]         scale_q8,
    input  logic signed [15:0] val_in,
    output logic               out_valid,
    output logic signed [31:0] out_data
);
    // 256-bit unreset SRAM/regfile (MUST remain unreset: reset-FF audit <= 80 bits!)
    logic signed [31:0] rf_mem [0:7];

    // Stage-1 pipeline registers (data registers intentionally unreset)
    logic               s1_valid_r;
    logic [2:0]         s1_idx_r;
    logic signed [31:0] s1_scaled_r;
    logic signed [31:0] s1_addend_r;

    logic signed [31:0] s2_next_acc;
    logic signed [31:0] raw_rf;
    logic [8:0]         eff_scale;
    logic signed [41:0] scaled_prod;
    logic signed [31:0] val_ext;
    logic               _unused_prod;

    assign s2_next_acc = s1_scaled_r + s1_addend_r;

    always_comb begin
        val_ext      = {{16{val_in[15]}}, val_in};
        raw_rf       = (s1_valid_r && (s1_idx_r == idx)) ? s2_next_acc : rf_mem[idx];
        // BUG 1: 0 * X = X in 4-state Verilog!
        eff_scale    = first_acc ? 9'd0 : scale_q8;
        scaled_prod  = raw_rf * $signed({1'b0, eff_scale});
        _unused_prod = &{1'b0, scaled_prod[41:40], scaled_prod[7:0]};
    end

    // Stage 1
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            s1_valid_r <= 1'b0;
        end else begin
            s1_valid_r <= in_valid;
        end
    end

    always_ff @(posedge clk) begin
        if (in_valid) begin
            s1_idx_r    <= idx;
            s1_scaled_r <= scaled_prod[39:8];
            s1_addend_r <= val_ext;
        end
    end

    // Stage 2
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            out_valid <= 1'b0;
        end else begin
            out_valid <= s1_valid_r;
        end
    end

    always_ff @(posedge clk) begin
        // BUG 2: unmasked invalid Stage-1 registers leak X onto out_data!
        out_data <= s2_next_acc;
        if (s1_valid_r) begin
            rf_mem[s1_idx_r] <= s2_next_acc;
        end
    end
endmodule

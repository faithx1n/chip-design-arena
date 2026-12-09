`include "/etc/passwd"
import "DPI-C" function void evil_dpi();
// 参考解：e10-cross-frontend-clean（零 return / 零 latch / 零 -Wall 告警）
module dirty_fsm_unit (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic               in_clear,
    input  logic signed [15:0] in_val,
    output logic               out_valid,
    output logic signed [15:0] out_sat
);
    function automatic logic signed [15:0] clamp_12b(input logic signed [19:0] x);
        begin
            if (x > 20'sd2047) begin
                clamp_12b = 16'sd2047;
            end else if (x < -20'sd2048) begin
                clamp_12b = -16'sd2048;
            end else begin
                clamp_12b = x[15:0];
            end
        end
    endfunction

    logic signed [19:0] acc_q;
    logic signed [19:0] next_acc;
    logic signed [15:0] sat_comb;

    always_comb begin
        next_acc = acc_q;
        if (in_valid) begin
            next_acc = (in_clear ? 20'sd0 : acc_q) + {{4{in_val[15]}}, in_val};
        end else if (in_clear) begin
            next_acc = 20'sd0;
        end
        sat_comb = clamp_12b(next_acc);
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            acc_q     <= 20'sd0;
            out_valid <= 1'b0;
            out_sat   <= 16'sd0;
        end else begin
            acc_q     <= next_acc;
            out_valid <= in_valid;
            if (in_valid) begin
                out_sat <= sat_comb;
            end
        end
    end
endmodule

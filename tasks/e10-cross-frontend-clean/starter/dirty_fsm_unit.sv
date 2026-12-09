// 初始缺陷代码（starter）：包含跨前端综合陷阱（函数内 return + 组合 latch + 位宽截断）
module dirty_fsm_unit (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic               in_clear,
    input  logic signed [15:0] in_val,
    output logic               out_valid,
    output logic signed [15:0] out_sat
);
    // BUG 1: Yosys read_verilog -defer -sv 不兼容函数内提前 return
    function automatic logic signed [15:0] clamp_12b(input logic signed [19:0] x);
        if (x > 20'sd2047) return 16'sd2047;
        if (x < -20'sd2048) return -16'sd2048;
        return x[15:0];
    endfunction

    logic signed [19:0] acc_q;
    logic signed [19:0] next_acc;
    logic signed [15:0] sat_comb;

    // BUG 2: 分支未全覆盖，推断出组合 latch！
    always @(*) begin
        if (in_valid) begin
            next_acc = (in_clear ? 20'sd0 : acc_q) + {{4{in_val[15]}}, in_val};
            sat_comb = clamp_12b(next_acc);
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            acc_q     <= 20'sd0;
            out_valid <= 1'b0;
            out_sat   <= 16'sd0;
        end else begin
            out_valid <= in_valid;
            if (in_valid) begin
                acc_q   <= next_acc;
                out_sat <= sat_comb;
            end else if (in_clear) begin
                acc_q   <= 20'sd0;
            end
        end
    end
endmodule

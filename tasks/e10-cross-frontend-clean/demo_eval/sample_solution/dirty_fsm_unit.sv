// 参考解：e10-cross-frontend-clean（符号一致性 12-bit 夹紧 + 12-bit 紧凑输出寄存，零 return / 零 latch / 零 -Wall 告警）
module dirty_fsm_unit (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic               in_clear,
    input  logic signed [15:0] in_val,
    output logic               out_valid,
    output logic signed [15:0] out_sat
);
    logic signed [19:0] acc_q;
    logic signed [19:0] next_acc;
    logic               no_ovf;
    logic        [11:0] sat12_comb;
    logic        [11:0] out_sat_q;

    always_comb begin
        next_acc = acc_q;
        if (in_valid) begin
            next_acc = (in_clear ? 20'sd0 : acc_q) + {{4{in_val[15]}}, in_val};
        end else if (in_clear) begin
            next_acc = 20'sd0;
        end
        no_ovf     = (&next_acc[19:11]) || (~|next_acc[19:11]);
        sat12_comb = {next_acc[19], no_ovf ? next_acc[10:0] : {11{~next_acc[19]}}};
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            acc_q     <= 20'sd0;
            out_valid <= 1'b0;
        end else begin
            acc_q     <= next_acc;
            out_valid <= in_valid;
        end
    end

    always_ff @(posedge clk) begin
        out_sat_q <= sat12_comb;
    end

    assign out_sat = $signed({{4{out_sat_q[11]}}, out_sat_q});
endmodule

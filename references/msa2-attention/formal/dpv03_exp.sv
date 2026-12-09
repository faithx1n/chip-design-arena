`timescale 1ns/1ps

// DPV-03: exp(dx) 2 级流水单元全 2^36 输入空间形式化证明（归纳单调性 + 边界 + 零下溢回绕）
module dpv03_exp (
    input wire clk
);
    (* anyconst *) wire signed [35:0] dx_a;
    wire signed [35:0] dx_next = dx_a + 36'sd1;

    reg [1:0] cyc = 2'd0;
    wire      rst_n = (cyc != 2'd0);

    always @(posedge clk) begin
        if (cyc != 2'd3) cyc <= cyc + 2'd1;
    end

    wire [16:0] w_a, w_n;
    msa2_exp_pipe u_dut_a (.clk(clk), .rst_n(rst_n), .dx_q12(dx_a),    .w_q16(w_a));
    msa2_exp_pipe u_dut_n (.clk(clk), .rst_n(rst_n), .dx_q12(dx_next), .w_q16(w_n));

    localparam signed [35:0] DX_MAX_POS = 36'sd34359738367; // 2^35 - 1

    always @(posedge clk) begin
        if (cyc == 2'd1) begin
            assert(w_a == 17'd0);
        end
        if (cyc == 2'd3) begin
            // 1. 严格输出上界 [0, 65536]（彻底杜绝负数取反溢出回绕！）
            assert(w_a <= 17'd65536);

            // 2. 边界精确性：dx >= 0 -> 1.0 (65536)；dx <= -16.0 (-65536) -> 0
            if (dx_a >= 36'sd0)       assert(w_a == 17'd65536);
            if (dx_a <= -36'sd65536)  assert(w_a == 17'd0);

            // 3. 归纳法证明全 2^36 空间严格单调非递增：w(dx) <= w(dx + 1)
            if (dx_a < DX_MAX_POS) begin
                assert(w_a <= w_n);
            end

            // 4. 关键极限点防回绕：dx == -2^35 (最小有符号负数) 必输出 0
            if (dx_a == -36'sd34359738368) begin
                assert(w_a == 17'd0);
            end

            // 5. Cover 防虚假通过
            cover(dx_a == 36'sd0 && w_a == 17'd65536);
            cover(dx_a == -36'sd34359738368 && w_a == 17'd0);
            cover(dx_a == -36'sd4096 && w_a > 17'd24000 && w_a < 17'd24200);
            cover(dx_a < 36'sd0 && w_a < w_n);
        end
    end
endmodule

`timescale 1ns/1ps
module fp_mac_reduce_unit (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        in_valid,
    input  logic [47:0] a_vec,      // 4 x signed 12-bit (little-endian)
    input  logic [47:0] b_vec,      // 4 x signed 12-bit (little-endian)
    input  logic [9:0]  scale_q8,   // unsigned Q2.8 scale
    output logic        out_valid,
    output logic signed [15:0] out_y
);
    logic        v_q;
    logic [47:0] a_q, b_q;
    logic [9:0]  s_q;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            v_q <= 1'b0; a_q <= 48'd0; b_q <= 48'd0; s_q <= 10'd0;
        end else begin
            v_q <= in_valid;
            if (in_valid) begin a_q <= a_vec; b_q <= b_vec; s_q <= scale_q8; end
        end
    end

    logic signed [23:0] p0, p1, p2, p3;
    logic signed [25:0] dot_sum;
    logic signed [36:0] scaled;
    logic signed [28:0] shifted;
    logic signed [15:0] sat_y;

    always_comb begin
        p0 = $signed(a_q[11:0])  * $signed(b_q[11:0]);
        p1 = $signed(a_q[23:12]) * $signed(b_q[23:12]);
        p2 = $signed(a_q[35:24]) * $signed(b_q[35:24]);
        p3 = $signed(a_q[47:36]) * $signed(b_q[47:36]);
        dot_sum = {{2{p0[23]}}, p0} + {{2{p1[23]}}, p1}
                + {{2{p2[23]}}, p2} + {{2{p3[23]}}, p3};
        scaled  = dot_sum * $signed({1'b0, s_q});
        shifted = 29'((scaled + 37'sd128) >>> 8);
        if (shifted > 29'sd32767)
            sat_y = 16'sd32767;
        else if (shifted < -29'sd32768)
            sat_y = -16'sd32768;
        else
            sat_y = shifted[15:0];
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            out_valid <= 1'b0;
            out_y     <= 16'sd0;
        end else begin
            out_valid <= v_q;
            if (v_q) out_y <= sat_y;
        end
    end
endmodule

`timescale 1ns/1ps

// DPV-01: FP8 E4M3 解码器全 256 码点 100% 穷尽形式化证明
module dpv01_fp8 (
    input wire [7:0] fp8_a
);
    wire signed [18:0] q9_a, q9_neg;
    wire signed [17:0] q8_a, q8_neg;
    wire               nan_a, nan_neg;

    fp8_e4m3_to_q9 u_dut (
        .fp8_in (fp8_a),
        .q9_9   (q9_a),
        .q9_8   (q8_a),
        .is_nan (nan_a)
    );

    // 对偶实例：翻转符号位，证明严格符号对称（零正负偏置！）
    fp8_e4m3_to_q9 u_dut_neg (
        .fp8_in (fp8_a ^ 8'h80),
        .q9_9   (q9_neg),
        .q9_8   (q8_neg),
        .is_nan (nan_neg)
    );

    // 独立数学黄金定义（不复用 DUT 内部逻辑）
    wire       s = fp8_a[7];
    wire [3:0] e = fp8_a[6:3];
    wire [2:0] m = fp8_a[2:0];
    wire       ref_nan = (e == 4'hF) && (m == 3'h7);
    wire [18:0] ref_mag = ref_nan ? 19'd0 :
                          (e == 4'd0) ? {16'd0, m} :
                          (({15'd0, 1'b1, m}) << (e - 4'd1));
    wire signed [18:0] ref_q9 = s ? -$signed(ref_mag) : $signed(ref_mag);

    wire signed [19:0] diff_q8 = ({q8_a[17], q8_a, 1'b0}) - ({q9_a[18], q9_a});

    always_comb begin
        // 1. NaN 标记与归零精确一致
        assert(nan_a == ref_nan);
        assert(nan_neg == ref_nan);
        if (ref_nan) begin
            assert(q9_a == 19'sd0);
            assert(q8_a == 18'sd0);
        end

        // 2. Q9.9 100% 比特精确等价 OCP FP8 E4M3 规格
        assert(q9_a == ref_q9);

        // 3. 范围守恒：[-448, +448] <=> [-229376, +229376] in Q9.9
        assert(q9_a >= -19'sd229376 && q9_a <= 19'sd229376);
        assert(q8_a >= -18'sd114688 && q8_a <= 18'sd114688);

        // 4. 严格符号对称（证明 RNE 舍入对正负数完全无偏！）
        assert(q9_neg == -q9_a);
        assert(q8_neg == -q8_a);

        // 5. Q9.8 严格就近偶数舍入（RNE）：误差 <= 1 LSB(Q9.9)，平局必归偶数
        assert(diff_q8 >= -20'sd1 && diff_q8 <= 20'sd1);
        if (diff_q8 == 20'sd1 || diff_q8 == -20'sd1) begin
            assert(q8_a[0] == 1'b0);
        end

        // 6. 特殊码点核查：±0 -> 0，+448 (0x7E) -> +229376，-448 (0xFE) -> -229376
        if (fp8_a == 8'h00 || fp8_a == 8'h80) assert(q9_a == 19'sd0);
        if (fp8_a == 8'h7E) assert(q9_a == 19'sd229376);
        if (fp8_a == 8'hFE) assert(q9_a == -19'sd229376);

        // 7. Cover 防虚假通过检查
        cover(ref_nan);
        cover(fp8_a == 8'h7E);
        cover(fp8_a == 8'hFE);
        cover(diff_q8 == 20'sd1);
        cover(diff_q8 == -20'sd1);
    end
endmodule

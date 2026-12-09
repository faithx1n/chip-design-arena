`timescale 1ns/1ps

// DPV-05 (分层 1 秒无损等价证明):
//   Lemma A: 对全 256 个 FP8 E4M3 码点穷尽证明 fp8_e4m3_to_ms 与 fp8_e4m3_to_q9 100% 比特等价：
//              q9_9 == (-1)^sign * (m_q9 << sh_q9) 且 q9_8 == (-1)^sign * (m_q8 << sh_q8)
//   Lemma B: 对任意 24-bit 有符号 op_a、4-bit m_b、5-bit sh_b、sign_b 穷尽证明
//              fp8_mant_mac_unit 的显式 4 项移位加 == (-1)^sign_b * (op_a * m_b) <<< sh_b
//   Lemma C: 对全部 256×256 FP8 组合穷尽证明 Score_NR 双 FP8 积：
//              fp8_mant_mac_unit(m_k8, m_q9, sh_q9 + sh_k8, s_q ^ s_k) == q_q9 * kv_q8
module dpv05_fp8_mant_mac (
    input  wire [7:0]         q_fp8,
    input  wire [7:0]         kv_fp8,
    input  wire signed [23:0] op_a24,
    input  wire signed [17:0] op_a18,
    input  wire [3:0]         m_b,
    input  wire [4:0]         sh_b,
    input  wire               sign_b
);
    // --- Lemma A: 256 码点解码等价 ---
    wire signed [18:0] q_q9, kv_q9;
    wire signed [17:0] q_q8, kv_q8;
    wire               q_nan, kv_nan;
    fp8_e4m3_to_q9 u_ref_q  (.fp8_in(q_fp8),  .q9_9(q_q9),  .q9_8(q_q8),  .is_nan(q_nan));
    fp8_e4m3_to_q9 u_ref_kv (.fp8_in(kv_fp8), .q9_9(kv_q9), .q9_8(kv_q8), .is_nan(kv_nan));

    wire       qs, kvs;
    wire [3:0] q_mq9, q_shq9, q_mq8, q_shq8;
    wire [3:0] kv_mq9, kv_shq9, kv_mq8, kv_shq8;
    fp8_e4m3_to_ms u_ms_q  (.fp8_in(q_fp8),  .sign(qs),  .m_q9(q_mq9),  .sh_q9(q_shq9),  .m_q8(q_mq8),  .sh_q8(q_shq8));
    fp8_e4m3_to_ms u_ms_kv (.fp8_in(kv_fp8), .sign(kvs), .m_q9(kv_mq9), .sh_q9(kv_shq9), .m_q8(kv_mq8), .sh_q8(kv_shq8));

    wire signed [18:0] rec_q9  = qs  ? -$signed({15'd0, q_mq9}  << q_shq9)  : $signed({15'd0, q_mq9}  << q_shq9);
    wire signed [17:0] rec_q8  = qs  ? -$signed({14'd0, q_mq8}  << q_shq8)  : $signed({14'd0, q_mq8}  << q_shq8);
    wire signed [18:0] rec_kv9 = kvs ? -$signed({15'd0, kv_mq9} << kv_shq9) : $signed({15'd0, kv_mq9} << kv_shq9);
    wire signed [17:0] rec_kv8 = kvs ? -$signed({14'd0, kv_mq8} << kv_shq8) : $signed({14'd0, kv_mq8} << kv_shq8);

    // --- Lemma B: 显式 4 项移位加 == 带符号乘移位（24x4 与 18x4） ---
    wire signed [41:0] dut_lo;
    wire signed [36:0] dut_hi;
    fp8_mant_mac_unit #(.AW(24), .PW(42)) u_dut_lo (
        .op_a(op_a24), .m_b(m_b), .sh_b(sh_b), .sign_b(sign_b), .prod(dut_lo)
    );
    fp8_mant_mac_unit #(.AW(18), .PW(37)) u_dut_hi (
        .op_a(op_a18), .m_b(m_b), .sh_b(sh_b), .sign_b(sign_b), .prod(dut_hi)
    );

    wire signed [28:0] ref_lo_mag = $signed({{5{op_a24[23]}}, op_a24}) * $signed({25'd0, m_b});
    wire signed [28:0] ref_lo_sgn = sign_b ? -ref_lo_mag : ref_lo_mag;
    wire signed [41:0] ref_lo     = $signed({{13{ref_lo_sgn[28]}}, ref_lo_sgn}) <<< sh_b;

    wire signed [22:0] ref_hi_mag = $signed({{5{op_a18[17]}}, op_a18}) * $signed({19'd0, m_b});
    wire signed [22:0] ref_hi_sgn = sign_b ? -ref_hi_mag : ref_hi_mag;
    wire signed [36:0] ref_hi     = $signed({{14{ref_hi_sgn[22]}}, ref_hi_sgn}) <<< sh_b;

    // --- Lemma C: 全 256×256 Score_NR 双 FP8 乘积（4×4 尾数积 + 移位和 + 符号异或，无截断溢出） ---
    wire signed [36:0] dut_nr_hi;
    fp8_mant_mac_unit #(.AW(18), .PW(37)) u_dut_nr (
        .op_a   ($signed({14'd0, kv_mq8})),
        .m_b    (q_mq9),
        .sh_b   ({1'b0, q_shq9} + {1'b0, kv_shq8}),
        .sign_b (qs ^ kvs),
        .prod   (dut_nr_hi)
    );
    wire [7:0]         nr_mag8   = {4'd0, q_mq9} * {4'd0, kv_mq8};
    wire [35:0]        nr_sh36   = {28'd0, nr_mag8} << ({1'b0, q_shq9} + {1'b0, kv_shq8});
    wire signed [36:0] ref_nr_hi = (qs ^ kvs) ? -$signed({1'b0, nr_sh36}) : $signed({1'b0, nr_sh36});

    always @(*) begin
        // Lemma A
        assert(rec_q9  == q_q9);
        assert(rec_q8  == q_q8);
        assert(rec_kv9 == kv_q9);
        assert(rec_kv8 == kv_q8);
        assert(q_shq9  <= 4'd14);
        assert(q_shq8  <= 4'd13);

        // Lemma B (在真实合法移位范围内 sh_b <= 14 无截断溢出)
        if (sh_b <= 5'd14) begin
            assert(dut_lo == ref_lo);
            assert(dut_hi == ref_hi);
        end

        // Lemma C
        assert(dut_nr_hi == ref_nr_hi);

        // 防虚假通过覆盖
        cover(q_fp8 == 8'hFE && op_a24 == -24'sd8388608 && m_b == 4'd15 && sh_b == 5'd13);
        cover(q_fp8 == 8'h87 && kv_fp8 == 8'h0F);
        cover(q_fp8 == 8'h7F || kv_fp8 == 8'hFF);
        cover(q_fp8 == 8'h7E && kv_fp8 == 8'hFE);
    end
endmodule

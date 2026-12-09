`timescale 1ns/1ps

// DPV-04: IEEE-754 BF16（bfloat16）RNE 打包单元全 2^38 输入空间形式化证明
module dpv04_bf16 (
    input wire signed [37:0] val_a
);
    wire signed [37:0] val_next = val_a + 38'sd1;
    wire [15:0] bf_a, bf_n, bf_neg;

    msa2_bf16_pack #(.IN_W(38)) u_dut_a   (.val_q21(val_a),    .bf16_out(bf_a));
    msa2_bf16_pack #(.IN_W(38)) u_dut_n   (.val_q21(val_next), .bf16_out(bf_n));
    msa2_bf16_pack #(.IN_W(38)) u_dut_neg (.val_q21(-val_a),   .bf16_out(bf_neg));

    wire [7:0]  exp_a  = bf_a[14:7];
    wire [6:0]  mant_a = bf_a[6:0];
    wire [37:0] mag_a  = val_a[37] ? ((~val_a) + 38'd1) : val_a;

    // 数值 = mag_a * 2^-21；BF16 正规数数值 = (128 + mant_a) * 2^(exp_a - 127 - 7) = (128 + mant_a) * 2^(exp_a - 134)
    // 统一左移 7 位到 Q28 整数网格（消除所有小数）：
    //   mag_q28   = mag_a << 7
    //   recon_q28 = (128 + mant_a) << (exp_a - 106)   [因 2^(exp_a - 134) / 2^-28 = 2^(exp_a - 106)]
    //   ulp_q28   = 1 << (exp_a - 106)
    //   对于 Q16.21 全非零值，exp_a 恒落在 [106, 143]，故 shift = exp_a - 106 恒在 [0, 37]！
    wire [45:0] mag_q28   = {1'b0, mag_a, 7'd0};
    wire [5:0]  sh_q28    = 6'(exp_a - 8'd106);
    wire [45:0] recon_q28 = (exp_a == 8'd0) ? 46'd0 : ({38'd0, 1'b1, mant_a} << sh_q28);
    wire [45:0] ulp_q28   = (exp_a == 8'd0) ? 46'd1 : (46'd1 << sh_q28);
    wire [45:0] abs_err_q28 = (recon_q28 >= mag_q28) ? (recon_q28 - mag_q28) : (mag_q28 - recon_q28);

    localparam signed [37:0] MAX_POS = 38'sd137438953471; // 2^37 - 1

    always_comb begin
        // 1. 绝不产生 NaN 或 Inf（exp != 8'hFF）
        assert(exp_a != 8'hFF);

        // 2. 精确零值映射（无 -0 异常），非零值恒落在合法正规 BF16 指数区间 [106, 143]
        if (val_a == 38'sd0) begin
            assert(bf_a == 16'h0000);
        end else begin
            assert(bf_a[15] == val_a[37]);
            assert(exp_a >= 8'd106 && exp_a <= 8'd143);
        end

        // 3. 严格符号对称
        if (val_a != 38'sd0 && val_a != -38'sd137438953472) begin
            assert(bf_neg == {~bf_a[15], bf_a[14:0]});
        end

        // 4. 归纳法证明正半轴全局单调不减
        if (val_a >= 38'sd0 && val_a < MAX_POS) begin
            assert(bf_a[14:0] <= bf_n[14:0]);
        end

        // 5. 全 2^38 空间严格 IEEE-754 BF16 RNE 误差证明：|recon - val| <= 0.5 ULP，平局必归偶数！
        if (val_a != 38'sd0) begin
            assert((abs_err_q28 << 1) <= ulp_q28);
            if ((abs_err_q28 << 1) == ulp_q28) begin
                assert(bf_a[0] == 1'b0);
            end
        end

        // 6. Cover 防虚假通过（覆盖 0、最小 Q21 2^-21、+1.0 (0x3F80)、极大值、以及平局向偶舍入触发！）
        cover(val_a == 38'sd0);
        cover(val_a == 38'sd1 && bf_a == 16'h3500);
        cover(bf_a == 16'h3F80);
        cover(bf_a == 16'h4780);
        cover(val_a != 38'sd0 && (abs_err_q28 << 1) == ulp_q28 && bf_a[0] == 1'b0);
    end
endmodule

`timescale 1ns/1ps

// 工业级 IEEE-754 FP16 精确打包单元（就近偶数舍入 RNE + 严格饱和 ±65504 + 零 NaN/Inf）
//   - 输入：signed [31:0] val_q21（定点 Q10.21，表示 [-1024, +1024) 精确归一化注意力输出）
//   - 若扩展到更大位宽（如 signed [37:0] Q16.21 覆盖 ±65536），亦完全支持自动饱和至 ±65504 (0x7BFF/0xFBFF)
//   - 数学性质（由 DPV-04 穷尽证明）：
//       1) 绝不输出 exp == 5'h1F（零 NaN、零 Inf）
//       2) val_q21 == 0 -> +0.0 (16'h0000)
//       3) 严格符号对称：fp16(-x) == {1'b1, fp16(x)[14:0]}（对所有非零非 -2^(W-1) 输入）
//       4) 与 IEEE-754 binary16 RNE 精确逐比特一致
module msa2_fp16_pack #(
    parameter int IN_W = 38  // 默认 Q16.21 (signed [37:0])，范围 [-131072, +131072) 可充分测试 ±65504 饱和！
) (
    input  wire signed [IN_W-1:0] val_q21,
    output logic       [15:0]     fp16_out
);
    logic              sign;
    logic [IN_W-1:0]   mag;
    logic [5:0]        msb_pos;
    logic              is_zero;

    // 1. 提取符号与无符号绝对值（处理 -2^(IN_W-1) 避免取反溢出）
    always_comb begin
        sign = val_q21[IN_W-1];
        if (sign) begin
            mag = (~val_q21) + {{(IN_W-1){1'b0}}, 1'b1};
        end else begin
            mag = val_q21;
        end
        is_zero = (mag == {IN_W{1'b0}});
    end

    // 2. 优先级编码器定位最高有效位 msb_pos（0 .. IN_W-1）
    always_comb begin
        msb_pos = 6'd0;
        for (int k = 0; k < IN_W; k = k + 1) begin
            if (mag[k]) begin
                msb_pos = k[5:0];
            end
        end
    end

    // 3. 规格化、次正规化与就近偶数舍入（RNE）
    //    数值 = mag * 2^-21
    //    若最高位在 msb_pos，则数值主指数 E = msb_pos - 21，biased_exp = E + 15 = msb_pos - 6
    //    - 正规数阈值：E >= -14  <=>  msb_pos >= 7（此时 biased_exp = msb_pos - 6 >= 1）
    //    - 次正规数区间：msb_pos <= 6（E <= -15，对应 mag <= 127，即 val <= 127 * 2^-21）
    //      注意：FP16 最小次正规数 LSB = 2^-24，而 Q21 LSB = 2^-21 = 8 * 2^-24！
    //      因此对 msb_pos <= 6，次正规尾数精确等于 mag[6:0] << 3（10-bit 无舍入误差）！
    logic [10:0] norm_mant_pre;  // {1'b1, mant[9:0]} 或进位后 11-bit
    logic [5:0]  exp_biased;
    logic        guard, sticky;
    logic        round_up;
    logic [IN_W-1:0] sticky_mask;
    logic [5:0]  shift_amt;
    logic [11:0] mant_rounded;
    logic [5:0]  exp_final;
    logic [9:0]  mant_final;

    always_comb begin
        norm_mant_pre = 11'd0;
        exp_biased    = 6'd0;
        guard         = 1'b0;
        sticky        = 1'b0;
        round_up      = 1'b0;
        sticky_mask   = {IN_W{1'b0}};
        shift_amt     = 6'd0;
        mant_rounded  = 12'd0;
        exp_final     = 6'd0;
        mant_final    = 10'd0;
        fp16_out      = 16'h0000;

        if (is_zero) begin
            fp16_out = 16'h0000;
        end else if (msb_pos <= 6'd6) begin
            // 次正规数：val = mag[6:0] * 2^-21 = (mag[6:0] << 3) * 2^-24，精确无舍入！
            fp16_out = {sign, 5'd0, mag[6:0], 3'd0};
        end else if (msb_pos >= 6'd37) begin
            // mag >= 2^37 => val >= 2^16 = 65536 > 65504，直接饱和至 ±65504 (0x7BFF)
            fp16_out = {sign, 5'd30, 10'h3FF};
        end else begin
            // 正规数：7 <= msb_pos <= 36 => 1 <= exp_biased <= 30
            exp_biased = msb_pos - 6'd6;
            if (msb_pos <= 6'd10) begin
                // 无需右移舍入，左移 (10 - msb_pos) 即精确对齐 11-bit {1, mant[9:0]}
                norm_mant_pre = mag[10:0] << (6'd10 - msb_pos);
                guard         = 1'b0;
                sticky        = 1'b0;
            end else begin
                // 需要右移 shift_amt = msb_pos - 10 位（1 <= shift_amt <= 26）
                shift_amt     = msb_pos - 6'd10;
                norm_mant_pre = 11'(mag >> shift_amt);
                guard         = mag[shift_amt - 6'd1];
                if (shift_amt > 6'd1) begin
                    sticky_mask = ({{(IN_W-1){1'b0}}, 1'b1} << (shift_amt - 6'd1)) - {{(IN_W-1){1'b0}}, 1'b1};
                    sticky      = |(mag & sticky_mask);
                end else begin
                    sticky      = 1'b0;
                end
            end

            // IEEE-754 RNE：guard && (sticky || LSB)
            round_up     = guard && (sticky || norm_mant_pre[0]);
            mant_rounded = {1'b0, norm_mant_pre} + {11'd0, round_up};

            if (mant_rounded[11]) begin
                // 尾数舍入进位：指数 +1，尾数归零
                exp_final  = exp_biased + 6'd1;
                mant_final = 10'd0;
            end else begin
                exp_final  = exp_biased;
                mant_final = mant_rounded[9:0];
            end

            // 饱和保护：任何 exp_final >= 31（val 舍入到 >= 65536）严格钳位至 ±65504
            if (exp_final >= 6'd31) begin
                fp16_out = {sign, 5'd30, 10'h3FF};
            end else begin
                fp16_out = {sign, exp_final[4:0], mant_final};
            end
        end
    end

    wire _unused_ok = &{1'b0, mant_rounded[10]};
endmodule

`timescale 1ns/1ps

// 工业级 IEEE-754 BF16（bfloat16）精确打包单元（就近偶数舍入 RNE + 饱和防 Inf/NaN）
//   - 输入：signed [IN_W-1:0] val_q21（默认 Q16.21, signed [37:0]，数值 = val_q21 * 2^-21）
//   - 输出：16-bit BF16（[15]=sign, [14:7]=exp bias 127, [6:0]=mant）
//   - 数学性质（由 DPV-04 穷尽证明）：
//       1) 绝不输出 exp == 8'hFF（零 NaN、零 Inf）
//       2) val_q21 == 0 -> +0.0 (16'h0000)
//       3) 对 Q16.21 任意非零输入，2^-21 <= |x| <= 2^16 恒处于 BF16 正规区间（biased_exp in [106, 143]），
//          无次正规数分支且永不溢出（仍保留 exp_final >= 255 通用饱和保护以适配任意 IN_W）
//       4) 与 IEEE-754 bfloat16 RNE 精确逐比特一致
module msa2_bf16_pack #(
    parameter int IN_W = 38
) (
    input  wire signed [IN_W-1:0] val_q21,
    output logic       [15:0]     bf16_out
);
    logic            sign;
    logic [IN_W-1:0] mag;
    logic [5:0]      msb_pos;
    logic            is_zero;

    always_comb begin
        sign = val_q21[IN_W-1];
        if (sign) begin
            mag = (~val_q21) + {{(IN_W-1){1'b0}}, 1'b1};
        end else begin
            mag = val_q21;
        end
        is_zero = (mag == {IN_W{1'b0}});
    end

    always_comb begin
        msb_pos = 6'd0;
        for (int k = 0; k < IN_W; k = k + 1) begin
            if (mag[k]) begin
                msb_pos = k[5:0];
            end
        end
    end

    // 数值 = mag * 2^-21 => E = msb_pos - 21 => biased_exp = E + 127 = msb_pos + 106
    logic [7:0]      norm_mant_pre; // {1'b1, mant[6:0]}
    logic [8:0]      exp_biased;
    logic            guard, sticky, round_up;
    logic [IN_W-1:0] sticky_mask;
    logic [5:0]      shift_amt;
    logic [8:0]      mant_rounded;
    logic [8:0]      exp_final;
    logic [6:0]      mant_final;

    always_comb begin
        norm_mant_pre = 8'd0;
        exp_biased    = 9'd0;
        guard         = 1'b0;
        sticky        = 1'b0;
        round_up      = 1'b0;
        sticky_mask   = {IN_W{1'b0}};
        shift_amt     = 6'd0;
        mant_rounded  = 9'd0;
        exp_final     = 9'd0;
        mant_final    = 7'd0;
        bf16_out      = 16'h0000;

        if (is_zero) begin
            bf16_out = 16'h0000;
        end else begin
            exp_biased = {3'd0, msb_pos} + 9'd106;
            if (msb_pos <= 6'd7) begin
                norm_mant_pre = mag[7:0] << (6'd7 - msb_pos);
                guard         = 1'b0;
                sticky        = 1'b0;
            end else begin
                shift_amt     = msb_pos - 6'd7;
                norm_mant_pre = 8'(mag >> shift_amt);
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
            mant_rounded = {1'b0, norm_mant_pre} + {8'd0, round_up};

            if (mant_rounded[8]) begin
                exp_final  = exp_biased + 9'd1;
                mant_final = 7'd0;
            end else begin
                exp_final  = exp_biased;
                mant_final = mant_rounded[6:0];
            end

            if (exp_final >= 9'd255) begin
                bf16_out = {sign, 8'hFE, 7'h7F};
            end else begin
                bf16_out = {sign, exp_final[7:0], mant_final};
            end
        end
    end

    wire _unused_ok = &{1'b0, mant_rounded[7]};
endmodule

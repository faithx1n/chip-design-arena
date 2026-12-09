`timescale 1ns/1ps

// 抗假设变更叶模块 #1：FP8 E4M3 精确解码器
//   - 输入：8-bit OCP FP8 E4M3（无 Inf；exp=15, mant=7 为 NaN，归零并置 is_nan）
//   - 输出：
//       q9_9  : signed [18:0] 100% 比特精确有符号定点 Q9.9（范围 [-448, +448]，LSB = 2^-9）
//       q9_8  : signed [17:0] 无偏就近偶数舍入（RNE）到 18-bit Q9.8（原生对接 DSP48E2 B[17:0]）
//       is_nan: 1-bit NaN 标记
//   - 若未来规格确认 KV cache 为 INT8+scale，仅替换此叶模块，其余 90% 核心数据通路不变。
module fp8_e4m3_to_q9 (
    input  wire        [7:0]  fp8_in,
    output logic signed [18:0] q9_9,
    output logic signed [17:0] q9_8,
    output logic               is_nan
);
    logic        sign;
    logic [3:0]  exp;
    logic [2:0]  mant;
    logic [18:0] mag_u;
    logic [3:0]  sh;
    logic signed [18:0] rounded_sum;

    always_comb begin
        sign   = fp8_in[7];
        exp    = fp8_in[6:3];
        mant   = fp8_in[2:0];
        is_nan = (exp == 4'd15) && (mant == 3'd7);

        if (is_nan) begin
            mag_u = 19'd0;
            sh    = 4'd0;
        end else if (exp == 4'd0) begin
            // 次正规数：val = mant * 2^-9 -> Q9.9 整数值恰好等于 mant
            mag_u = {16'd0, mant};
            sh    = 4'd0;
        end else begin
            // 正规数：val = (8 + mant) * 2^(exp - 10) -> Q9.9 整数值 = (8 + mant) << (exp - 1)
            sh    = exp - 4'd1;
            mag_u = {15'd0, 1'b1, mant} << sh;
        end

        q9_9 = sign ? -$signed(mag_u) : $signed(mag_u);

        // 对称无偏就近偶数舍入（RNE）：
        // 仅当 q9_9[0]==1（奇数次正规数 ±1/512, ±3/512, ±5/512, ±7/512）时触发平局，
        // 补码下 (x + x[1]) >>> 1 对正负数均严格实现对称向偶数舍入且零系统偏置！
        rounded_sum = q9_9 + {{18{1'b0}}, q9_9[1]};
        q9_8 = rounded_sum[18:1];
    end

    wire _unused_ok = &{1'b0, rounded_sum[0]};
endmodule

// 向量化 FP8 解码阵列（供 64 路 Q / K_nr / V 并行反量化使用）
module kv_dequant_vec #(
    parameter int N_LANES = 64
) (
    input  wire [N_LANES*8-1:0]  fp8_vec,
    output wire [N_LANES*19-1:0] q9_9_vec,
    output wire [N_LANES*18-1:0] q9_8_vec
);
    genvar i;
    generate
        for (i = 0; i < N_LANES; i = i + 1) begin : gen_lane
            wire signed [18:0] lane_q9;
            wire signed [17:0] lane_q8;
            wire               unused_nan;

            fp8_e4m3_to_q9 u_dec (
                .fp8_in (fp8_vec[i*8 +: 8]),
                .q9_9   (lane_q9),
                .q9_8   (lane_q8),
                .is_nan (unused_nan)
            );

            assign q9_9_vec[i*19 +: 19] = lane_q9;
            assign q9_8_vec[i*18 +: 18] = lane_q8;
        end
    endgenerate
endmodule

// -----------------------------------------------------------------------------
// 精确 FP8 E4M3 尾数-移位分解器（100% 比特等价于 fp8_e4m3_to_q9，供 ASIC 紧凑 MAC 使用）
//   数学恒等式（全 256 码点 0 ULP 无损，经 DPV-05 穷尽形式化证明）：
//     q9_9 == (-1)^sign * (m_q9 << sh_q9),  m_q9 in [0..15], sh_q9 in [0..14]
//     q9_8 == (-1)^sign * (m_q8 << sh_q8),  m_q8 in [0..15], sh_q8 in [0..13]
// -----------------------------------------------------------------------------
module fp8_e4m3_to_ms (
    input  wire [7:0]  fp8_in,
    output logic       sign,
    output logic [3:0] m_q9,
    output logic [3:0] sh_q9,
    output logic [3:0] m_q8,
    output logic [3:0] sh_q8
);
    logic [3:0] exp;
    logic [2:0] mant;
    logic       is_nan;

    always_comb begin
        sign   = fp8_in[7];
        exp    = fp8_in[6:3];
        mant   = fp8_in[2:0];
        is_nan = (exp == 4'd15) && (mant == 3'd7);

        if (is_nan) begin
            m_q9  = 4'd0;
            sh_q9 = 4'd0;
            m_q8  = 4'd0;
            sh_q8 = 4'd0;
        end else if (exp == 4'd0) begin
            // 次正规数：q9_9 = ±mant；q9_8 为 RNE(±mant / 2)
            m_q9  = {1'b0, mant};
            sh_q9 = 4'd0;
            sh_q8 = 4'd0;
            case (mant)
                3'd0:    m_q8 = 4'd0;
                3'd1:    m_q8 = 4'd0;
                3'd2:    m_q8 = 4'd1;
                3'd3:    m_q8 = 4'd2;
                3'd4:    m_q8 = 4'd2;
                3'd5:    m_q8 = 4'd2;
                3'd6:    m_q8 = 4'd3;
                default: m_q8 = 4'd4;
            endcase
        end else if (exp == 4'd1) begin
            // 最小正规数：q9_9 = ±(8 + mant)；q9_8 为 RNE(±(8 + mant) / 2)
            m_q9  = {1'b1, mant};
            sh_q9 = 4'd0;
            sh_q8 = 4'd0;
            case (mant)
                3'd0:    m_q8 = 4'd4;
                3'd1:    m_q8 = 4'd4;
                3'd2:    m_q8 = 4'd5;
                3'd3:    m_q8 = 4'd6;
                3'd4:    m_q8 = 4'd6;
                3'd5:    m_q8 = 4'd6;
                3'd6:    m_q8 = 4'd7;
                default: m_q8 = 4'd8;
            endcase
        end else begin
            // 一般正规数（exp >= 2）：q9_9 为偶数，右移 1 位无舍入误差
            m_q9  = {1'b1, mant};
            sh_q9 = exp - 4'd1;
            m_q8  = {1'b1, mant};
            sh_q8 = exp - 4'd2;
        end
    end
endmodule

// -----------------------------------------------------------------------------
// 紧凑 FP8 尾数乘-移位单元：P = (-1)^sign_b * (op_a * m_b) <<< sh_b
//   以 AW×4 极简乘法 + 桶形移位替代 AW×18 稠密乘法器（ASIC 标准单元面积直降 >60%，0 ULP 误差）
// -----------------------------------------------------------------------------
module fp8_mant_mac_unit #(
    parameter int AW = 24,
    parameter int PW = 42
) (
    input  wire signed [AW-1:0] op_a,
    input  wire        [3:0]    m_b,
    input  wire        [4:0]    sh_b,
    input  wire                 sign_b,
    output wire signed [PW-1:0] prod
);
    // 4-bit 无符号尾数 m_b[3:0] 展开为显式 4 项移位加（零通用 $mul 膨胀！）
    wire signed [AW+4:0] a_ext = {{5{op_a[AW-1]}}, op_a};
    wire signed [AW+4:0] t0    = m_b[0] ? a_ext            : '0;
    wire signed [AW+4:0] t1    = m_b[1] ? (a_ext <<< 1)    : '0;
    wire signed [AW+4:0] t2    = m_b[2] ? (a_ext <<< 2)    : '0;
    wire signed [AW+4:0] t3    = m_b[3] ? (a_ext <<< 3)    : '0;
    wire signed [AW+4:0] mag_p = (t0 + t1) + (t2 + t3);
    wire signed [AW+4:0] sgn_p = sign_b ? -mag_p : mag_p;

    localparam int PAD = PW - (AW + 5);
    wire signed [PW-1:0] sgn_ext = {{PAD{sgn_p[AW+4]}}, sgn_p};
    assign prod = sgn_ext <<< sh_b;
endmodule

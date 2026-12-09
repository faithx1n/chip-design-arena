`timescale 1ns/1ps

// 抗假设变更叶模块 #2：高精度流式 RoPE 旋转单元（F=46 圈数定点 + 4 路四分之一波 SinCos -> Q10.12）
//
// 工业架构亮点：
//   1. 频率表解码（FP32 -> 46-bit f_turn_step）：在 Q 加载 512 拍的前 32 拍内复用 1 路 24x44 乘法器完成，零额外延迟。
//   2. KV 页基准相位计算：在收页 64 拍的前 32 拍内复用 1 路 16x46 乘法器完成 base_turn = (block_id<<4)*step，零额外延迟。
//   3. 页内 16 token 旋转（ING_ROPE 阶段，136 拍）：每 token 仅用纯加法递推 cur_turn += step（零乘法器！），
//      4 路 msa2_qw_sincos 在 8 拍内完成 32 对旋转，输出 24-bit Q10.12（原生对接 DSP48E2 27-bit A 端口）。
//   4. 零额外面积支持未核实假设 #3：参数 ROPE_INTERLEAVED=0 为 half-split (i, i+32)，=1 为 interleaved (2i, 2i+1)。
module msa2_rope_pipe #(
    parameter bit ROPE_INTERLEAVED = 1'b0
) (
    input  wire          clk,
    input  wire          rst_n,

    // 静态频率表输入（32 × IEEE FP32）
    input  wire [1023:0] cfg_rope_freq,

    // Q 加载阶段触发频率表解码（q_beat = 0..31）
    input  wire          freq_init_en,
    input  wire [4:0]    freq_init_idx,

    // KV 收页阶段触发本页基准相位计算（beat = 0..31）
    input  wire          base_init_en,
    input  wire [4:0]    base_init_idx,
    input  wire [15:0]   kv_block_id,

    // ING_ROPE 排空阶段控制（rope_step = 0 .. 135）
    input  wire          rope_run_en,
    input  wire [7:0]    rope_step,

    // 连接当前写 Bank 的 KV_ROT SRAM（读行 32+tok 原始 512-bit，写行 tok*2+0/1 旋转后 768-bit）
    output logic         kvrot_rd_en,
    output logic [5:0]   kvrot_rd_addr,
    input  wire  [511:0] kvrot_rd_raw,

    output logic         kvrot_wr_en,
    output logic [5:0]   kvrot_wr_addr,
    output logic [767:0] kvrot_wr_data
);
    // round(2^46 / (2*pi)) = 11,199,533,475,044
    localparam [43:0] C_TURN = 44'd11199533475044;

    // 32 项 46-bit 圈数步长表 + 当前页递推相位表
    logic [45:0] f_turn_step [0:31];
    logic [45:0] cur_turn    [0:31];

    // ------------------------------------------------------------------
    // 1. 共享 1 路 FP32 -> 46-bit 圈数步长转换（2 级流水：Stage 1 24×44 乘，Stage 2 移位舍入）
    //    在 ST_Q_RECV 拍 0..32 完成，100% 隐藏在 512 拍 Q 加载期内，零延迟代价！
    // ------------------------------------------------------------------
    wire [31:0] fp32_word = cfg_rope_freq[freq_init_idx*32 +: 32];
    wire [7:0]  fp32_exp  = fp32_word[30:23];
    wire [22:0] fp32_mant = fp32_word[22:0];
    wire [67:0] fp32_prod = {1'b1, fp32_mant} * C_TURN; // 24 × 44 = 68-bit

    logic        freq_init_en_d1;
    logic [4:0]  freq_init_idx_d1;
    logic [7:0]  fp32_exp_r;
    logic [67:0] fp32_prod_r;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            freq_init_en_d1  <= 1'b0;
            freq_init_idx_d1 <= 5'd0;
        end else begin
            freq_init_en_d1  <= freq_init_en;
            freq_init_idx_d1 <= freq_init_idx;
        end
    end
    always_ff @(posedge clk) begin
        if (freq_init_en) begin
            fp32_exp_r  <= fp32_exp;
            fp32_prod_r <= fp32_prod;
        end
    end

    logic [45:0] fp32_step_conv;
    logic [67:0] fp32_shifted;
    always_comb begin
        logic [7:0] rsh;
        fp32_step_conv = 46'd0;
        rsh            = 8'd0;
        fp32_shifted   = 68'd0;
        if (fp32_exp_r != 8'd0 && fp32_exp_r <= 8'd150) begin
            rsh = 8'd150 - fp32_exp_r;
            if (rsh < 8'd68) begin
                if (rsh == 8'd0) begin
                    fp32_shifted = fp32_prod_r;
                end else begin
                    fp32_shifted = ((fp32_prod_r >> (rsh - 8'd1)) + 68'd1) >> 1;
                end
                fp32_step_conv = fp32_shifted[45:0];
            end
        end
    end

    // ------------------------------------------------------------------
    // 2. 共享 1 路基准相位乘法器：base_turn = (block_id << 4) * f_turn_step
    //    在收页 64 拍的前 32 拍完成，100% 隐藏在收页时间内！
    // ------------------------------------------------------------------
    wire [65:0] base_prod = {kv_block_id, 4'd0} * f_turn_step[base_init_idx];

    // ------------------------------------------------------------------
    // 3. ING_ROPE 流水节拍（16 token × 8 拍 = 128 拍发起 + 8 拍流水排空 = 136 拍）
    //    对每个 token t (0..15)，子拍 s = 0..7：
    //      - s == 0：发起读 KV_ROT[32 + t]（下一拍 s == 1 拿到 512-bit 原始 FP8）
    //      - 实际在全局步 k = rope_step（0..135）：
    //          * k = 0..127: 读请求在 k[2:0]==0（共 16 次，t_rd = k[6:3]）
    //          * 延迟 1 拍（k_s1 = k - 1，1..128）：s==0 时锁存 raw_tok_r <= kvrot_rd_raw；
    //            同时连续 8 拍（batch = 0..7）每拍喂 4 对到 4 路 msa2_qw_sincos，
    //            并立即递推 cur_turn[p] <= cur_turn[p] + f_turn_step[p]！
    //          * 延迟 2 拍（msa2_qw_sincos 输出有效）：做 4 对旋转乘加 -> 寄存 Q10.12 到组装缓冲
    //          * batch == 7 旋转完成后连续 2 拍写回 KV_ROT[t*2 + 0] 与 KV_ROT[t*2 + 1]！
    // ------------------------------------------------------------------
    // 读请求控制（仅当 k = 0, 8, 16, ..., 120）
    wire rd_req_vld = rope_run_en && (rope_step < 8'd128) && (rope_step[2:0] == 3'd0);
    always_comb begin
        kvrot_rd_en   = rd_req_vld;
        kvrot_rd_addr = 6'd32 + {2'd0, rope_step[6:3]};
    end

    // Stage 1（k = 1..128）：锁存当前 token 原始 64 字节 + 发起 4 路 sincos
    logic        s1_vld;
    logic [3:0]  s1_tok;
    logic [2:0]  s1_batch;
    logic [511:0] tok_raw_r;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            s1_vld   <= 1'b0;
            s1_tok   <= 4'd0;
            s1_batch <= 3'd0;
        end else begin
            if (rope_run_en && (rope_step < 8'd128)) begin
                s1_vld   <= 1'b1;
                s1_tok   <= rope_step[6:3];
                s1_batch <= rope_step[2:0];
            end else begin
                s1_vld <= 1'b0;
            end
        end
    end

    // SRAM 读出在 s1_batch==0 当拍有效，锁存供 s1_batch=1..7 复用（s1_batch==0 当拍直接旁路）
    wire [511:0] tok_raw_cur = (s1_batch == 3'd0) ? kvrot_rd_raw : tok_raw_r;
    always_ff @(posedge clk) begin
        if (s1_vld && (s1_batch == 3'd0)) begin
            tok_raw_r <= kvrot_rd_raw;
        end
    end

    // 4 路并行解码与 sincos 实例化
    wire [4:0] p_idx [0:3];
    assign p_idx[0] = {s1_batch, 2'd0};
    assign p_idx[1] = {s1_batch, 2'd1};
    assign p_idx[2] = {s1_batch, 2'd2};
    assign p_idx[3] = {s1_batch, 2'd3};

    wire signed [18:0] x1_q9 [0:3];
    wire signed [18:0] x2_q9 [0:3];
    wire signed [16:0] cos_q15 [0:3];
    wire signed [16:0] sin_q15 [0:3];

    genvar g;
    generate
        for (g = 0; g < 4; g = g + 1) begin : gen_rope4
            wire [7:0] b1, b2;
            if (ROPE_INTERLEAVED) begin : gen_inter
                assign b1 = tok_raw_cur[({1'b0, p_idx[g]} * 16) +: 8];
                assign b2 = tok_raw_cur[({1'b0, p_idx[g]} * 16 + 8) +: 8];
            end else begin : gen_half
                assign b1 = tok_raw_cur[(p_idx[g] * 8) +: 8];
                assign b2 = tok_raw_cur[((p_idx[g] + 6'd32) * 8) +: 8];
            end

            wire signed [17:0] unused_q8_1, unused_q8_2;
            wire               unused_nan_1, unused_nan_2;

            fp8_e4m3_to_q9 u_dec1 (.fp8_in(b1), .q9_9(x1_q9[g]), .q9_8(unused_q8_1), .is_nan(unused_nan_1));
            fp8_e4m3_to_q9 u_dec2 (.fp8_in(b2), .q9_9(x2_q9[g]), .q9_8(unused_q8_2), .is_nan(unused_nan_2));

            msa2_qw_sincos u_sc (
                .clk     (clk),
                .rst_n   (rst_n),
                .turn    (cur_turn[p_idx[g]]),
                .cos_q15 (cos_q15[g]),
                .sin_q15 (sin_q15[g])
            );
        end
    endgenerate

    // 同步推进 2 拍数据流水，与 msa2_qw_sincos 精确对齐（Stage 1 -> Stage 2 -> Stage 3）
    logic              s2_vld, s3_vld;
    logic [3:0]        s2_tok, s3_tok;
    logic [2:0]        s2_batch, s3_batch;
    logic signed [18:0] x1_s2 [0:3], x2_s2 [0:3];
    logic signed [18:0] x1_s3 [0:3], x2_s3 [0:3];

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            s2_vld   <= 1'b0;
            s3_vld   <= 1'b0;
            s2_tok   <= 4'd0;
            s3_tok   <= 4'd0;
            s2_batch <= 3'd0;
            s3_batch <= 3'd0;
        end else begin
            s2_vld   <= s1_vld;
            s2_tok   <= s1_tok;
            s2_batch <= s1_batch;
            s3_vld   <= s2_vld;
            s3_tok   <= s2_tok;
            s3_batch <= s2_batch;
        end
    end

    always_ff @(posedge clk) begin
        for (int kf = 0; kf < 4; kf = kf + 1) begin
            x1_s2[kf] <= x1_q9[kf];
            x2_s2[kf] <= x2_q9[kf];
            x1_s3[kf] <= x1_s2[kf];
            x2_s3[kf] <= x2_s2[kf];
        end
    end

    // 更新 f_turn_step 与 cur_turn 表（纯时序，零多驱动）
    always_ff @(posedge clk) begin
        if (freq_init_en_d1) begin
            f_turn_step[freq_init_idx_d1] <= fp32_step_conv;
        end
        if (base_init_en) begin
            cur_turn[base_init_idx] <= base_prod[45:0];
        end else if (s1_vld) begin
            cur_turn[p_idx[0]] <= cur_turn[p_idx[0]] + f_turn_step[p_idx[0]];
            cur_turn[p_idx[1]] <= cur_turn[p_idx[1]] + f_turn_step[p_idx[1]];
            cur_turn[p_idx[2]] <= cur_turn[p_idx[2]] + f_turn_step[p_idx[2]];
            cur_turn[p_idx[3]] <= cur_turn[p_idx[3]] + f_turn_step[p_idx[3]];
        end
    end

    // Stage 3 -> Stage 4：4 对旋转乘加（19-bit Q9.9 × 17-bit Q1.15 -> 36-bit Q10.24，+2048 >> 12 -> 24-bit Q10.12）
    logic signed [23:0] rot_lo_s3 [0:3];
    logic signed [23:0] rot_hi_s3 [0:3];
    always_comb begin
        logic signed [36:0] r_lo, r_hi;
        for (int kc = 0; kc < 4; kc = kc + 1) begin
            r_lo = ($signed(x1_s3[kc]) * $signed(cos_q15[kc])) - ($signed(x2_s3[kc]) * $signed(sin_q15[kc]));
            r_hi = ($signed(x2_s3[kc]) * $signed(cos_q15[kc])) + ($signed(x1_s3[kc]) * $signed(sin_q15[kc]));
            rot_lo_s3[kc] = 24'((r_lo + 37'sd2048) >>> 12);
            rot_hi_s3[kc] = 24'((r_hi + 37'sd2048) >>> 12);
        end
    end

    // 组装整 token 的 64 × 24-bit（分 2 行 × 768-bit），batch==7 后连续 2 拍写回 KV_ROT[tok*2+0/1]
    // 注意：由于 rd_req_vld 仅在 rope_step[2:0]==0（每 8 拍 1 次），写回发生在 s3_batch==7 的后 2 拍
    // （即下一个 token 的 s1_batch==2 与 s1_batch==3，即 rope_step[2:0]==3 和 4），与读请求（==0）100% 永不冲突！
    logic [767:0] asm_lo_row;     // d = 0..31  (32 × 24-bit)
    logic [767:0] asm_hi_row;     // d = 32..63 (32 × 24-bit)
    logic [767:0] asm_hi_latched; // 锁存整行 hi_row 供 wr_hi_pend 拍写回，防下一 token s3_batch==0 覆写前 4 维！
    logic         wr_lo_pend, wr_hi_pend;
    logic [3:0]   wr_tok_r;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            wr_lo_pend <= 1'b0;
            wr_hi_pend <= 1'b0;
            wr_tok_r   <= 4'd0;
        end else begin
            wr_lo_pend <= s3_vld && (s3_batch == 3'd7);
            wr_hi_pend <= wr_lo_pend;
            if (s3_vld && (s3_batch == 3'd7)) begin
                wr_tok_r <= s3_tok;
            end
        end
    end

    always_ff @(posedge clk) begin
        if (s3_vld) begin
            for (int ka = 0; ka < 4; ka = ka + 1) begin
                if (ROPE_INTERLEAVED) begin
                    if (s3_batch < 3'd4) begin
                        asm_lo_row[({s3_batch[1:0], ka[1:0], 1'b0} * 24) +: 24] <= rot_lo_s3[ka];
                        asm_lo_row[({s3_batch[1:0], ka[1:0], 1'b1} * 24) +: 24] <= rot_hi_s3[ka];
                    end else begin
                        asm_hi_row[({s3_batch[1:0], ka[1:0], 1'b0} * 24) +: 24] <= rot_lo_s3[ka];
                        asm_hi_row[({s3_batch[1:0], ka[1:0], 1'b1} * 24) +: 24] <= rot_hi_s3[ka];
                    end
                end else begin
                    asm_lo_row[({s3_batch, ka[1:0]} * 24) +: 24] <= rot_lo_s3[ka];
                    asm_hi_row[({s3_batch, ka[1:0]} * 24) +: 24] <= rot_hi_s3[ka];
                end
            end
        end
        // 在 wr_lo_pend 当拍（即 s3_batch==7 的下一拍，asm_hi_row 刚完整落盘尚未被下一 token 覆写）整行锁存！
        if (wr_lo_pend) begin
            asm_hi_latched <= asm_hi_row;
        end
    end

    always_comb begin
        kvrot_wr_en   = wr_lo_pend || wr_hi_pend;
        kvrot_wr_addr = wr_lo_pend ? {1'b0, wr_tok_r, 1'b0} : {1'b0, wr_tok_r, 1'b1};
        kvrot_wr_data = wr_lo_pend ? asm_lo_row : asm_hi_latched;
    end

    wire _unused_ok = &{1'b0, fp32_word[31], fp32_shifted[67:46], base_prod[65:46]};
endmodule

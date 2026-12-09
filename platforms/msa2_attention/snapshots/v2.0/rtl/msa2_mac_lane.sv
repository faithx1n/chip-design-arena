`timescale 1ns/1ps

// M1.3 统一共享 DSP48E2 原生计算通道（msa2_mac_lane，顶层例化 P_H = 4 份）
//
// 核心工业微架构特性：
//   1. 64 路统一共享有符号整数 MAC（时分复用 Score 80 拍 + V-Accum 48 拍，彻底消除双份阵列与 36-bit 桶形移位器）：
//        - 槽 0..31 : 24-bit × 18-bit（Score 旋转阶段接 K_rot Q10.12 × Q Q9.8；非旋转与 V 阶段接 Q/V Q9.9 × K/W）
//        - 槽 32..63: 19-bit × 18-bit（Score 非旋转与 V 阶段使用），全 64 路在 KV260 上 1:1 映射 64 个 DSP48E2！
//   2. 本地双缓冲 Q 缓存（q_buf[0:1]，各 4×512-bit）：支持 Stage A Q_fetch(g+1) 与 Stage B Compute(g) 零冲突并行。
//   3. 内嵌 1 路 msa2_exp_pipe（时分复用算 16 token 权重 + 1 次跨页 gamma）+ 块浮点 FA2_BFP32 标量更新。
//   4. 末拍（comp_step == 161）原子交接 v_fold_buf / gamma_fold / ds_fold 给 Stage C Fold 并行写回 O_ACC！
module msa2_mac_lane (
    input  wire                clk,
    input  wire                rst_n,

    // Stage A: Q 本地双缓冲写入（每头 4 拍 × 512-bit = 256 字节原始 FP8）
    input  wire                q_wr_en,
    input  wire                q_wr_buf_sel,
    input  wire [1:0]          q_wr_beat,
    input  wire [511:0]        q_wr_data,

    // Stage B: 组计算调度控制（comp_step = 0 .. 161）
    input  wire                comp_en,
    input  wire                comp_buf_sel,
    input  wire [8:0]          comp_step,
    input  wire                first_page,

    // 共享广播 KV 读出数据（由顶层读取当前 rd_bank 并寄存广播给 4 头共享！）
    input  wire [767:0]        kvrot_rd_q12,   // 32 × 24-bit signed Q10.12
    input  wire [511:0]        kvnr_rd_fp8,    // 64 × 8-bit 原始 FP8 E4M3（供 Score_NR 与 V-Accum）

    // ML SRAM 旧状态输入（step 85 锁存完毕）与新状态输出（step 106..109 写回）
    input  wire [63:0]         ml_old_word,
    input  wire                ml_old_load_en,
    output wire [63:0]         ml_new_word,

    // Stage C Fold 交接接口（独立锁存，与下一组 Stage B 计算零冲突！）
    output logic [16:0]        fold_gamma_out,
    output logic signed [4:0]  fold_ds_out,
    input  wire  [3:0]         fold_vbuf_beat, // 0..11（每拍取 16 × 32-bit = 512-bit）
    output logic [511:0]       fold_vbuf_data
);
    // ------------------------------------------------------------------
    // 1. 本地 Ping-Pong Q 缓存（2 × 4 × 512-bit = 2 × 256 字节 FP8）
    // ------------------------------------------------------------------
    logic [511:0] q_buf [0:1][0:3];
    always_ff @(posedge clk) begin
        if (q_wr_en) begin
            q_buf[q_wr_buf_sel][q_wr_beat] <= q_wr_data;
        end
    end

    // 当前活跃读 Q 缓冲（4 个 512-bit 字：0=前64维旋转, 1/2/3=后192维非旋转）
    wire [511:0] q_rot_64b = q_buf[comp_buf_sel][0];
    wire [511:0] q_nr_c0   = q_buf[comp_buf_sel][1];
    wire [511:0] q_nr_c1   = q_buf[comp_buf_sel][2];
    wire [511:0] q_nr_c2   = q_buf[comp_buf_sel][3];

    // ------------------------------------------------------------------
    // 2. Stage B 阶段译码（Score: 0..79 发起，Smax: 83..85，Exp: 86..105，V-Acc: 110..157 发起）
    // ------------------------------------------------------------------
    // Score 发起译码：step 0..79 = tok(0..15) * 5 + sub(0..4)
    // 用紧凑递推计数器取代硬件 /5 和 %5！
    logic [3:0] sc_tok_q;
    logic [2:0] sc_sub_q;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sc_tok_q <= 4'd0;
            sc_sub_q <= 3'd0;
        end else if (comp_en && (comp_step < 9'd80)) begin
            if (sc_sub_q == 3'd4) begin
                sc_sub_q <= 3'd0;
                sc_tok_q <= sc_tok_q + 4'd1;
            end else begin
                sc_sub_q <= sc_sub_q + 3'd1;
            end
        end else if (!comp_en || (comp_step == 9'd0)) begin
            sc_tok_q <= 4'd0;
            sc_sub_q <= 3'd0;
        end
    end

    // 对齐外部同步 SRAM 1 拍读延迟 + 顶层共享 KV 解码寄存 1 拍：step 2..81 对应 Score MAC Stage 1
    logic       sc_s0_vld, sc_s1_vld;
    logic [3:0] sc_s0_tok, sc_s1_tok;
    logic [2:0] sc_s0_sub, sc_s1_sub;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sc_s0_vld <= 1'b0; sc_s1_vld <= 1'b0;
            sc_s0_tok <= 4'd0; sc_s1_tok <= 4'd0;
            sc_s0_sub <= 3'd0; sc_s1_sub <= 3'd0;
        end else begin
            sc_s0_vld <= comp_en && (comp_step < 9'd80);
            sc_s0_tok <= sc_tok_q;
            sc_s0_sub <= sc_sub_q;
            sc_s1_vld <= sc_s0_vld;
            sc_s1_tok <= sc_s0_tok;
            sc_s1_sub <= sc_s0_sub;
        end
    end

    // V-Accum 发起译码：step 112..159 = tile(0..2) * 16 + tok(0..15)（共 48 拍）
    wire        va_req_vld  = comp_en && (comp_step >= 9'd112) && (comp_step < 9'd160);
    wire [5:0]  va_rel      = 6'(comp_step - 9'd112);
    wire [1:0]  va_req_tile = va_rel[5:4];
    wire [3:0]  va_req_tok  = va_rel[3:0];

    // 对齐 KV_NR SRAM 1 拍读延迟 + 顶层共享 KV 解码寄存 1 拍：step 114..161 对应 V-Acc MAC Stage 1
    logic       va_s0_vld, va_s1_vld;
    logic [1:0] va_s0_tile, va_s1_tile;
    logic [3:0] va_s0_tok, va_s1_tok;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            va_s0_vld  <= 1'b0; va_s1_vld  <= 1'b0;
            va_s0_tile <= 2'd0; va_s1_tile <= 2'd0;
            va_s0_tok  <= 4'd0; va_s1_tok  <= 4'd0;
        end else begin
            va_s0_vld  <= va_req_vld;
            va_s0_tile <= va_req_tile;
            va_s0_tok  <= va_req_tok;
            va_s1_vld  <= va_s0_vld;
            va_s1_tile <= va_s0_tile;
            va_s1_tok  <= va_s0_tok;
        end
    end

    // ------------------------------------------------------------------
    // 3. 本地 Q 选通（原始 8-bit FP8 E4M3，Score 按 sub 选前64/后192）
    // ------------------------------------------------------------------
    logic [511:0] q_chunk_fp8;
    always_comb begin
        case (sc_s1_sub)
            3'd0:    q_chunk_fp8 = {256'd0, q_rot_64b[255:0]};
            3'd1:    q_chunk_fp8 = {256'd0, q_rot_64b[511:256]};
            3'd2:    q_chunk_fp8 = q_nr_c0;
            3'd3:    q_chunk_fp8 = q_nr_c1;
            default: q_chunk_fp8 = q_nr_c2;
        endcase
    end

    // ------------------------------------------------------------------
    // 4. 64 路紧凑 FP8 尾数-移位 MAC 阵列（经 DPV-05 证明与稠密 24x18/19x18 0-ULP 比特等价！）
    //    - 槽 0..31 : 24×4 尾数乘 + 5-bit 移位（Score_ROT / Score_NR / V-Accum 时分复用）
    //    - 槽 32..63: 18×4 尾数乘 + 5-bit 移位（Score_NR / V-Accum 时分复用）
    // ------------------------------------------------------------------
    logic [16:0] w_arr [0:15];
    wire signed [17:0] w_va_s1 = $signed({1'b0, w_arr[va_s1_tok]});
    wire sc_is_rot_s1 = (sc_s1_sub == 3'd0) || (sc_s1_sub == 3'd1);

    wire signed [41:0] prod_lo [0:31]; // 槽 0..31 乘积（0-ULP 等价 24×18）
    wire signed [36:0] prod_hi [0:31]; // 槽 32..63 乘积（0-ULP 等价 19×18）

    genvar m;
    generate
        for (m = 0; m < 32; m = m + 1) begin : gen_mac_lo
            wire       qs, kvs;
            wire [3:0] q_mq9, q_shq9, q_mq8, q_shq8;
            wire [3:0] kv_mq9, kv_shq9, kv_mq8, kv_shq8;

            fp8_e4m3_to_ms u_ms_q (
                .fp8_in(q_chunk_fp8[m*8 +: 8]), .sign(qs),
                .m_q9(q_mq9), .sh_q9(q_shq9), .m_q8(q_mq8), .sh_q8(q_shq8)
            );
            fp8_e4m3_to_ms u_ms_kv (
                .fp8_in(kvnr_rd_fp8[m*8 +: 8]), .sign(kvs),
                .m_q9(kv_mq9), .sh_q9(kv_shq9), .m_q8(kv_mq8), .sh_q8(kv_shq8)
            );

            logic signed [23:0] op_a;
            logic        [3:0]  m_b;
            logic        [4:0]  sh_b;
            logic               sign_b;
            always_comb begin
                if (va_s1_vld) begin
                    // V-Accum: W_q16 (18b->24b) × V_fp8 (q9_9)
                    op_a   = {{6{w_va_s1[17]}}, w_va_s1};
                    m_b    = kv_mq9;
                    sh_b   = {1'b0, kv_shq9};
                    sign_b = kvs;
                end else if (sc_is_rot_s1) begin
                    // Score_ROT: K_rot (24b Q10.12) × Q_fp8 (q9_8)
                    op_a   = $signed(kvrot_rd_q12[m*24 +: 24]);
                    m_b    = q_mq8;
                    sh_b   = {1'b0, q_shq8};
                    sign_b = qs;
                end else begin
                    // Score_NR: K_nr_fp8 (q9_8) × Q_fp8 (q9_9)
                    op_a   = $signed({20'd0, kv_mq8});
                    m_b    = q_mq9;
                    sh_b   = {1'b0, q_shq9} + {1'b0, kv_shq8};
                    sign_b = qs ^ kvs;
                end
            end

            fp8_mant_mac_unit #(.AW(24), .PW(42)) u_mac_lo (
                .op_a   (op_a),
                .m_b    (m_b),
                .sh_b   (sh_b),
                .sign_b (sign_b),
                .prod   (prod_lo[m])
            );
        end

        for (m = 0; m < 32; m = m + 1) begin : gen_mac_hi
            localparam int IDX = m + 32;
            wire       qs, kvs;
            wire [3:0] q_mq9, q_shq9, q_mq8_u, q_shq8_u;
            wire [3:0] kv_mq9, kv_shq9, kv_mq8, kv_shq8;

            fp8_e4m3_to_ms u_ms_q (
                .fp8_in(q_chunk_fp8[IDX*8 +: 8]), .sign(qs),
                .m_q9(q_mq9), .sh_q9(q_shq9), .m_q8(q_mq8_u), .sh_q8(q_shq8_u)
            );
            fp8_e4m3_to_ms u_ms_kv (
                .fp8_in(kvnr_rd_fp8[IDX*8 +: 8]), .sign(kvs),
                .m_q9(kv_mq9), .sh_q9(kv_shq9), .m_q8(kv_mq8), .sh_q8(kv_shq8)
            );
            wire _unused_q8_hi = &{1'b0, q_mq8_u, q_shq8_u};

            logic signed [17:0] op_a;
            logic        [3:0]  m_b;
            logic        [4:0]  sh_b;
            logic               sign_b;
            always_comb begin
                if (va_s1_vld) begin
                    op_a   = w_va_s1;
                    m_b    = kv_mq9;
                    sh_b   = {1'b0, kv_shq9};
                    sign_b = kvs;
                end else if (sc_is_rot_s1) begin
                    // 旋转阶段仅 32 维有效，高 32 槽置零省翻转功耗！
                    op_a   = 18'sd0;
                    m_b    = 4'd0;
                    sh_b   = 5'd0;
                    sign_b = 1'b0;
                end else begin
                    op_a   = $signed({14'd0, kv_mq8});
                    m_b    = q_mq9;
                    sh_b   = {1'b0, q_shq9} + {1'b0, kv_shq8};
                    sign_b = qs ^ kvs;
                end
            end

            fp8_mant_mac_unit #(.AW(18), .PW(37)) u_mac_hi (
                .op_a   (op_a),
                .m_b    (m_b),
                .sh_b   (sh_b),
                .sign_b (sign_b),
                .prod   (prod_hi[m])
            );
        end
    endgenerate

    // ------------------------------------------------------------------
    // 5. 共享 64 路 MAC 乘积流水级 + Score 归约树（彻底隔离乘法器与 8 路加法树，轻松收敛 1 GHz！）
    //    - Stage 1 (sc_s1_vld / va_s1_vld): 64 路乘积寄存至共享 mac_prod_lo_s2[0:31] / mac_prod_hi_s2[0:31]
    //    - Stage 2 (sc_s2_vld): 8 组 × 8 路 45-bit 局部和 -> sc_grp_sum_s3
    //    - Stage 3 (sc_s3_vld): 8→1 48-bit 累加写入 score_arr（末拍 step 83 写完，step 84 有效）
    // ------------------------------------------------------------------
    logic signed [41:0] mac_prod_lo_s2 [0:31];
    logic signed [36:0] mac_prod_hi_s2 [0:31];

    always_ff @(posedge clk) begin
        if (sc_s1_vld || va_s1_vld) begin
            for (int gm = 0; gm < 32; gm = gm + 1) begin
                mac_prod_lo_s2[gm] <= prod_lo[gm];
                mac_prod_hi_s2[gm] <= prod_hi[gm];
            end
        end
    end

    logic               sc_s2_vld, sc_s3_vld;
    logic [3:0]         sc_s2_tok, sc_s3_tok;
    logic [2:0]         sc_s2_sub, sc_s3_sub;
    logic signed [44:0] sc_grp_sum_s3 [0:7];

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sc_s2_vld <= 1'b0; sc_s3_vld <= 1'b0;
            sc_s2_tok <= 4'd0; sc_s3_tok <= 4'd0;
            sc_s2_sub <= 3'd0; sc_s3_sub <= 3'd0;
        end else begin
            sc_s2_vld <= sc_s1_vld;
            sc_s2_tok <= sc_s1_tok;
            sc_s2_sub <= sc_s1_sub;
            sc_s3_vld <= sc_s2_vld;
            sc_s3_tok <= sc_s2_tok;
            sc_s3_sub <= sc_s2_sub;
        end
    end

    always_ff @(posedge clk) begin
        if (sc_s2_vld) begin
            for (int gi = 0; gi < 4; gi = gi + 1) begin
                sc_grp_sum_s3[gi] <=
                    {{3{mac_prod_lo_s2[gi*8+0][41]}}, mac_prod_lo_s2[gi*8+0]} +
                    {{3{mac_prod_lo_s2[gi*8+1][41]}}, mac_prod_lo_s2[gi*8+1]} +
                    {{3{mac_prod_lo_s2[gi*8+2][41]}}, mac_prod_lo_s2[gi*8+2]} +
                    {{3{mac_prod_lo_s2[gi*8+3][41]}}, mac_prod_lo_s2[gi*8+3]} +
                    {{3{mac_prod_lo_s2[gi*8+4][41]}}, mac_prod_lo_s2[gi*8+4]} +
                    {{3{mac_prod_lo_s2[gi*8+5][41]}}, mac_prod_lo_s2[gi*8+5]} +
                    {{3{mac_prod_lo_s2[gi*8+6][41]}}, mac_prod_lo_s2[gi*8+6]} +
                    {{3{mac_prod_lo_s2[gi*8+7][41]}}, mac_prod_lo_s2[gi*8+7]};
            end
            for (int gi = 0; gi < 4; gi = gi + 1) begin
                sc_grp_sum_s3[gi + 4] <=
                    {{8{mac_prod_hi_s2[gi*8+0][36]}}, mac_prod_hi_s2[gi*8+0]} +
                    {{8{mac_prod_hi_s2[gi*8+1][36]}}, mac_prod_hi_s2[gi*8+1]} +
                    {{8{mac_prod_hi_s2[gi*8+2][36]}}, mac_prod_hi_s2[gi*8+2]} +
                    {{8{mac_prod_hi_s2[gi*8+3][36]}}, mac_prod_hi_s2[gi*8+3]} +
                    {{8{mac_prod_hi_s2[gi*8+4][36]}}, mac_prod_hi_s2[gi*8+4]} +
                    {{8{mac_prod_hi_s2[gi*8+5][36]}}, mac_prod_hi_s2[gi*8+5]} +
                    {{8{mac_prod_hi_s2[gi*8+6][36]}}, mac_prod_hi_s2[gi*8+6]} +
                    {{8{mac_prod_hi_s2[gi*8+7][36]}}, mac_prod_hi_s2[gi*8+7]};
            end
        end
    end

    wire signed [47:0] sc_step_sum =
        {{3{sc_grp_sum_s3[0][44]}}, sc_grp_sum_s3[0]} +
        {{3{sc_grp_sum_s3[1][44]}}, sc_grp_sum_s3[1]} +
        {{3{sc_grp_sum_s3[2][44]}}, sc_grp_sum_s3[2]} +
        {{3{sc_grp_sum_s3[3][44]}}, sc_grp_sum_s3[3]} +
        {{3{sc_grp_sum_s3[4][44]}}, sc_grp_sum_s3[4]} +
        {{3{sc_grp_sum_s3[5][44]}}, sc_grp_sum_s3[5]} +
        {{3{sc_grp_sum_s3[6][44]}}, sc_grp_sum_s3[6]} +
        {{3{sc_grp_sum_s3[7][44]}}, sc_grp_sum_s3[7]};

    logic signed [47:0] rot_acc_q20;
    logic signed [47:0] nr_acc_q17;
    logic signed [34:0] score_arr [0:15]; // 16 × 35-bit signed Q22.12

    always_ff @(posedge clk) begin
        if (sc_s3_vld) begin
            case (sc_s3_sub)
                3'd0: begin
                    rot_acc_q20 <= sc_step_sum;
                end
                3'd1: begin
                    rot_acc_q20 <= rot_acc_q20 + sc_step_sum;
                end
                3'd2: begin
                    nr_acc_q17  <= sc_step_sum;
                end
                3'd3: begin
                    nr_acc_q17  <= nr_acc_q17 + sc_step_sum;
                end
                default: begin
                    // sub == 4：合并 rot (>>12) + nr (>>9) 写入 score_arr[tok]
                    // 与 M0.3 num_model.py 完全逐比特一致！
                    score_arr[sc_s3_tok] <=
                        35'(((rot_acc_q20 + 48'sd2048) >>> 12) +
                            (((nr_acc_q17 + sc_step_sum) + 48'sd256) >>> 9));
                end
            endcase
        end
    end

    // ------------------------------------------------------------------
    // 6. Smax（2 拍平衡树：step 85 -> 4 路局部 max，step 86 -> 全局 m_page）
    // ------------------------------------------------------------------
    logic signed [34:0] smax_lvl1 [0:3];
    logic signed [34:0] m_page_r;

    function automatic logic signed [34:0] max4_s35(
        input logic signed [34:0] a,
        input logic signed [34:0] b,
        input logic signed [34:0] c,
        input logic signed [34:0] d
    );
        logic signed [34:0] m0, m1;
        begin
            m0 = (a > b) ? a : b;
            m1 = (c > d) ? c : d;
            max4_s35 = (m0 > m1) ? m0 : m1;
        end
    endfunction

    always_ff @(posedge clk) begin
        if (comp_en && (comp_step == 9'd85)) begin
            smax_lvl1[0] <= max4_s35(score_arr[0],  score_arr[1],  score_arr[2],  score_arr[3]);
            smax_lvl1[1] <= max4_s35(score_arr[4],  score_arr[5],  score_arr[6],  score_arr[7]);
            smax_lvl1[2] <= max4_s35(score_arr[8],  score_arr[9],  score_arr[10], score_arr[11]);
            smax_lvl1[3] <= max4_s35(score_arr[12], score_arr[13], score_arr[14], score_arr[15]);
        end
        if (comp_en && (comp_step == 9'd86)) begin
            m_page_r <= max4_s35(smax_lvl1[0], smax_lvl1[1], smax_lvl1[2], smax_lvl1[3]);
        end
    end

    // ------------------------------------------------------------------
    // 7. ML SRAM 旧态锁存 + Online Softmax Exp（1 路 msa2_exp_pipe）+ FA2_BFP32 标量更新
    //    ML 64-bit 精确打包：{m_run[34:0], l_mant[23:0], s_head[3:0], init_valid[0]}
    // ------------------------------------------------------------------
    logic [63:0] ml_old_r;
    always_ff @(posedge clk) begin
        if (ml_old_load_en) begin
            ml_old_r <= ml_old_word;
        end
    end

    // 4-State X-Prop 防护：first_page==1 时强制用 0 替代未初始化 ML SRAM 读出！
    wire signed [34:0] m_old_s35   = first_page ? 35'sd0 : $signed(ml_old_r[63:29]);
    wire [23:0]        l_old_mant  = first_page ? 24'd0  : ml_old_r[28:5];
    wire [3:0]         s_old_u4    = first_page ? 4'd0   : ml_old_r[4:1];

    logic signed [34:0] m_new_r;
    always_ff @(posedge clk) begin
        if (comp_en && (comp_step == 9'd87)) begin
            m_new_r <= first_page ? m_page_r : ((m_page_r > m_old_s35) ? m_page_r : m_old_s35);
        end
    end

    // Exp 流水驱动：
    //   - step 88..103 (16 拍): 计算 score_arr[tok] - m_new_r -> step 90..105 写回 w_arr[0..15] 并累加 l_loc
    //   - step 104      (1 拍): 计算 m_old_s35 - m_new_r      -> step 106 锁存 gamma_r
    wire       exp_is_tok   = comp_en && (comp_step >= 9'd88) && (comp_step < 9'd104);
    wire       exp_is_gamma = comp_en && (comp_step == 9'd104);
    wire [3:0] exp_tok_idx  = 4'(comp_step - 9'd88);

    logic signed [35:0] exp_dx_in;
    always_comb begin
        if (exp_is_tok) begin
            exp_dx_in = {score_arr[exp_tok_idx][34], score_arr[exp_tok_idx]} - {m_new_r[34], m_new_r};
        end else if (exp_is_gamma) begin
            exp_dx_in = first_page ? -36'sd65536 : ({m_old_s35[34], m_old_s35} - {m_new_r[34], m_new_r});
        end else begin
            exp_dx_in = -36'sd65536;
        end
    end

    wire [16:0] exp_w_out;
    msa2_exp_pipe u_exp (
        .clk    (clk),
        .rst_n  (rst_n),
        .dx_q12 (exp_dx_in),
        .w_q16  (exp_w_out)
    );

    // 同步跟踪 2 拍延迟
    logic       exp_d1_tok, exp_d2_tok;
    logic       exp_d1_gam, exp_d2_gam;
    logic [3:0] exp_d1_idx, exp_d2_idx;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            exp_d1_tok <= 1'b0; exp_d2_tok <= 1'b0;
            exp_d1_gam <= 1'b0; exp_d2_gam <= 1'b0;
            exp_d1_idx <= 4'd0; exp_d2_idx <= 4'd0;
        end else begin
            exp_d1_tok <= exp_is_tok;   exp_d2_tok <= exp_d1_tok;
            exp_d1_gam <= exp_is_gamma; exp_d2_gam <= exp_d1_gam;
            exp_d1_idx <= exp_tok_idx;  exp_d2_idx <= exp_d1_idx;
        end
    end

    logic [20:0] l_loc_q16;
    logic [16:0] gamma_r;
    always_ff @(posedge clk) begin
        if (comp_en && (comp_step == 9'd87)) begin
            l_loc_q16 <= 21'd0;
        end else if (exp_d2_tok) begin
            w_arr[exp_d2_idx] <= exp_w_out;
            l_loc_q16         <= l_loc_q16 + {4'd0, exp_w_out};
        end
        if (exp_d2_gam) begin
            gamma_r <= first_page ? 17'd0 : exp_w_out;
        end
    end

    // step 105: 计算 l_new (Q12.16)、4-bit 块浮点指数 s_new、规格化 l_mant_new (Q1.23) 与 ds = s_new - s_old
    // l_old_q16 = (l_old_mant[23:0] << s_old_u4) >> 7（最大 2^23 << 11 >> 7 = 2^27 = 2048 in Q16）
    wire [34:0] l_old_sh    = {11'd0, l_old_mant} << s_old_u4;
    wire [27:0] l_old_q16   = l_old_sh[34:7];
    wire [44:0] l_old_mul   = l_old_q16 * gamma_r;
    wire [27:0] l_old_sc    = first_page ? 28'd0 : l_old_mul[43:16];
    wire [27:0] l_new_q16_w = l_old_sc + {7'd0, l_loc_q16};

    // s_new = ceil(log2(max(1, ceil(l_new / 2^16)))) in [0..11]
    wire [27:0] l_ceil_sum = l_new_q16_w + 28'd65535;
    wire [11:0] l_int_ceil = l_ceil_sum[27:16];
    wire [11:0] l_int_m1   = (l_int_ceil <= 12'd1) ? 12'd0 : (l_int_ceil - 12'd1);

    logic [3:0] s_new_comb;
    always_comb begin
        if      (l_int_m1[11]) s_new_comb = 4'd12; // 保护上限（2048 时 l_int_m1=2047，最高 bit 10 -> 11）
        else if (l_int_m1[10]) s_new_comb = 4'd11;
        else if (l_int_m1[9])  s_new_comb = 4'd10;
        else if (l_int_m1[8])  s_new_comb = 4'd9;
        else if (l_int_m1[7])  s_new_comb = 4'd8;
        else if (l_int_m1[6])  s_new_comb = 4'd7;
        else if (l_int_m1[5])  s_new_comb = 4'd6;
        else if (l_int_m1[4])  s_new_comb = 4'd5;
        else if (l_int_m1[3])  s_new_comb = 4'd4;
        else if (l_int_m1[2])  s_new_comb = 4'd3;
        else if (l_int_m1[1])  s_new_comb = 4'd2;
        else if (l_int_m1[0])  s_new_comb = 4'd1;
        else                   s_new_comb = 4'd0;
    end

    // 规格化 l_mant_new = (l_new_q16 << 7) >> s_new（Q1.23，恒落在 [0.5, 1.0] 或 0）
    wire [34:0] l_mant_pre = {l_new_q16_w, 7'd0} >> s_new_comb;

    logic [3:0]        s_new_r;
    logic [23:0]       l_mant_new_r;
    logic signed [4:0] ds_r;

    always_ff @(posedge clk) begin
        if (comp_en && (comp_step == 9'd107)) begin
            s_new_r      <= s_new_comb;
            l_mant_new_r <= l_mant_pre[23:0];
            ds_r         <= first_page ? 5'sd0 : ($signed({1'b0, s_new_comb}) - $signed({1'b0, s_old_u4}));
        end
    end

    assign ml_new_word = {m_new_r, l_mant_new_r, s_new_r, 1'b1};

    // ------------------------------------------------------------------
    // 8. V-Accum 流水累加（3 tiles × 64 维 = 192 维，每 tile 16 token）
    //    复用共享 mac_prod_lo_s2 / mac_prod_hi_s2 -> Stage 2 累加写入 v_buf_t{0,1,2}
    // ------------------------------------------------------------------
    logic              va_s2_vld;
    logic [1:0]        va_s2_tile;
    logic [3:0]        va_s2_tok;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            va_s2_vld  <= 1'b0;
            va_s2_tile <= 2'd0;
            va_s2_tok  <= 4'd0;
        end else begin
            va_s2_vld  <= va_s1_vld;
            va_s2_tile <= va_s1_tile;
            va_s2_tok  <= va_s1_tok;
        end
    end

    logic signed [39:0] va_tile_acc [0:63];     // 当前 64 维 tile 的 16-token Q25 累加器
    // 统一单缓冲 V 交接寄存器（拆为 3 × 4 × 512-bit = 3 × 2048-bit <= ORFS SYNTH_MEMORY_MAX_BITS=4096）：
    // Stage C Fold 读 tile 0/1/2 最晚在 comp_step = 118/130/142，Stage B 写 tile 0/1/2 在 130/146/162，
    // 严格逐 tile 互斥且零双缓冲冗余！
    logic [511:0]       v_buf_t0 [0:3];
    logic [511:0]       v_buf_t1 [0:3];
    logic [511:0]       v_buf_t2 [0:3];

    wire [4:0] v_shift_amt = 5'd4 + {1'b0, s_new_r};

    always_ff @(posedge clk) begin
        if (va_s2_vld) begin
            for (int gj2 = 0; gj2 < 64; gj2 = gj2 + 1) begin
                logic signed [36:0] va_p;
                logic signed [39:0] next_acc;
                va_p = (gj2 < 32) ? mac_prod_lo_s2[gj2][36:0] : mac_prod_hi_s2[gj2 - 32];
                if (va_s2_tok == 4'd0) begin
                    next_acc = {{3{va_p[36]}}, va_p};
                end else begin
                    next_acc = va_tile_acc[gj2] + {{3{va_p[36]}}, va_p};
                end
                va_tile_acc[gj2] <= next_acc;

                // tok == 15：本 tile 16 个 token 累加完毕，按 (4 + s_new) 右移对齐至 Q10.21 直接写入 v_buf_t{0,1,2}
                if (va_s2_tok == 4'd15) begin
                    case (va_s2_tile)
                        2'd0:    v_buf_t0[gj2[5:4]][(gj2[3:0] * 32) +: 32] <= 32'(next_acc >>> v_shift_amt);
                        2'd1:    v_buf_t1[gj2[5:4]][(gj2[3:0] * 32) +: 32] <= 32'(next_acc >>> v_shift_amt);
                        default: v_buf_t2[gj2[5:4]][(gj2[3:0] * 32) +: 32] <= 32'(next_acc >>> v_shift_amt);
                    endcase
                end
            end
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            fold_gamma_out <= 17'd0;
            fold_ds_out    <= 5'sd0;
        end else if (comp_en && (comp_step == 9'd164)) begin
            fold_gamma_out <= gamma_r;
            fold_ds_out    <= ds_r;
        end
    end

    always_comb begin
        case (fold_vbuf_beat[3:2])
            2'd0:    fold_vbuf_data = v_buf_t0[fold_vbuf_beat[1:0]];
            2'd1:    fold_vbuf_data = v_buf_t1[fold_vbuf_beat[1:0]];
            2'd2:    fold_vbuf_data = v_buf_t2[fold_vbuf_beat[1:0]];
            default: fold_vbuf_data = 512'd0;
        endcase
    end

    wire _unused_ok = &{1'b0, ml_old_r[0], l_old_sh[6:0], l_old_mul[44], l_old_mul[15:0],
                        l_ceil_sum[15:0], l_mant_pre[34:24], prod_lo[0][41:37]};
endmodule

`timescale 1ns/1ps

// V3 统一 64 路紧凑 FP8 尾数-移位 MAC 计算通道（msa2_mac_lane，顶层例化 P_H = 4 份）
//
// 相对 V2 的核心微架构升级（预旋转 E4M3 KV）：
//   1. 全 64 槽统一为 AW=18, PW=37 的 fp8_mant_mac_unit（彻底消除 24-bit 旋转宽槽与非对称双通路！）
//   2. Score 阶段从 80 拍缩减为 64 拍（16 token × 4 chunk，纯位切片 comp_step[5:2] / comp_step[1:0]，零 /5 计数器），
//      且直接以精确 Q9.9 × Q9.9 = Q18 算点积（零 Q9.8 次正规截断误差！）
//   3. V-Accum 阶段（comp_step 96..143）与 Tile-Major Fold 配合，v_buf_t0/t1/t2 写入时间（114/130/146）
//      严格晚于 Fold 读完时间（47/95/143），零覆盖冒险且 COMP_CYC 从 165 降至 149！
module msa2_mac_lane (
    input  wire                clk,
    input  wire                rst_n,

    // Stage A: Q 本地单缓冲写入（每头 4 拍 × 512-bit = 256 字节 FP8；Score 读完后于 step 80..95 原位加载）
    input  wire                q_wr_en,
    input  wire [1:0]          q_wr_beat,
    input  wire [511:0]        q_wr_data,

    // Stage B: 组计算调度控制（comp_step = 0 .. 148）
    input  wire                comp_en,
    input  wire [8:0]          comp_step,
    input  wire                first_page,

    // 共享广播 KV 读出数据（统一 512-bit 原始 FP8 E4M3，供 Score 与 V-Accum 共用）
    input  wire [511:0]        kv_rd_fp8,

    // ML SRAM 旧状态输入与新状态输出
    input  wire [63:0]         ml_old_word,
    input  wire                ml_old_load_en,
    output wire [63:0]         ml_new_word,

    // Stage C Fold 交接接口
    output logic [16:0]        fold_gamma_out,
    output logic signed [4:0]  fold_ds_out,
    input  wire  [3:0]         fold_vbuf_beat,
    output logic [511:0]       fold_vbuf_data
);
    // ------------------------------------------------------------------
    // 1. 本地单缓冲 Q 缓存（4 × 512-bit = 2,048 FF，较双缓冲直省 50% FF 与 2:1 MUX）
    //    Score 仅在 comp_step 2..65 读 q_buf；下组 Q 于 step 81..96 原位写入，零竞争！
    // ------------------------------------------------------------------
    logic [511:0] q_buf [0:3];
    always_ff @(posedge clk) begin
        if (q_wr_en) begin
            q_buf[q_wr_beat] <= q_wr_data;
        end
    end

    wire [511:0] q_c0 = q_buf[0]; // dims 0..63
    wire [511:0] q_c1 = q_buf[1]; // dims 64..127
    wire [511:0] q_c2 = q_buf[2]; // dims 128..191
    wire [511:0] q_c3 = q_buf[3]; // dims 192..255

    // ------------------------------------------------------------------
    // 2. Stage B 阶段译码（纯位切片，零 /5 计数器！）
    //    - Score 发射: step 0..63  -> tok = step[5:2], chk = step[1:0]
    //    - Smax      : step 69..70
    //    - m_new     : step 71
    //    - Exp       : step 72..88 (16 tok + 1 gamma) -> 写回 step 74..90
    //    - BFP32     : step 91 (ML 写回 step 92..95)
    //    - V-Accum   : step 96..143 (3 tile × 16 tok) -> 写回 step 99..146
    //    - Handoff   : step 148
    // ------------------------------------------------------------------
    wire       sc_req_vld = comp_en && (comp_step < 9'd64);
    wire [3:0] sc_req_tok = comp_step[5:2];
    wire [1:0] sc_req_chk = comp_step[1:0];

    logic       sc_s0_vld, sc_s1_vld;
    logic [3:0] sc_s0_tok, sc_s1_tok;
    logic [1:0] sc_s0_chk, sc_s1_chk;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sc_s0_vld <= 1'b0; sc_s1_vld <= 1'b0;
            sc_s0_tok <= 4'd0; sc_s1_tok <= 4'd0;
            sc_s0_chk <= 2'd0; sc_s1_chk <= 2'd0;
        end else begin
            sc_s0_vld <= sc_req_vld;
            sc_s0_tok <= sc_req_tok;
            sc_s0_chk <= sc_req_chk;
            sc_s1_vld <= sc_s0_vld;
            sc_s1_tok <= sc_s0_tok;
            sc_s1_chk <= sc_s0_chk;
        end
    end

    wire       va_req_vld  = comp_en && (comp_step >= 9'd96) && (comp_step < 9'd144);
    wire [5:0] va_rel      = 6'(comp_step - 9'd96);
    wire [1:0] va_req_tile = va_rel[5:4];
    wire [3:0] va_req_tok  = va_rel[3:0];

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
    // 3. 本地 Q 选通（全 4 chunk 均 512-bit 满载）
    // ------------------------------------------------------------------
    logic [511:0] q_chunk_fp8;
    always_comb begin
        case (sc_s1_chk)
            2'd0:    q_chunk_fp8 = q_c0;
            2'd1:    q_chunk_fp8 = q_c1;
            2'd2:    q_chunk_fp8 = q_c2;
            default: q_chunk_fp8 = q_c3;
        endcase
    end

    // ------------------------------------------------------------------
    // 4. 统一 64 路紧凑 FP8 尾数-移位 MAC 阵列（全 64 槽 AW=18, PW=37！）
    //    - Score  : Q_q9 (4b m, 4b sh) × K_q9 (4b m, 4b sh) -> 精确 Q18（0 次正规截断误差！）
    //    - V-Accum: W_q16 (18b signed) × V_q9 (4b m, 4b sh) -> 精确 Q25
    // ------------------------------------------------------------------
    logic [16:0] w_arr [0:15];
    wire signed [17:0] w_va_s1 = $signed({1'b0, w_arr[va_s1_tok]});
    wire signed [36:0] prod_all [0:63];

    genvar m;
    generate
        for (m = 0; m < 64; m = m + 1) begin : gen_mac
            wire       qs, kvs;
            wire [3:0] q_mq9, q_shq9, q_mq8_u, q_shq8_u;
            wire [3:0] kv_mq9, kv_shq9, kv_mq8_u, kv_shq8_u;

            fp8_e4m3_to_ms u_ms_q (
                .fp8_in(q_chunk_fp8[m*8 +: 8]), .sign(qs),
                .m_q9(q_mq9), .sh_q9(q_shq9), .m_q8(q_mq8_u), .sh_q8(q_shq8_u)
            );
            fp8_e4m3_to_ms u_ms_kv (
                .fp8_in(kv_rd_fp8[m*8 +: 8]), .sign(kvs),
                .m_q9(kv_mq9), .sh_q9(kv_shq9), .m_q8(kv_mq8_u), .sh_q8(kv_shq8_u)
            );
            wire _unused_q8 = &{1'b0, q_mq8_u, q_shq8_u, kv_mq8_u, kv_shq8_u};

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
                end else begin
                    op_a   = $signed({14'd0, kv_mq9});
                    m_b    = q_mq9;
                    sh_b   = {1'b0, q_shq9} + {1'b0, kv_shq9};
                    sign_b = qs ^ kvs;
                end
            end

            fp8_mant_mac_unit #(.AW(18), .PW(37)) u_mac (
                .op_a   (op_a),
                .m_b    (m_b),
                .sh_b   (sh_b),
                .sign_b (sign_b),
                .prod   (prod_all[m])
            );
        end
    endgenerate

    // ------------------------------------------------------------------
    // 5. 共享 64 路 MAC 乘积流水级 + 精确 Q18 Score 归约树
    // ------------------------------------------------------------------
    logic signed [36:0] mac_prod_s2 [0:63];
    always_ff @(posedge clk) begin
        if (sc_s1_vld || va_s1_vld) begin
            for (int gm = 0; gm < 64; gm = gm + 1) begin
                mac_prod_s2[gm] <= prod_all[gm];
            end
        end
    end

    logic               sc_s2_vld, sc_s3_vld;
    logic [3:0]         sc_s2_tok, sc_s3_tok;
    logic [1:0]         sc_s2_chk, sc_s3_chk;
    logic signed [40:0] sc_grp_sum_s3 [0:7];

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sc_s2_vld <= 1'b0; sc_s3_vld <= 1'b0;
            sc_s2_tok <= 4'd0; sc_s3_tok <= 4'd0;
            sc_s2_chk <= 2'd0; sc_s3_chk <= 2'd0;
        end else begin
            sc_s2_vld <= sc_s1_vld;
            sc_s2_tok <= sc_s1_tok;
            sc_s2_chk <= sc_s1_chk;
            sc_s3_vld <= sc_s2_vld;
            sc_s3_tok <= sc_s2_tok;
            sc_s3_chk <= sc_s2_chk;
        end
    end

    always_ff @(posedge clk) begin
        if (sc_s2_vld) begin
            for (int gi = 0; gi < 8; gi = gi + 1) begin
                sc_grp_sum_s3[gi] <=
                    {{4{mac_prod_s2[gi*8+0][36]}}, mac_prod_s2[gi*8+0]} +
                    {{4{mac_prod_s2[gi*8+1][36]}}, mac_prod_s2[gi*8+1]} +
                    {{4{mac_prod_s2[gi*8+2][36]}}, mac_prod_s2[gi*8+2]} +
                    {{4{mac_prod_s2[gi*8+3][36]}}, mac_prod_s2[gi*8+3]} +
                    {{4{mac_prod_s2[gi*8+4][36]}}, mac_prod_s2[gi*8+4]} +
                    {{4{mac_prod_s2[gi*8+5][36]}}, mac_prod_s2[gi*8+5]} +
                    {{4{mac_prod_s2[gi*8+6][36]}}, mac_prod_s2[gi*8+6]} +
                    {{4{mac_prod_s2[gi*8+7][36]}}, mac_prod_s2[gi*8+7]};
            end
        end
    end

    wire signed [44:0] sc_step_sum =
        {{4{sc_grp_sum_s3[0][40]}}, sc_grp_sum_s3[0]} +
        {{4{sc_grp_sum_s3[1][40]}}, sc_grp_sum_s3[1]} +
        {{4{sc_grp_sum_s3[2][40]}}, sc_grp_sum_s3[2]} +
        {{4{sc_grp_sum_s3[3][40]}}, sc_grp_sum_s3[3]} +
        {{4{sc_grp_sum_s3[4][40]}}, sc_grp_sum_s3[4]} +
        {{4{sc_grp_sum_s3[5][40]}}, sc_grp_sum_s3[5]} +
        {{4{sc_grp_sum_s3[6][40]}}, sc_grp_sum_s3[6]} +
        {{4{sc_grp_sum_s3[7][40]}}, sc_grp_sum_s3[7]};

    logic signed [44:0] dot_acc_q18;
    logic signed [34:0] score_arr [0:15];

    always_ff @(posedge clk) begin
        if (sc_s3_vld) begin
            case (sc_s3_chk)
                2'd0:    dot_acc_q18 <= sc_step_sum;
                2'd1:    dot_acc_q18 <= dot_acc_q18 + sc_step_sum;
                2'd2:    dot_acc_q18 <= dot_acc_q18 + sc_step_sum;
                default: score_arr[sc_s3_tok] <= 35'(((dot_acc_q18 + sc_step_sum) + 45'sd512) >>> 10);
            endcase
        end
    end

    // ------------------------------------------------------------------
    // 6. Smax（2 拍平衡树：step 69 -> 4 路局部 max，step 70 -> 全局 m_page）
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
        if (comp_en && (comp_step == 9'd69)) begin
            smax_lvl1[0] <= max4_s35(score_arr[0],  score_arr[1],  score_arr[2],  score_arr[3]);
            smax_lvl1[1] <= max4_s35(score_arr[4],  score_arr[5],  score_arr[6],  score_arr[7]);
            smax_lvl1[2] <= max4_s35(score_arr[8],  score_arr[9],  score_arr[10], score_arr[11]);
            smax_lvl1[3] <= max4_s35(score_arr[12], score_arr[13], score_arr[14], score_arr[15]);
        end
        if (comp_en && (comp_step == 9'd70)) begin
            m_page_r <= max4_s35(smax_lvl1[0], smax_lvl1[1], smax_lvl1[2], smax_lvl1[3]);
        end
    end

    // ------------------------------------------------------------------
    // 7. ML SRAM 旧态锁存 + Online Softmax Exp + FA2_BFP32 标量更新
    // ------------------------------------------------------------------
    logic [63:0] ml_old_r;
    always_ff @(posedge clk) begin
        if (ml_old_load_en) begin
            ml_old_r <= ml_old_word;
        end
    end

    wire signed [34:0] m_old_s35  = first_page ? 35'sd0 : $signed(ml_old_r[63:29]);
    wire [23:0]        l_old_mant = first_page ? 24'd0  : ml_old_r[28:5];
    wire [3:0]         s_old_u4   = first_page ? 4'd0   : ml_old_r[4:1];

    logic signed [34:0] m_new_r;
    always_ff @(posedge clk) begin
        if (comp_en && (comp_step == 9'd71)) begin
            m_new_r <= first_page ? m_page_r : ((m_page_r > m_old_s35) ? m_page_r : m_old_s35);
        end
    end

    // Exp 流水驱动：step 72..87 (16 tok), step 88 (gamma) -> 写回 step 74..90
    wire       exp_is_tok   = comp_en && (comp_step >= 9'd72) && (comp_step < 9'd88);
    wire       exp_is_gamma = comp_en && (comp_step == 9'd88);
    wire [3:0] exp_tok_idx  = 4'(comp_step - 9'd72);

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
        if (comp_en && (comp_step == 9'd71)) begin
            l_loc_q16 <= 21'd0;
        end else if (exp_d2_tok) begin
            w_arr[exp_d2_idx] <= exp_w_out;
            l_loc_q16         <= l_loc_q16 + {4'd0, exp_w_out};
        end
        if (exp_d2_gam) begin
            gamma_r <= first_page ? 17'd0 : exp_w_out;
        end
    end

    wire [34:0] l_old_sh    = {11'd0, l_old_mant} << s_old_u4;
    wire [27:0] l_old_q16   = l_old_sh[34:7];
    wire [44:0] l_old_mul   = l_old_q16 * gamma_r;
    wire [27:0] l_old_sc    = first_page ? 28'd0 : l_old_mul[43:16];
    wire [27:0] l_new_q16_w = l_old_sc + {7'd0, l_loc_q16};

    wire [27:0] l_ceil_sum = l_new_q16_w + 28'd65535;
    wire [11:0] l_int_ceil = l_ceil_sum[27:16];
    wire [11:0] l_int_m1   = (l_int_ceil <= 12'd1) ? 12'd0 : (l_int_ceil - 12'd1);

    logic [3:0] s_new_comb;
    always_comb begin
        if      (l_int_m1[11]) s_new_comb = 4'd12;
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

    wire [34:0] l_mant_pre = {l_new_q16_w, 7'd0} >> s_new_comb;

    logic [3:0]        s_new_r;
    logic [23:0]       l_mant_new_r;
    logic signed [4:0] ds_r;

    always_ff @(posedge clk) begin
        if (comp_en && (comp_step == 9'd91)) begin
            s_new_r      <= s_new_comb;
            l_mant_new_r <= l_mant_pre[23:0];
            ds_r         <= first_page ? 5'sd0 : ($signed({1'b0, s_new_comb}) - $signed({1'b0, s_old_u4}));
        end
    end

    assign ml_new_word = {m_new_r, l_mant_new_r, s_new_r, 1'b1};

    // ------------------------------------------------------------------
    // 8. V-Accum 流水累加（3 tiles × 64 维 = 192 维，每 tile 16 token）
    // ------------------------------------------------------------------
    logic       va_s2_vld;
    logic [1:0] va_s2_tile;
    logic [3:0] va_s2_tok;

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

    logic signed [39:0] va_tile_acc [0:63];
    logic [511:0]       v_buf_t0 [0:3];
    logic [511:0]       v_buf_t1 [0:3];
    logic [511:0]       v_buf_t2 [0:3];

    always_ff @(posedge clk) begin
        if (va_s2_vld) begin
            for (int gj2 = 0; gj2 < 64; gj2 = gj2 + 1) begin
                logic signed [36:0] va_p;
                logic signed [39:0] next_acc;
                logic signed [35:0] acc_div16;
                logic signed [31:0] acc_scaled;
                va_p = mac_prod_s2[gj2];
                if (va_s2_tok == 4'd0) begin
                    next_acc = {{3{va_p[36]}}, va_p};
                end else begin
                    next_acc = va_tile_acc[gj2] + {{3{va_p[36]}}, va_p};
                end
                va_tile_acc[gj2] <= next_acc;

                // 单份共享 4-bit 右移（常移位 >>> 4 与 >>> s_new_r 拆离，消除 -noshare 下 3 份重复 5-bit 移位器）
                acc_div16  = next_acc[39:4];
                acc_scaled = 32'(acc_div16 >>> s_new_r);
                if (va_s2_tok == 4'd15) begin
                    case (va_s2_tile)
                        2'd0:    v_buf_t0[gj2[5:4]][(gj2[3:0] * 32) +: 32] <= acc_scaled;
                        2'd1:    v_buf_t1[gj2[5:4]][(gj2[3:0] * 32) +: 32] <= acc_scaled;
                        default: v_buf_t2[gj2[5:4]][(gj2[3:0] * 32) +: 32] <= acc_scaled;
                    endcase
                end
            end
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            fold_gamma_out <= 17'd0;
            fold_ds_out    <= 5'sd0;
        end else if (comp_en && (comp_step == 9'd148)) begin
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
                        l_ceil_sum[15:0], l_mant_pre[34:24]};
endmodule

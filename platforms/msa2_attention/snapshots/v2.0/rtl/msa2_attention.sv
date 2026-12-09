`timescale 1ns/1ps

// MSA2 主分支注意力核 v2 工业标杆顶层（V2_4x64_GrpPipe + FA2_BFP32）
//
// 严格遵循 MAS v1.0（submissions/industrial-v2/msa2-attention/arch/MAS.md）：
//   - 顶层端口与参数 100% 锁定 tasks/msa2-attention/task.md §6
//   - 工艺无关设计：全片 19 个 SRAM 宏（181 KiB）均经 sram_sp_wrapper 隔离，业务 RTL 零工艺库名
//   - 控制/数据分离：msa2_ctrl_fsm 已获 SymbiYosys 无界 FPV-01~04 证明；算术叶单元已获 DPV-01~04 穷尽证明
//   - 抗假设隔离：kv_dequant_unit 与 msa2_rope_pipe 独立封装，不渗透核心 MAC / BFP32 引擎
//   - 4-State X-Prop 免疫：首页 fold_first_page 与 ML 首读物理阻断未初始化 SRAM 的 0 * X = X 传播
module msa2_attention #(
    parameter int H_Q              = 128,
    parameter bit ROPE_INTERLEAVED = 1'b0
) (
    input  wire           clk,
    input  wire           rst_n,
    input  wire [511:0]   s_q_tdata,
    input  wire           s_q_tvalid,
    output wire           s_q_tready,
    input  wire           s_q_tlast,
    input  wire [511:0]   s_kv_tdata,
    input  wire           s_kv_tvalid,
    output wire           s_kv_tready,
    input  wire           s_kv_tlast,
    input  wire           s_kv_tuser,
    input  wire [15:0]    s_kv_block_id,
    input  wire [1023:0]  cfg_rope_freq,
    output wire [511:0]   m_o_tdata,
    output wire           m_o_tvalid,
    input  wire           m_o_tready,
    output wire           m_o_tlast
);
    localparam int P_H           = 4;
    localparam int Q_BEATS       = (H_Q * 256) / 64;     // 512
    localparam int KV_PAGE_BEATS = (16 * 256) / 64;      // 64
    localparam int O_BEATS       = (H_Q * 192 * 2) / 64; // 768

    // ------------------------------------------------------------------
    // 1. 纯控制通路主控 FSM（无界 FPV 签核核）
    // ------------------------------------------------------------------
    wire       qram_wr_en_c;
    wire [8:0] qram_wr_addr_c;
    wire [1:0] kv_wr_bank_en, kv_rd_bank_en;
    wire       kv_beat_fire, rope_run_en;
    wire [5:0] kv_beat_idx;
    wire [7:0] rope_step;

    wire       qfetch_en, qfetch_buf_sel;
    wire [4:0] qfetch_grp;
    wire [7:0] qfetch_step;

    wire       comp_en, comp_buf_sel;
    wire [4:0] comp_grp;
    wire [8:0] comp_step;

    wire       fold_en, fold_first_page;
    wire [4:0] fold_grp;
    wire [7:0] fold_step;

    wire       out_drain_active, drain_all_done;
    wire       unused_ctrl_valid, unused_ctrl_last, unused_out_fetch, unused_out_hold;
    wire [9:0] unused_out_beat;

    msa2_ctrl_fsm #(
        .H_Q           (H_Q),
        .P_H           (P_H),
        .Q_BEATS       (Q_BEATS),
        .KV_PAGE_BEATS (KV_PAGE_BEATS),
        .O_BEATS       (O_BEATS),
        .ROPE_EXTRA    (136),
        .Q_FETCH_CYC   (16),
        .COMP_CYC      (165),
        .FOLD_CYC      (144),
        .OUT_HEAD_LAT  (2),
        .USE_EXT_DRAIN (1'b1)
    ) u_ctrl (
        .clk              (clk),
        .rst_n            (rst_n),
        .s_q_tvalid       (s_q_tvalid),
        .s_q_tready       (s_q_tready),
        .s_q_tlast        (s_q_tlast),
        .s_kv_tvalid      (s_kv_tvalid),
        .s_kv_tready      (s_kv_tready),
        .s_kv_tlast       (s_kv_tlast),
        .s_kv_tuser       (s_kv_tuser),
        .m_o_tvalid       (unused_ctrl_valid),
        .m_o_tready       (m_o_tready),
        .m_o_tlast        (unused_ctrl_last),
        .qram_wr_en       (qram_wr_en_c),
        .qram_wr_addr     (qram_wr_addr_c),
        .kv_wr_bank_en    (kv_wr_bank_en),
        .kv_beat_fire     (kv_beat_fire),
        .kv_beat_idx      (kv_beat_idx),
        .rope_run_en      (rope_run_en),
        .rope_step        (rope_step),
        .kv_rd_bank_en    (kv_rd_bank_en),
        .qfetch_en        (qfetch_en),
        .qfetch_grp       (qfetch_grp),
        .qfetch_step      (qfetch_step),
        .qfetch_buf_sel   (qfetch_buf_sel),
        .comp_en          (comp_en),
        .comp_grp         (comp_grp),
        .comp_step        (comp_step),
        .comp_buf_sel     (comp_buf_sel),
        .fold_en          (fold_en),
        .fold_grp         (fold_grp),
        .fold_step        (fold_step),
        .fold_first_page  (fold_first_page),
        .out_drain_active (out_drain_active),
        .out_ext_done     (drain_all_done),
        .out_fetch_en     (unused_out_fetch),
        .out_fetch_beat   (unused_out_beat),
        .out_hold_data    (unused_out_hold)
    );

    // ------------------------------------------------------------------
    // 2. 1 拍输入寄存（切断顶层端口直连 SRAM 宏的 Hold/Setup 路径，后端 PnR 友好！）
    // ------------------------------------------------------------------
    logic         q_wr_vld_r;
    logic [8:0]   q_wr_addr_r;
    logic [511:0] q_wr_data_r;

    logic         kv_wr_vld_r;
    logic         kv_wr_bank_r;
    logic [5:0]   kv_wr_beat_r;
    logic [511:0] kv_wr_data_r;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            q_wr_vld_r   <= 1'b0;
            q_wr_addr_r  <= 9'd0;
            kv_wr_vld_r  <= 1'b0;
            kv_wr_bank_r <= 1'b0;
            kv_wr_beat_r <= 6'd0;
        end else begin
            q_wr_vld_r   <= qram_wr_en_c;
            q_wr_addr_r  <= qram_wr_addr_c;
            kv_wr_vld_r  <= kv_beat_fire;
            kv_wr_bank_r <= kv_wr_bank_en[1];
            kv_wr_beat_r <= kv_beat_idx;
        end
    end

    always_ff @(posedge clk) begin
        if (qram_wr_en_c) q_wr_data_r  <= s_q_tdata;
        if (kv_beat_fire) kv_wr_data_r <= s_kv_tdata;
    end

    // ------------------------------------------------------------------
    // 3. Q SRAM（32 KiB = 4 × 512×128，512-bit 宽）
    // ------------------------------------------------------------------
    wire       qram_ce   = q_wr_vld_r || qfetch_en;
    wire       qram_we   = q_wr_vld_r;
    wire [8:0] qram_addr = q_wr_vld_r ? q_wr_addr_r : {qfetch_grp, qfetch_step[3:0]};
    wire [511:0] qram_rd_512;

    genvar qi;
    generate
        for (qi = 0; qi < 4; qi = qi + 1) begin : gen_qram
            sram_sp_wrapper #(
                .DEPTH      (512),
                .DATA_W     (128),
                .FPGA_STYLE ("block")
            ) u_qram (
                .clk     (clk),
                .ce_in   (qram_ce),
                .we_in   (qram_we),
                .addr_in (qram_addr),
                .wd_in   (q_wr_data_r[qi*128 +: 128]),
                .rd_out  (qram_rd_512[qi*128 +: 128])
            );
        end
    endgenerate

    // 对齐 Q SRAM 1 拍读延迟 -> 分发至 4 个 lane 的本地 Ping-Pong Q 缓冲
    logic       qf_d1_en;
    logic       qf_d1_buf;
    logic [1:0] qf_d1_lane;
    logic [1:0] qf_d1_beat;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            qf_d1_en   <= 1'b0;
            qf_d1_buf  <= 1'b0;
            qf_d1_lane <= 2'd0;
            qf_d1_beat <= 2'd0;
        end else begin
            qf_d1_en   <= qfetch_en;
            qf_d1_buf  <= qfetch_buf_sel;
            qf_d1_lane <= qfetch_step[3:2];
            qf_d1_beat <= qfetch_step[1:0];
        end
    end

    // ------------------------------------------------------------------
    // 4. 高精度流式 RoPE 单元（抗假设叶模块 #2）
    // ------------------------------------------------------------------
    wire         rope_kvrot_rd_en;
    wire [5:0]   rope_kvrot_rd_addr;
    wire         rope_kvrot_wr_en;
    wire [5:0]   rope_kvrot_wr_addr;
    wire [767:0] rope_kvrot_wr_data;
    wire [767:0] kvrot_rd_b [0:1];

    logic rope_rd_bank_d1;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) rope_rd_bank_d1 <= 1'b0;
        else if (rope_kvrot_rd_en) rope_rd_bank_d1 <= kv_wr_bank_en[1];
    end
    wire [511:0] rope_kvrot_rd_raw = rope_rd_bank_d1 ? kvrot_rd_b[1][511:0] : kvrot_rd_b[0][511:0];

    msa2_rope_pipe #(
        .ROPE_INTERLEAVED (ROPE_INTERLEAVED)
    ) u_rope (
        .clk           (clk),
        .rst_n         (rst_n),
        .cfg_rope_freq (cfg_rope_freq),
        .freq_init_en  (qram_wr_en_c && (qram_wr_addr_c < 9'd32)),
        .freq_init_idx (qram_wr_addr_c[4:0]),
        .base_init_en  (kv_beat_fire && (kv_beat_idx < 6'd32)),
        .base_init_idx (kv_beat_idx[4:0]),
        .kv_block_id   (s_kv_block_id),
        .rope_run_en   (rope_run_en),
        .rope_step     (rope_step),
        .kvrot_rd_en   (rope_kvrot_rd_en),
        .kvrot_rd_addr (rope_kvrot_rd_addr),
        .kvrot_rd_raw  (rope_kvrot_rd_raw),
        .kvrot_wr_en   (rope_kvrot_wr_en),
        .kvrot_wr_addr (rope_kvrot_wr_addr),
        .kvrot_wr_data (rope_kvrot_wr_data)
    );

    // ------------------------------------------------------------------
    // 5. Stage B KV 读地址生成器（与 msa2_mac_lane 精确同步，零硬件除法！）
    // ------------------------------------------------------------------
    logic [3:0] top_sc_tok;
    logic [2:0] top_sc_sub;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            top_sc_tok <= 4'd0;
            top_sc_sub <= 3'd0;
        end else if (comp_en && (comp_step < 9'd80)) begin
            if (top_sc_sub == 3'd4) begin
                top_sc_sub <= 3'd0;
                top_sc_tok <= top_sc_tok + 4'd1;
            end else begin
                top_sc_sub <= top_sc_sub + 3'd1;
            end
        end else if (!comp_en || (comp_step == 9'd0)) begin
            top_sc_tok <= 4'd0;
            top_sc_sub <= 3'd0;
        end
    end

    wire       top_sc_rot_rd = comp_en && (comp_step < 9'd80) && (top_sc_sub < 3'd2);
    wire       top_sc_nr_rd  = comp_en && (comp_step < 9'd80) && (top_sc_sub >= 3'd2);
    wire       top_va_nr_rd  = comp_en && (comp_step >= 9'd112) && (comp_step < 9'd160);
    wire [5:0] top_va_rel    = 6'(comp_step - 9'd112);
    wire [1:0] top_va_tile   = top_va_rel[5:4];
    wire [3:0] top_va_tok    = top_va_rel[3:0];

    wire [5:0] cons_kvrot_addr = {1'b0, top_sc_tok, top_sc_sub[0]};
    wire [5:0] cons_kvnr_addr  = top_va_nr_rd
        ? ({1'b0, top_va_tok, 1'b0} + {2'd0, top_va_tok} + {4'd0, top_va_tile})
        : ({1'b0, top_sc_tok, 1'b0} + {2'd0, top_sc_tok} + {3'd0, (top_sc_sub - 3'd2)});

    // Producer 写入地址（基于 1 拍打拍后的 kv_wr_beat_r）
    wire       prod_kvnr_wr  = kv_wr_vld_r && (kv_wr_beat_r[1:0] != 2'd0);
    wire       prod_kvrot_raw_wr = kv_wr_vld_r && (kv_wr_beat_r[1:0] == 2'd0);
    wire [3:0] prod_tok      = kv_wr_beat_r[5:2];
    wire [1:0] prod_nr_chunk = kv_wr_beat_r[1:0] - 2'd1;
    wire [5:0] prod_kvnr_addr  = {1'b0, prod_tok, 1'b0} + {2'd0, prod_tok} + {4'd0, prod_nr_chunk};
    wire [5:0] prod_kvrot_raw_addr = 6'd32 + {2'd0, prod_tok};

    // ------------------------------------------------------------------
    // 6. KV_NR Ping & Pong SRAM（8 KiB = 2 Banks × 2 × 64×256，512-bit 宽）
    //    KV_ROT Ping & Pong SRAM（12 KiB = 2 Banks × 3 × 64×256，768-bit 宽）
    // ------------------------------------------------------------------
    wire [511:0] kvnr_rd_b [0:1];

    genvar bk, s_i;
    generate
        for (bk = 0; bk < 2; bk = bk + 1) begin : gen_kv_bank
            // --- KV_NR Bank bk ---
            wire nr_wr_this = prod_kvnr_wr && (kv_wr_bank_r == bk[0]);
            wire nr_rd_this = kv_rd_bank_en[bk] && (top_sc_nr_rd || top_va_nr_rd);
            wire nr_ce      = nr_wr_this || nr_rd_this;
            wire nr_we      = nr_wr_this;
            wire [5:0] nr_addr = nr_wr_this ? prod_kvnr_addr : cons_kvnr_addr;

            for (s_i = 0; s_i < 2; s_i = s_i + 1) begin : gen_kvnr_mac
                sram_sp_wrapper #(
                    .DEPTH      (64),
                    .DATA_W     (256),
                    .FPGA_STYLE ("block")
                ) u_kvnr (
                    .clk     (clk),
                    .ce_in   (nr_ce),
                    .we_in   (nr_we),
                    .addr_in (nr_addr),
                    .wd_in   (kv_wr_data_r[s_i*256 +: 256]),
                    .rd_out  (kvnr_rd_b[bk][s_i*256 +: 256])
                );
            end

            // --- KV_ROT Bank bk ---
            wire rot_raw_wr_this  = prod_kvrot_raw_wr && (kv_wr_bank_r == bk[0]);
            wire rot_rope_wr_this = kv_wr_bank_en[bk] && rope_kvrot_wr_en;
            wire rot_rope_rd_this = kv_wr_bank_en[bk] && rope_kvrot_rd_en;
            wire rot_cons_rd_this = kv_rd_bank_en[bk] && top_sc_rot_rd;

            wire       rot_ce = rot_raw_wr_this || rot_rope_wr_this || rot_rope_rd_this || rot_cons_rd_this;
            wire       rot_we = rot_raw_wr_this || rot_rope_wr_this;
            wire [5:0] rot_addr = rot_raw_wr_this  ? prod_kvrot_raw_addr :
                                  rot_rope_wr_this ? rope_kvrot_wr_addr  :
                                  rot_rope_rd_this ? rope_kvrot_rd_addr  :
                                                     cons_kvrot_addr;
            wire [767:0] rot_wd = rot_raw_wr_this ? {256'd0, kv_wr_data_r} : rope_kvrot_wr_data;

            for (s_i = 0; s_i < 3; s_i = s_i + 1) begin : gen_kvrot_mac
                sram_sp_wrapper #(
                    .DEPTH      (64),
                    .DATA_W     (256),
                    .FPGA_STYLE ("block")
                ) u_kvrot (
                    .clk     (clk),
                    .ce_in   (rot_ce),
                    .we_in   (rot_we),
                    .addr_in (rot_addr),
                    .wd_in   (rot_wd[s_i*256 +: 256]),
                    .rd_out  (kvrot_rd_b[bk][s_i*256 +: 256])
                );
            end
        end
    endgenerate

    // 对齐 1 拍读延迟并共享 1 份 64 路 FP8 解码广播给全部 4 个计算通道！
    logic cons_rd_bank_d1;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) cons_rd_bank_d1 <= 1'b0;
        else if (kv_rd_bank_en[0] || kv_rd_bank_en[1]) cons_rd_bank_d1 <= kv_rd_bank_en[1];
    end

    wire [767:0] kvrot_bcast_q12 = cons_rd_bank_d1 ? kvrot_rd_b[1] : kvrot_rd_b[0];
    wire [511:0] kvnr_bcast_fp8  = cons_rd_bank_d1 ? kvnr_rd_b[1]  : kvnr_rd_b[0];

    // 共享 1 拍广播流水寄存器：隔离 10 颗 KV FakeRAM clk->Q 与 4 路 FP8 尾数-移位 MAC！
    // 直接广播紧凑 512-bit 原始 FP8（较旧版 2,368-bit 定点广播直省 1,856 FF 与全局布线）
    logic [767:0] kvrot_bcast_q12_r;
    logic [511:0] kvnr_bcast_fp8_r;
    always_ff @(posedge clk) begin
        kvrot_bcast_q12_r <= kvrot_bcast_q12;
        kvnr_bcast_fp8_r  <= kvnr_bcast_fp8;
    end

    // ------------------------------------------------------------------
    // 7. ML SRAM（1 KiB = 1 × 128×64）
    //    - Stage B step 82..85 读旧值 -> step 83..86 锁存至 4 个 lane（早于 step 87 使用）
    //    - Stage B step 108..111 写回新值
    //    - ST_OUT_DRAIN 期间由 msa2_out_drain 独占读
    // ------------------------------------------------------------------
    wire       drain_ml_rd_en;
    wire [6:0] drain_ml_rd_addr;
    wire [63:0] ml_rd_word;
    wire [63:0] lane_ml_new [0:P_H-1];

    wire       sb_ml_rd_en = comp_en && (!fold_first_page) && (comp_step >= 9'd82) && (comp_step < 9'd86);
    wire [1:0] sb_ml_rd_h  = 2'(comp_step - 9'd82);
    wire       sb_ml_wr_en = comp_en && (comp_step >= 9'd108) && (comp_step < 9'd112);
    wire [1:0] sb_ml_wr_h  = 2'(comp_step - 9'd108);

    wire       ml_ce   = out_drain_active ? drain_ml_rd_en   : (sb_ml_rd_en || sb_ml_wr_en);
    wire       ml_we   = out_drain_active ? 1'b0             : sb_ml_wr_en;
    wire [6:0] ml_addr = out_drain_active ? drain_ml_rd_addr :
                         sb_ml_wr_en      ? {comp_grp, sb_ml_wr_h} :
                                            {comp_grp, sb_ml_rd_h};
    wire [63:0] ml_wd  = lane_ml_new[sb_ml_wr_h];

    sram_sp_wrapper #(
        .DEPTH      (128),
        .DATA_W     (64),
        .FPGA_STYLE ("block")
    ) u_mlram (
        .clk     (clk),
        .ce_in   (ml_ce),
        .we_in   (ml_we),
        .addr_in (ml_addr),
        .wd_in   (ml_wd),
        .rd_out  (ml_rd_word)
    );

    logic       ml_rd_d1_en;
    logic [1:0] ml_rd_d1_h;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ml_rd_d1_en <= 1'b0;
            ml_rd_d1_h  <= 2'd0;
        end else begin
            ml_rd_d1_en <= sb_ml_rd_en;
            ml_rd_d1_h  <= sb_ml_rd_h;
        end
    end

    // ------------------------------------------------------------------
    // 8. 4 路统一共享 DSP-MAC 计算通道（msa2_mac_lane × 4 = 256 路 MAC）
    // ------------------------------------------------------------------
    wire [P_H*17-1:0] fold_gamma_flat;
    wire [P_H*5-1:0]  fold_ds_flat;
    wire [1:0]        fold_vbuf_head;
    wire [3:0]        fold_vbuf_beat;
    wire [511:0]      lane_vbuf_rd [0:P_H-1];

    genvar li;
    generate
        for (li = 0; li < P_H; li = li + 1) begin : gen_lane
            wire [16:0]       l_gam;
            wire signed [4:0] l_ds;

            msa2_mac_lane u_lane (
                .clk             (clk),
                .rst_n           (rst_n),
                .q_wr_en         (qf_d1_en && (qf_d1_lane == li[1:0])),
                .q_wr_buf_sel    (qf_d1_buf),
                .q_wr_beat       (qf_d1_beat),
                .q_wr_data       (qram_rd_512),
                .comp_en         (comp_en),
                .comp_buf_sel    (comp_buf_sel),
                .comp_step       (comp_step),
                .first_page      (fold_first_page),
                .kvrot_rd_q12    (kvrot_bcast_q12_r),
                .kvnr_rd_fp8     (kvnr_bcast_fp8_r),
                .ml_old_word     (ml_rd_word),
                .ml_old_load_en  (ml_rd_d1_en && (ml_rd_d1_h == li[1:0])),
                .ml_new_word     (lane_ml_new[li]),
                .fold_gamma_out  (l_gam),
                .fold_ds_out     (l_ds),
                .fold_vbuf_beat  (fold_vbuf_beat),
                .fold_vbuf_data  (lane_vbuf_rd[li])
            );

            assign fold_gamma_flat[li*17 +: 17] = l_gam;
            assign fold_ds_flat[li*5 +: 5]     = l_ds;
        end
    endgenerate

    // ------------------------------------------------------------------
    // 9. Stage C FA-2 BFP32 折叠引擎 + O_ACC SRAM（128 KiB = 4 × 2048×128，KV260 映射 URAM288）
    // ------------------------------------------------------------------
    wire         fold_oacc_ce, fold_oacc_we;
    wire [10:0]  fold_oacc_addr;
    wire [511:0] fold_oacc_wd;
    wire         drain_oacc_rd_en;
    wire [10:0]  drain_oacc_rd_addr;
    wire [511:0] oacc_rd_512;

    msa2_bfp_fold #(.P_H(P_H)) u_fold (
        .clk             (clk),
        .rst_n           (rst_n),
        .fold_en         (fold_en),
        .fold_grp        (fold_grp),
        .fold_step       (fold_step),
        .fold_first_page (fold_first_page),
        .fold_gamma_flat (fold_gamma_flat),
        .fold_ds_flat    (fold_ds_flat),
        .vbuf_rd_head    (fold_vbuf_head),
        .vbuf_rd_beat    (fold_vbuf_beat),
        .vbuf_rd_data    (lane_vbuf_rd[fold_vbuf_head]),
        .oacc_ce         (fold_oacc_ce),
        .oacc_we         (fold_oacc_we),
        .oacc_addr       (fold_oacc_addr),
        .oacc_wd         (fold_oacc_wd),
        .oacc_rd         (oacc_rd_512)
    );

    wire         oacc_ce   = out_drain_active ? drain_oacc_rd_en   : fold_oacc_ce;
    wire         oacc_we   = out_drain_active ? 1'b0               : fold_oacc_we;
    wire [10:0]  oacc_addr = out_drain_active ? drain_oacc_rd_addr : fold_oacc_addr;
    wire [511:0] oacc_wd   = fold_oacc_wd;

    genvar oi;
    generate
        for (oi = 0; oi < 4; oi = oi + 1) begin : gen_oacc
            sram_sp_wrapper #(
                .DEPTH      (2048),
                .DATA_W     (128),
                .FPGA_STYLE ("ultra")
            ) u_oacc (
                .clk     (clk),
                .ce_in   (oacc_ce),
                .we_in   (oacc_we),
                .addr_in (oacc_addr),
                .wd_in   (oacc_wd[oi*128 +: 128]),
                .rd_out  (oacc_rd_512[oi*128 +: 128])
            );
        end
    endgenerate

    // ------------------------------------------------------------------
    // 10. 端尾输出排空引擎（规格化倒数 + 16 路 FP16 RNE 打包 + AXI4-Stream 锁存）
    // ------------------------------------------------------------------
    msa2_out_drain #(
        .H_Q (H_Q)
    ) u_drain (
        .clk            (clk),
        .rst_n          (rst_n),
        .drain_active   (out_drain_active),
        .m_o_tready     (m_o_tready),
        .m_o_tvalid     (m_o_tvalid),
        .m_o_tlast      (m_o_tlast),
        .m_o_tdata      (m_o_tdata),
        .drain_all_done (drain_all_done),
        .ml_rd_en       (drain_ml_rd_en),
        .ml_rd_addr     (drain_ml_rd_addr),
        .ml_rd_data     (ml_rd_word),
        .oacc_rd_en     (drain_oacc_rd_en),
        .oacc_rd_addr   (drain_oacc_rd_addr),
        .oacc_rd_data   (oacc_rd_512)
    );

    wire _unused_ok = &{1'b0, unused_ctrl_valid, unused_ctrl_last, unused_out_fetch,
                        unused_out_hold, unused_out_beat, qfetch_step[7:4]};
endmodule

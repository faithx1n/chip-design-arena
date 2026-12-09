`timescale 1ns/1ps

// MSA2 主分支注意力核 V3（M4 生产对齐版：预旋转 E4M3 KV Cache + 13 颗 SRAM 宏 + BF16 输出）
//
// 相对 V2 的结构精简：
//   - 移除 s_kv_block_id / cfg_rope_freq 端口、msa2_rope_pipe 与 sin/cos LUT
//   - KV Ping-Pong 合并为单一 64×512-bit SRAM/Bank（2 Banks × 2 颗 64×256 = 4 颗宏，直省 6 颗 KV_ROT 宏与 3072 根 M4 引脚！）
//   - 4 × 64 路 MAC 统一为紧凑 AW=18 FP8 尾数-移位单元，Score 精确 Q9.9×Q9.9（64 拍），输出为 BF16 RNE
module msa2_attention #(
    parameter int H_Q = 128
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire [511:0] s_q_tdata,
    input  wire         s_q_tvalid,
    output wire         s_q_tready,
    input  wire         s_q_tlast,
    input  wire [511:0] s_kv_tdata,
    input  wire         s_kv_tvalid,
    output wire         s_kv_tready,
    input  wire         s_kv_tlast,
    input  wire         s_kv_tuser,
    output wire [511:0] m_o_tdata,
    output wire         m_o_tvalid,
    input  wire         m_o_tready,
    output wire         m_o_tlast
);
    localparam int P_H           = 4;
    localparam int N_GROUPS      = H_Q / P_H;            // 32
    localparam int GRP_W         = $clog2(N_GROUPS);     // 5
    localparam int Q_BEATS       = (H_Q * 256) / 64;     // 512
    localparam int KV_PAGE_BEATS = (16 * 256) / 64;      // 64
    localparam int O_BEATS       = (H_Q * 192 * 2) / 64; // 768

    // ------------------------------------------------------------------
    // 1. 纯控制通路主控 FSM
    // ------------------------------------------------------------------
    wire       qram_wr_en_c;
    wire [8:0] qram_wr_addr_c;
    wire [1:0] kv_wr_bank_en, kv_rd_bank_en;
    wire       kv_beat_fire;
    wire [5:0] kv_beat_idx;

    wire             qfetch_en, qfetch_buf_sel;
    wire [GRP_W-1:0] qfetch_grp;
    wire [7:0]       qfetch_step;

    wire             comp_en, comp_buf_sel;
    wire [GRP_W-1:0] comp_grp;
    wire [8:0]       comp_step;

    wire             fold_en, fold_first_page;
    wire [GRP_W-1:0] fold_grp;
    wire [7:0]       fold_step;

    wire       out_drain_active, drain_all_done;
    wire       unused_ctrl_valid, unused_ctrl_last, unused_out_fetch, unused_out_hold;
    wire [9:0] unused_out_beat;

    msa2_ctrl_fsm #(
        .H_Q           (H_Q),
        .P_H           (P_H),
        .Q_BEATS       (Q_BEATS),
        .KV_PAGE_BEATS (KV_PAGE_BEATS),
        .O_BEATS       (O_BEATS),
        .Q_FETCH_CYC   (16),
        .COMP_CYC      (149),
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
    // 2. 1 拍输入寄存（隔离顶层 IO 与 SRAM 宏 Hold/Setup）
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
    wire         qram_ce   = q_wr_vld_r || qfetch_en;
    wire         qram_we   = q_wr_vld_r;
    wire [8:0]   qram_addr = q_wr_vld_r ? q_wr_addr_r : {qfetch_grp, qfetch_step[3:0]};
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

    logic       qf_d1_en;
    logic [1:0] qf_d1_lane;
    logic [1:0] qf_d1_beat;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            qf_d1_en   <= 1'b0;
            qf_d1_lane <= 2'd0;
            qf_d1_beat <= 2'd0;
        end else begin
            qf_d1_en   <= qfetch_en;
            qf_d1_lane <= qfetch_step[3:2];
            qf_d1_beat <= qfetch_step[1:0];
        end
    end

    // ------------------------------------------------------------------
    // 4. 统一 KV Ping & Pong SRAM（8 KiB = 2 Banks × 2 × 64×256，100% 容量利用！）
    //    地址即 {tok[3:0], chunk[1:0]}：
    //      - Producer 写: kv_wr_beat_r[5:0]（直连线性地址，零算术！）
    //      - Score 读   : comp_step[5:0]（step 0..63，读全部 4 chunks = 256 维 K）
    //      - V-Accum 读 : {va_tok[3:0], va_tile[1:0] + 2'd1}（step 96..143，读 chunks 1..3 = 192 维 V）
    // ------------------------------------------------------------------
    wire       top_sc_rd   = comp_en && (comp_step < 9'd64);
    wire       top_va_rd   = comp_en && (comp_step >= 9'd96) && (comp_step < 9'd144);
    wire [5:0] top_va_rel  = 6'(comp_step - 9'd96);
    wire [1:0] top_va_tile = top_va_rel[5:4];
    wire [3:0] top_va_tok  = top_va_rel[3:0];

    wire [5:0] cons_kv_addr = top_va_rd ? {top_va_tok, (top_va_tile + 2'd1)} : comp_step[5:0];
    wire [511:0] kv_rd_b [0:1];

    genvar bk, s_i;
    generate
        for (bk = 0; bk < 2; bk = bk + 1) begin : gen_kv_bank
            wire kv_wr_this = kv_wr_vld_r && (kv_wr_bank_r == bk[0]);
            wire kv_rd_this = kv_rd_bank_en[bk] && (top_sc_rd || top_va_rd);
            wire kv_ce      = kv_wr_this || kv_rd_this;
            wire kv_we      = kv_wr_this;
            wire [5:0] kv_addr = kv_wr_this ? kv_wr_beat_r : cons_kv_addr;

            for (s_i = 0; s_i < 2; s_i = s_i + 1) begin : gen_kv_mac
                sram_sp_wrapper #(
                    .DEPTH      (64),
                    .DATA_W     (256),
                    .FPGA_STYLE ("block")
                ) u_kv (
                    .clk     (clk),
                    .ce_in   (kv_ce),
                    .we_in   (kv_we),
                    .addr_in (kv_addr),
                    .wd_in   (kv_wr_data_r[s_i*256 +: 256]),
                    .rd_out  (kv_rd_b[bk][s_i*256 +: 256])
                );
            end
        end
    endgenerate

    logic cons_rd_bank_d1;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) cons_rd_bank_d1 <= 1'b0;
        else if (kv_rd_bank_en[0] || kv_rd_bank_en[1]) cons_rd_bank_d1 <= kv_rd_bank_en[1];
    end

    // 单一 512-bit 紧凑 FP8 广播流水寄存器（较 V2 省去 768-bit kvrot 广播寄存器与布线！）
    wire [511:0] kv_bcast_fp8 = cons_rd_bank_d1 ? kv_rd_b[1] : kv_rd_b[0];
    logic [511:0] kv_bcast_fp8_r;
    always_ff @(posedge clk) begin
        kv_bcast_fp8_r <= kv_bcast_fp8;
    end

    // ------------------------------------------------------------------
    // 5. ML SRAM（1 KiB = 1 × 128×64）
    //    - Stage B step 66..69 读旧值 -> step 67..70 锁存至 4 个 lane（早于 step 71 使用）
    //    - Stage B step 92..95 写回新值
    // ------------------------------------------------------------------
    wire        drain_ml_rd_en;
    wire [6:0]  drain_ml_rd_addr;
    wire [63:0] ml_rd_word;
    wire [63:0] lane_ml_new [0:P_H-1];

    wire       sb_ml_rd_en = comp_en && (!fold_first_page) && (comp_step >= 9'd66) && (comp_step < 9'd70);
    wire [1:0] sb_ml_rd_h  = 2'(comp_step - 9'd66);
    wire       sb_ml_wr_en = comp_en && (comp_step >= 9'd92) && (comp_step < 9'd96);
    wire [1:0] sb_ml_wr_h  = 2'(comp_step - 9'd92);

    wire        ml_ce   = out_drain_active ? drain_ml_rd_en   : (sb_ml_rd_en || sb_ml_wr_en);
    wire        ml_we   = out_drain_active ? 1'b0             : sb_ml_wr_en;
    wire [6:0]  ml_addr = out_drain_active ? drain_ml_rd_addr :
                          sb_ml_wr_en      ? {comp_grp, sb_ml_wr_h} :
                                             {comp_grp, sb_ml_rd_h};
    wire [63:0] ml_wd   = lane_ml_new[sb_ml_wr_h];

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
    // 6. 4 路统一共享 FP8 尾数-移位计算通道（4 × 64 = 256 路 MAC，单缓冲 q_buf，可层次化硬化为 Macro）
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
                .clk            (clk),
                .rst_n          (rst_n),
                .q_wr_en        (qf_d1_en && (qf_d1_lane == li[1:0])),
                .q_wr_beat      (qf_d1_beat),
                .q_wr_data      (qram_rd_512),
                .comp_en        (comp_en),
                .comp_step      (comp_step),
                .first_page     (fold_first_page),
                .kv_rd_fp8      (kv_bcast_fp8_r),
                .ml_old_word    (ml_rd_word),
                .ml_old_load_en (ml_rd_d1_en && (ml_rd_d1_h == li[1:0])),
                .ml_new_word    (lane_ml_new[li]),
                .fold_gamma_out (l_gam),
                .fold_ds_out    (l_ds),
                .fold_vbuf_beat (fold_vbuf_beat),
                .fold_vbuf_data (lane_vbuf_rd[li])
            );

            assign fold_gamma_flat[li*17 +: 17] = l_gam;
            assign fold_ds_flat[li*5 +: 5]      = l_ds;
        end
    endgenerate

    // ------------------------------------------------------------------
    // 7. Stage C Tile-Major FA-2 BFP32 折叠引擎 + O_ACC SRAM（128 KiB = 4 × 2048×128）
    // ------------------------------------------------------------------
    wire         fold_oacc_ce, fold_oacc_we;
    wire [10:0]  fold_oacc_addr;
    wire [511:0] fold_oacc_wd;
    wire         drain_oacc_rd_en;
    wire [10:0]  drain_oacc_rd_addr;
    wire [511:0] oacc_rd_512;

    msa2_bfp_fold #(.P_H(P_H), .GRP_W(GRP_W)) u_fold (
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
    // 8. 端尾输出排空引擎（规格化倒数 + 16 路 BF16 RNE 打包 + AXI4-Stream 锁存）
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
                        unused_out_hold, unused_out_beat, qfetch_step[7:4],
                        qfetch_buf_sel, comp_buf_sel, kv_wr_bank_en[0]};
endmodule

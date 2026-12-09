`timescale 1ns/1ps

// V3 FPV-01 ~ FPV-04: msa2_ctrl_fsm（无 RoPE 版）无界形式化证明
module fpv_ctrl_fsm #(
    parameter int H_Q           = 8,
    parameter int P_H           = 4,
    parameter int Q_BEATS       = 2,
    parameter int KV_PAGE_BEATS = 2,
    parameter int O_BEATS       = 2,
    parameter int Q_FETCH_CYC   = 2,
    parameter int COMP_CYC      = 3,
    parameter int FOLD_CYC      = 2,
    parameter int OUT_HEAD_LAT  = 1
) (
    input wire clk,
    input wire rst_n,
    input wire s_q_tvalid,
    input wire s_q_tlast,
    input wire s_kv_tvalid,
    input wire s_kv_tlast,
    input wire s_kv_tuser,
    input wire m_o_tready
);
    localparam int Q_AW     = (Q_BEATS > 1) ? $clog2(Q_BEATS) : 1;
    localparam int KV_BW    = (KV_PAGE_BEATS > 1) ? $clog2(KV_PAGE_BEATS) : 1;
    localparam int O_BW     = (O_BEATS > 1) ? $clog2(O_BEATS) : 1;
    localparam int N_GROUPS = H_Q / P_H;
    localparam int GRP_W    = (N_GROUPS > 1) ? $clog2(N_GROUPS) : 1;

    wire             s_q_tready, s_kv_tready;
    wire             m_o_tvalid, m_o_tlast;
    wire             qram_wr_en;
    wire [Q_AW-1:0]  qram_wr_addr;
    wire [1:0]       kv_wr_bank_en, kv_rd_bank_en;
    wire             kv_beat_fire;
    wire [KV_BW-1:0] kv_beat_idx;
    wire             qfetch_en, qfetch_buf_sel;
    wire [GRP_W-1:0] qfetch_grp;
    wire [7:0]       qfetch_step;
    wire             comp_en, comp_buf_sel;
    wire [GRP_W-1:0] comp_grp;
    wire [8:0]       comp_step;
    wire             fold_en, fold_first_page;
    wire [GRP_W-1:0] fold_grp;
    wire [7:0]       fold_step;
    wire             out_fetch_en, out_hold_data;
    wire [O_BW-1:0]  out_fetch_beat;

    msa2_ctrl_fsm #(
        .H_Q           (H_Q),
        .P_H           (P_H),
        .Q_BEATS       (Q_BEATS),
        .KV_PAGE_BEATS (KV_PAGE_BEATS),
        .O_BEATS       (O_BEATS),
        .Q_FETCH_CYC   (Q_FETCH_CYC),
        .COMP_CYC      (COMP_CYC),
        .FOLD_CYC      (FOLD_CYC),
        .OUT_HEAD_LAT  (OUT_HEAD_LAT)
    ) u_dut (
        .clk             (clk),
        .rst_n           (rst_n),
        .s_q_tvalid      (s_q_tvalid),
        .s_q_tready      (s_q_tready),
        .s_q_tlast       (s_q_tlast),
        .s_kv_tvalid     (s_kv_tvalid),
        .s_kv_tready     (s_kv_tready),
        .s_kv_tlast      (s_kv_tlast),
        .s_kv_tuser      (s_kv_tuser),
        .m_o_tvalid      (m_o_tvalid),
        .m_o_tready      (m_o_tready),
        .m_o_tlast       (m_o_tlast),
        .qram_wr_en      (qram_wr_en),
        .qram_wr_addr    (qram_wr_addr),
        .kv_wr_bank_en   (kv_wr_bank_en),
        .kv_beat_fire    (kv_beat_fire),
        .kv_beat_idx     (kv_beat_idx),
        .kv_rd_bank_en   (kv_rd_bank_en),
        .qfetch_en       (qfetch_en),
        .qfetch_grp      (qfetch_grp),
        .qfetch_step     (qfetch_step),
        .qfetch_buf_sel  (qfetch_buf_sel),
        .comp_en         (comp_en),
        .comp_grp        (comp_grp),
        .comp_step       (comp_step),
        .comp_buf_sel    (comp_buf_sel),
        .fold_en         (fold_en),
        .fold_grp        (fold_grp),
        .fold_step       (fold_step),
        .fold_first_page (fold_first_page),
        .out_drain_active(),
        .out_ext_done    (1'b0),
        .out_fetch_en    (out_fetch_en),
        .out_fetch_beat  (out_fetch_beat),
        .out_hold_data   (out_hold_data)
    );

    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
        else               assume(rst_n);
    end

    reg [10:0] obs_q_cnt        = 11'd0;
    reg [7:0]  obs_kv_beat      = 8'd0;
    reg [10:0] obs_o_cnt        = 11'd0;
    reg        obs_kv_last_seen = 1'b0;
    reg [2:0]  obs_queries_done = 3'd0;
    reg        prev_o_stall     = 1'b0;
    reg        prev_o_tlast     = 1'b0;
    reg        prev_rst_n       = 1'b0;
    reg        saw_o_backpress  = 1'b0;
    reg        saw_pp_overlap   = 1'b0;

    wire q_hs  = s_q_tvalid  && s_q_tready;
    wire kv_hs = s_kv_tvalid && s_kv_tready;
    wire o_hs  = m_o_tvalid  && m_o_tready;

    always @(posedge clk) begin
        prev_rst_n <= rst_n;
        if (!rst_n) begin
            obs_q_cnt        <= 11'd0;
            obs_kv_beat      <= 8'd0;
            obs_o_cnt        <= 11'd0;
            obs_kv_last_seen <= 1'b0;
            obs_queries_done <= 3'd0;
            prev_o_stall     <= 1'b0;
            prev_o_tlast     <= 1'b0;
            saw_o_backpress  <= 1'b0;
            saw_pp_overlap   <= 1'b0;
        end else begin
            prev_o_stall <= m_o_tvalid && (!m_o_tready);
            prev_o_tlast <= m_o_tlast;
            if (m_o_tvalid && !m_o_tready) saw_o_backpress <= 1'b1;
            if ((kv_wr_bank_en[0] && kv_rd_bank_en[1]) || (kv_wr_bank_en[1] && kv_rd_bank_en[0])) begin
                saw_pp_overlap <= 1'b1;
            end
            if (q_hs) begin
                if (obs_q_cnt == 11'(Q_BEATS - 1)) obs_q_cnt <= 11'd0;
                else                               obs_q_cnt <= obs_q_cnt + 11'd1;
            end
            if (kv_hs) begin
                if (obs_kv_beat == 8'(KV_PAGE_BEATS - 1)) begin
                    obs_kv_beat <= 8'd0;
                    if (s_kv_tuser) obs_kv_last_seen <= 1'b1;
                end else begin
                    obs_kv_beat <= obs_kv_beat + 8'd1;
                end
            end
            if (o_hs) begin
                if (obs_o_cnt == 11'(O_BEATS - 1)) begin
                    obs_o_cnt        <= 11'd0;
                    obs_kv_last_seen <= 1'b0;
                    if (obs_queries_done < 3'd7) obs_queries_done <= obs_queries_done + 3'd1;
                end else begin
                    obs_o_cnt <= obs_o_cnt + 11'd1;
                end
            end
        end
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            assert(m_o_tvalid    == 1'b0);
            assert(m_o_tlast     == 1'b0);
            assert(s_q_tready    == 1'b0);
            assert(s_kv_tready   == 1'b0);
            assert(qram_wr_en    == 1'b0);
            assert(kv_wr_bank_en == 2'b00);
            assert(kv_rd_bank_en == 2'b00);
        end else begin
            if (f_past_valid && !prev_rst_n) assert(m_o_tvalid == 1'b0);
            assert(!m_o_tlast || m_o_tvalid);
            if (prev_o_stall) begin
                assert(m_o_tvalid == 1'b1);
                assert(m_o_tlast  == prev_o_tlast);
            end
            if (out_hold_data) assert(!out_fetch_en);
            if (m_o_tvalid) begin
                assert(obs_kv_last_seen == 1'b1);
                assert(m_o_tlast == (obs_o_cnt == 11'(O_BEATS - 1)));
            end
            assert(!(s_q_tready && s_kv_tready));
            assert(!(s_q_tready && m_o_tvalid));
            assert(!(s_kv_tready && m_o_tvalid));
            assert(!(kv_wr_bank_en[0] && kv_rd_bank_en[0]));
            assert(!(kv_wr_bank_en[1] && kv_rd_bank_en[1]));
            assert(!(kv_wr_bank_en[0] && kv_wr_bank_en[1]));
            assert(!(kv_rd_bank_en[0] && kv_rd_bank_en[1]));
            assert(!(qfetch_en && comp_en && (qfetch_buf_sel == comp_buf_sel)));
            if (qfetch_en) assert({1'b0, qfetch_grp} < (GRP_W+1)'(N_GROUPS));
            if (comp_en)   assert({1'b0, comp_grp}   < (GRP_W+1)'(N_GROUPS));
            if (fold_en)   assert({1'b0, fold_grp}   < (GRP_W+1)'(N_GROUPS));

            cover(obs_queries_done == 3'd1);
            cover(obs_queries_done == 3'd1 && saw_o_backpress);
            cover(obs_queries_done == 3'd1 && saw_pp_overlap);
            cover(obs_queries_done == 3'd2);
        end
    end
endmodule

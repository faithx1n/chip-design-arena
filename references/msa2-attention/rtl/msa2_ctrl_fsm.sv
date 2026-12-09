`timescale 1ns/1ps

// V3 纯控制通路主控 FSM（移除 ING_ROPE，预旋转 E4M3 KV 直入 Ping-Pong SRAM，保留全量无界 FPV 不变量）
module msa2_ctrl_fsm #(
    parameter int H_Q           = 128,
    parameter int P_H           = 4,
    parameter int Q_BEATS       = 512,   // H_Q * 256 / 64
    parameter int KV_PAGE_BEATS = 64,    // 16 * 256 / 64
    parameter int O_BEATS       = 768,   // H_Q * 192 * 2 / 64
    parameter int Q_FETCH_CYC   = 16,    // P_H * 4 拍 Q 加载
    parameter int COMP_CYC      = 149,   // Score(68) + Smax/Exp/BFP(24) + V_acc(52) + Pipe/Handoff(5)
    parameter int FOLD_CYC      = 144,   // P_H * 12 字 × 3 拍/字 = 144 拍 <= COMP_CYC
    parameter int OUT_HEAD_LAT  = 2,
    parameter bit USE_EXT_DRAIN = 1'b0,
    parameter int Q_AW          = (Q_BEATS > 1) ? $clog2(Q_BEATS) : 1,
    parameter int KV_BW         = (KV_PAGE_BEATS > 1) ? $clog2(KV_PAGE_BEATS) : 1,
    parameter int O_BW          = (O_BEATS > 1) ? $clog2(O_BEATS) : 1,
    parameter int N_GROUPS      = H_Q / P_H,
    parameter int GRP_W         = (N_GROUPS > 1) ? $clog2(N_GROUPS) : 1
) (
    input  wire              clk,
    input  wire              rst_n,

    // 顶层 AXI4-Stream 控制端口
    input  wire              s_q_tvalid,
    output wire              s_q_tready,
    input  wire              s_q_tlast,

    input  wire              s_kv_tvalid,
    output wire              s_kv_tready,
    input  wire              s_kv_tlast,
    input  wire              s_kv_tuser,

    output logic             m_o_tvalid,
    input  wire              m_o_tready,
    output logic             m_o_tlast,

    // Q SRAM 写控制
    output wire              qram_wr_en,
    output wire [Q_AW-1:0]   qram_wr_addr,

    // KV Ping-Pong Producer 写控制（2 个独立单端口 Bank：0=Ping, 1=Pong）
    output wire [1:0]        kv_wr_bank_en,
    output wire              kv_beat_fire,
    output wire [KV_BW-1:0]  kv_beat_idx,

    // KV Ping-Pong Consumer 读控制
    output wire [1:0]        kv_rd_bank_en,

    // 组间 3 级大流水控制信号
    output logic             qfetch_en,
    output logic [GRP_W-1:0] qfetch_grp,
    output logic [7:0]       qfetch_step,
    output logic             qfetch_buf_sel,

    output logic             comp_en,
    output logic [GRP_W-1:0] comp_grp,
    output logic [8:0]       comp_step,
    output logic             comp_buf_sel,

    output logic             fold_en,
    output logic [GRP_W-1:0] fold_grp,
    output logic [7:0]       fold_step,
    output logic             fold_first_page,

    // 输出阶段控制
    output wire              out_drain_active,
    input  wire              out_ext_done,
    output wire              out_fetch_en,
    output wire [O_BW-1:0]   out_fetch_beat,
    output wire              out_hold_data
);
    localparam [1:0] ST_RESET     = 2'd0;
    localparam [1:0] ST_Q_RECV    = 2'd1;
    localparam [1:0] ST_KV_RUN    = 2'd2;
    localparam [1:0] ST_OUT_DRAIN = 2'd3;

    localparam [1:0] PG_IDLE      = 2'd0;
    localparam [1:0] PG_PREFETCH  = 2'd1;
    localparam [1:0] PG_PIPE      = 2'd2;
    localparam [1:0] PG_TAIL_FOLD = 2'd3;

    localparam int O_BEATS_PER_HEAD = O_BEATS / H_Q;
    // 单缓冲 q_buf 安全发射窗口：Score 最晚在 comp_step=65 读完 q_buf，
    // 全尺寸下（COMP_CYC=149）延迟至 slot_cyc=80..95 发射 Q_FETCH，留足 +15/+53 拍安全裕度，直省 8,192 FF！
    localparam int QF_START = (COMP_CYC > (Q_FETCH_CYC + 68)) ? 80 : 0;

    (* fsm_encoding = "none" *)
    logic [1:0] q_state;
    logic [1:0] pg_state;

    logic [Q_AW-1:0]  q_beat_cnt;
    logic [KV_BW-1:0] kv_beat_cnt;

    logic [1:0]       bank_full;
    logic [1:0]       bank_is_last;
    logic             wr_bank;
    logic             rd_bank;
    logic             last_page_seen;
    logic             first_page;

    logic [GRP_W:0]   slot_idx;
    logic [8:0]       slot_cyc;

    logic [O_BW-1:0]  out_issue_cnt;
    logic             out_issue_done;
    logic [O_BW-1:0]  out_sent_cnt;
    logic [4:0]       out_head_wait;
    logic [3:0]       out_sub_beat;

    // ------------------------------------------------------------------
    // 组合握手与端口驱动
    // ------------------------------------------------------------------
    assign s_q_tready  = (q_state == ST_Q_RECV);
    wire   q_fire      = s_q_tvalid && s_q_tready;
    wire   q_last_beat = q_fire && (q_beat_cnt == Q_AW'(Q_BEATS - 1));

    assign qram_wr_en   = q_fire;
    assign qram_wr_addr = q_beat_cnt;

    assign s_kv_tready  = (q_state == ST_KV_RUN) && (!last_page_seen) && (!bank_full[wr_bank]);
    assign kv_beat_fire = s_kv_tvalid && s_kv_tready;
    assign kv_beat_idx  = kv_beat_cnt;
    wire   kv_page_last = kv_beat_fire && (kv_beat_cnt == KV_BW'(KV_PAGE_BEATS - 1));

    assign kv_wr_bank_en[0] = kv_beat_fire && (wr_bank == 1'b0);
    assign kv_wr_bank_en[1] = kv_beat_fire && (wr_bank == 1'b1);

    wire comp_active_w = (q_state == ST_KV_RUN) && (pg_state == PG_PIPE) && (slot_cyc < 9'(COMP_CYC));
    assign kv_rd_bank_en[0] = comp_active_w && (rd_bank == 1'b0);
    assign kv_rd_bank_en[1] = comp_active_w && (rd_bank == 1'b1);

    // ------------------------------------------------------------------
    // 组间 3 级大流水控制译码
    // ------------------------------------------------------------------
    always_comb begin
        qfetch_en       = 1'b0;
        qfetch_grp      = {GRP_W{1'b0}};
        qfetch_step     = 8'd0;
        qfetch_buf_sel  = 1'b0;

        comp_en         = 1'b0;
        comp_grp        = {GRP_W{1'b0}};
        comp_step       = 9'd0;
        comp_buf_sel    = 1'b0;

        fold_en         = 1'b0;
        fold_grp        = {GRP_W{1'b0}};
        fold_step       = 8'd0;
        fold_first_page = first_page;

        if (q_state == ST_KV_RUN) begin
            case (pg_state)
                PG_PREFETCH: begin
                    qfetch_en      = (slot_cyc < 9'(Q_FETCH_CYC));
                    qfetch_grp     = {GRP_W{1'b0}};
                    qfetch_step    = slot_cyc[7:0];
                    qfetch_buf_sel = 1'b0;
                end
                PG_PIPE: begin
                    comp_en      = (slot_cyc < 9'(COMP_CYC));
                    comp_grp     = GRP_W'(slot_idx - {{GRP_W{1'b0}}, 1'b1});
                    comp_step    = slot_cyc;
                    comp_buf_sel = comp_grp[0];

                    if (slot_idx < (GRP_W+1)'(N_GROUPS)) begin
                        qfetch_en      = (slot_cyc >= 9'(QF_START)) && (slot_cyc < 9'(QF_START + Q_FETCH_CYC));
                        qfetch_grp     = slot_idx[GRP_W-1:0];
                        qfetch_step    = qfetch_en ? 8'(slot_cyc - 9'(QF_START)) : 8'd0;
                        qfetch_buf_sel = slot_idx[0];
                    end

                    if (slot_idx >= (GRP_W+1)'(2)) begin
                        fold_en   = (slot_cyc < 9'(FOLD_CYC));
                        fold_grp  = GRP_W'(slot_idx - (GRP_W+1)'(2));
                        fold_step = slot_cyc[7:0];
                    end
                end
                PG_TAIL_FOLD: begin
                    fold_en   = (slot_cyc < 9'(FOLD_CYC));
                    fold_grp  = GRP_W'(N_GROUPS - 1);
                    fold_step = slot_cyc[7:0];
                end
                default: begin
                end
            endcase
        end
    end

    assign out_drain_active = (q_state == ST_OUT_DRAIN);
    assign out_hold_data    = m_o_tvalid && (!m_o_tready);
    wire   out_can_push     = (q_state == ST_OUT_DRAIN) && (!USE_EXT_DRAIN) && (!out_issue_done) &&
                              (!out_hold_data) && (out_head_wait == 5'd0);
    assign out_fetch_en     = out_can_push;
    assign out_fetch_beat   = out_issue_cnt;

    wire   o_fire           = m_o_tvalid && m_o_tready;
    wire   o_last_fire      = USE_EXT_DRAIN ? out_ext_done : (o_fire && m_o_tlast);

    wire   page_comp_done   = (q_state == ST_KV_RUN) && (pg_state == PG_TAIL_FOLD) &&
                              (slot_cyc == 9'(FOLD_CYC - 1));

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            q_state        <= ST_RESET;
            pg_state       <= PG_IDLE;
            q_beat_cnt     <= {Q_AW{1'b0}};
            kv_beat_cnt    <= {KV_BW{1'b0}};
            bank_full      <= 2'b00;
            bank_is_last   <= 2'b00;
            wr_bank        <= 1'b0;
            rd_bank        <= 1'b0;
            last_page_seen <= 1'b0;
            first_page     <= 1'b1;
            slot_idx       <= {(GRP_W+1){1'b0}};
            slot_cyc       <= 9'd0;
            m_o_tvalid     <= 1'b0;
            m_o_tlast      <= 1'b0;
            out_issue_cnt  <= {O_BW{1'b0}};
            out_issue_done <= 1'b0;
            out_sent_cnt   <= {O_BW{1'b0}};
            out_head_wait  <= 5'd0;
            out_sub_beat   <= 4'd0;
        end else begin
            case (q_state)
                ST_RESET: begin
                    q_state    <= ST_Q_RECV;
                    m_o_tvalid <= 1'b0;
                    m_o_tlast  <= 1'b0;
                end

                ST_Q_RECV: begin
                    m_o_tvalid <= 1'b0;
                    m_o_tlast  <= 1'b0;
                    if (q_fire) begin
                        if (q_last_beat) begin
                            q_beat_cnt     <= {Q_AW{1'b0}};
                            q_state        <= ST_KV_RUN;
                            pg_state       <= PG_IDLE;
                            kv_beat_cnt    <= {KV_BW{1'b0}};
                            bank_full      <= 2'b00;
                            bank_is_last   <= 2'b00;
                            wr_bank        <= 1'b0;
                            rd_bank        <= 1'b0;
                            last_page_seen <= 1'b0;
                            first_page     <= 1'b1;
                            slot_idx       <= {(GRP_W+1){1'b0}};
                            slot_cyc       <= 9'd0;
                        end else begin
                            q_beat_cnt <= q_beat_cnt + {{(Q_AW-1){1'b0}}, 1'b1};
                        end
                    end
                end

                ST_KV_RUN: begin
                    // (A) Producer：预旋转 KV 64 拍直收即就绪（零 RoPE 排空等待！）
                    if (kv_beat_fire) begin
                        if (kv_page_last) begin
                            kv_beat_cnt           <= {KV_BW{1'b0}};
                            bank_full[wr_bank]    <= 1'b1;
                            bank_is_last[wr_bank] <= s_kv_tuser;
                            last_page_seen        <= last_page_seen | s_kv_tuser;
                            wr_bank               <= ~wr_bank;
                        end else begin
                            kv_beat_cnt <= kv_beat_cnt + {{(KV_BW-1){1'b0}}, 1'b1};
                        end
                    end

                    // (B) Consumer：组间 3 级大流水计算
                    case (pg_state)
                        PG_IDLE: begin
                            if (bank_full[rd_bank]) begin
                                pg_state <= PG_PREFETCH;
                                slot_idx <= {(GRP_W+1){1'b0}};
                                slot_cyc <= 9'd0;
                            end
                        end
                        PG_PREFETCH: begin
                            if (slot_cyc == 9'(Q_FETCH_CYC - 1)) begin
                                pg_state <= PG_PIPE;
                                slot_idx <= (GRP_W+1)'(1);
                                slot_cyc <= 9'd0;
                            end else begin
                                slot_cyc <= slot_cyc + 9'd1;
                            end
                        end
                        PG_PIPE: begin
                            if (slot_cyc == 9'(COMP_CYC - 1)) begin
                                slot_cyc <= 9'd0;
                                if (slot_idx == (GRP_W+1)'(N_GROUPS)) begin
                                    pg_state <= PG_TAIL_FOLD;
                                end else begin
                                    slot_idx <= slot_idx + (GRP_W+1)'(1);
                                end
                            end else begin
                                slot_cyc <= slot_cyc + 9'd1;
                            end
                        end
                        PG_TAIL_FOLD: begin
                            if (page_comp_done) begin
                                slot_cyc           <= 9'd0;
                                bank_full[rd_bank] <= 1'b0;
                                first_page         <= 1'b0;
                                rd_bank            <= ~rd_bank;
                                pg_state           <= PG_IDLE;
                                if (bank_is_last[rd_bank]) begin
                                    q_state        <= ST_OUT_DRAIN;
                                    out_issue_cnt  <= {O_BW{1'b0}};
                                    out_issue_done <= 1'b0;
                                    out_sent_cnt   <= {O_BW{1'b0}};
                                    out_head_wait  <= 5'(OUT_HEAD_LAT);
                                    out_sub_beat   <= 4'd0;
                                    m_o_tvalid     <= 1'b0;
                                    m_o_tlast      <= 1'b0;
                                end
                            end else begin
                                slot_cyc <= slot_cyc + 9'd1;
                            end
                        end
                        default: pg_state <= PG_IDLE;
                    endcase
                end

                ST_OUT_DRAIN: begin
                    if (out_head_wait != 5'd0 && !out_hold_data) begin
                        out_head_wait <= out_head_wait - 5'd1;
                    end

                    if (out_can_push) begin
                        m_o_tvalid   <= 1'b1;
                        m_o_tlast    <= (out_issue_cnt == O_BW'(O_BEATS - 1));
                        out_sent_cnt <= out_issue_cnt;
                        if (out_issue_cnt == O_BW'(O_BEATS - 1)) begin
                            out_issue_done <= 1'b1;
                        end else begin
                            out_issue_cnt <= out_issue_cnt + {{(O_BW-1){1'b0}}, 1'b1};
                            if (out_sub_beat == 4'(O_BEATS_PER_HEAD - 1)) begin
                                out_sub_beat  <= 4'd0;
                                out_head_wait <= 5'(OUT_HEAD_LAT);
                            end else begin
                                out_sub_beat  <= out_sub_beat + 4'd1;
                            end
                        end
                    end else if (o_fire) begin
                        m_o_tvalid <= 1'b0;
                        m_o_tlast  <= 1'b0;
                    end

                    if (o_last_fire) begin
                        q_state        <= ST_Q_RECV;
                        q_beat_cnt     <= {Q_AW{1'b0}};
                        kv_beat_cnt    <= {KV_BW{1'b0}};
                        bank_full      <= 2'b00;
                        bank_is_last   <= 2'b00;
                        wr_bank        <= 1'b0;
                        rd_bank        <= 1'b0;
                        last_page_seen <= 1'b0;
                        first_page     <= 1'b1;
                        m_o_tvalid     <= 1'b0;
                        m_o_tlast      <= 1'b0;
                        out_issue_cnt  <= {O_BW{1'b0}};
                        out_issue_done <= 1'b0;
                        out_sent_cnt   <= {O_BW{1'b0}};
                    end
                end

                default: q_state <= ST_Q_RECV;
            endcase
        end
    end

    wire _unused_ok = &{1'b0, s_q_tlast, s_kv_tlast, out_sent_cnt, out_ext_done};

`ifdef FORMAL
`ifdef FPV_TOP_ASSUME_RST
    reg f_past_valid_m = 1'b0;
    always @(posedge clk) f_past_valid_m <= 1'b1;
    always @(*) begin
        if (!f_past_valid_m) assume(!rst_n);
        else                 assume(rst_n);
    end
`endif
    always @(posedge clk) begin
        if (!rst_n) begin
            assert(q_state       == ST_RESET);
            assert(m_o_tvalid    == 1'b0);
            assert(m_o_tlast     == 1'b0);
            assert(s_q_tready    == 1'b0);
            assert(s_kv_tready   == 1'b0);
            assert(qram_wr_en    == 1'b0);
            assert(kv_wr_bank_en == 2'b00);
            assert(kv_rd_bank_en == 2'b00);
        end else begin
            assert(!(kv_wr_bank_en[0] && kv_rd_bank_en[0]));
            assert(!(kv_wr_bank_en[1] && kv_rd_bank_en[1]));
            assert(!(qfetch_en && comp_en && (qfetch_buf_sel == comp_buf_sel)));
            if (QF_START >= 80) begin
                assert(!(qfetch_en && comp_en && (comp_step < 9'd80)));
            end

            if (q_state == ST_RESET || q_state == ST_Q_RECV || q_state == ST_KV_RUN) begin
                assert(m_o_tvalid == 1'b0);
                assert(m_o_tlast  == 1'b0);
            end
            if (q_state == ST_RESET) begin
                assert(q_beat_cnt == {Q_AW{1'b0}});
            end
            if (q_state == ST_KV_RUN) begin
                assert(q_beat_cnt == {Q_AW{1'b0}});
                if (last_page_seen) begin
                    assert(kv_beat_cnt == {KV_BW{1'b0}});
                end
                if (bank_full[0] && bank_is_last[0]) assert(last_page_seen);
                if (bank_full[1] && bank_is_last[1]) assert(last_page_seen);
                if (pg_state != PG_IDLE) begin
                    assert(bank_full[rd_bank] == 1'b1);
                end
                if (pg_state == PG_PIPE) begin
                    assert(slot_idx >= (GRP_W+1)'(1));
                    assert(slot_idx <= (GRP_W+1)'(N_GROUPS));
                end
            end
            if (q_state == ST_OUT_DRAIN) begin
                assert(q_beat_cnt == {Q_AW{1'b0}});
                assert(kv_beat_cnt == {KV_BW{1'b0}});
                assert(!m_o_tlast || m_o_tvalid);
                if (m_o_tvalid) begin
                    assert(m_o_tlast      == (out_sent_cnt == O_BW'(O_BEATS - 1)));
                    assert(out_issue_done == (out_sent_cnt == O_BW'(O_BEATS - 1)));
                    if (!out_issue_done) begin
                        assert(out_issue_cnt == (out_sent_cnt + {{(O_BW-1){1'b0}}, 1'b1}));
                    end
                end
            end
        end
    end
`endif
endmodule

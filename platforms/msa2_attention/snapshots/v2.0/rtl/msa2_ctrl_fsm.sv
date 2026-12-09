`timescale 1ns/1ps

// M1.2 纯控制通路主控 FSM（严格与重算术数据通路分离，支持全状态空间无界 FPV 证明）
//
// 核心工业职责：
//   1. AXI4-Stream 握手协议合规（s_q / s_kv / m_o），复位期间全部输出 tvalid=0，反压期间 m_o_tdata/tlast 绝对锁存。
//   2. KV 双页 Ping-Pong 零冲突仲裁：以 2-bit 所有权信号量 bank_full[1:0] 严格隔离 Producer(写) 与 Consumer(读)，
//      从结构上保证单端口 FakeRAM 永不出现同拍同体读写冲突。
//   3. 组间 3 级大流水调度：Stage A Q_fetch(g+1) || Stage B Compute(g) || Stage C Fold(g-1)。
//   4. 4-State X-Prop 免疫门控：向 Fold 显式输出 first_page，物理阻断未初始化 O_ACC SRAM 的 0 * X = X 传播。
//   5. 背靠背零残留：末拍 O 握手后下一拍所有查询级控制状态清零并直返 ST_Q_RECV。
module msa2_ctrl_fsm #(
    parameter int H_Q           = 128,
    parameter int P_H           = 4,
    parameter int Q_BEATS       = 512,   // H_Q * 256 / 64
    parameter int KV_PAGE_BEATS = 64,    // 16 * 256 / 64
    parameter int O_BEATS       = 768,   // H_Q * 192 * 2 / 64
    parameter int ROPE_EXTRA    = 136,   // KV 末拍后 ING_ROPE 流水步数（16 tok × 8 批 + 8 拍排空）
    parameter int Q_FETCH_CYC   = 16,    // P_H * 4 拍 Q 加载
    parameter int COMP_CYC      = 165,   // Score(84) + Smax/Exp/BFP(24) + V_acc(51) + Pipe(6)
    parameter int FOLD_CYC      = 144,   // P_H * 12 字 × 3 拍/字 (读/乘/移加写) = 144 拍 <= COMP_CYC
    parameter int OUT_HEAD_LAT  = 2,     // 每头首拍倒数流水等待拍数（0..31）
    parameter bit USE_EXT_DRAIN = 1'b0,  // 1=由外部 msa2_out_drain 驱动末拍完成脉冲 out_ext_done
    // 以下位宽参数自动推导，兼容小尺寸无界 FPV 与全尺寸综合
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

    // Q SRAM 写控制（ST_Q_RECV）
    output wire              qram_wr_en,
    output wire [Q_AW-1:0]   qram_wr_addr,

    // KV Ping-Pong Producer 写控制（2 个独立单端口 Bank：0=Ping, 1=Pong）
    output wire [1:0]        kv_wr_bank_en,     // 哪一个 Bank 正在被 Producer 写入（含收页与 RoPE 写回）
    output wire              kv_beat_fire,      // s_kv 有效握手拍
    output wire [KV_BW-1:0]  kv_beat_idx,       // 页内拍号 0..KV_PAGE_BEATS-1
    output wire              rope_run_en,       // RoPE 排空运行使能
    output wire [7:0]        rope_step,         // RoPE 排空步号

    // KV Ping-Pong Consumer 读控制（Stage B Compute 读指定 Bank）
    output wire [1:0]        kv_rd_bank_en,     // 哪一个 Bank 正在被 Consumer 读取

    // 组间 3 级大流水控制信号
    output logic             qfetch_en,
    output logic [GRP_W-1:0] qfetch_grp,
    output logic [7:0]       qfetch_step,
    output logic             qfetch_buf_sel,    // 指向本地 Ping-Pong Q 缓冲（0/1）

    output logic             comp_en,
    output logic [GRP_W-1:0] comp_grp,
    output logic [8:0]       comp_step,
    output logic             comp_buf_sel,      // 与 qfetch_buf_sel 互补

    output logic             fold_en,
    output logic [GRP_W-1:0] fold_grp,
    output logic [7:0]       fold_step,
    output logic             fold_first_page,   // 4-State X-Prop 物理阻断标志：首页强制旁路 O_ACC 读

    // 输出阶段控制（ST_OUT_DRAIN）
    output wire              out_drain_active,  // q_state == ST_OUT_DRAIN
    input  wire              out_ext_done,      // 仅 USE_EXT_DRAIN=1 时有效：外部排空末拍握手完成
    output wire              out_fetch_en,      // 驱动数据通路生成下一拍 m_o_tdata
    output wire [O_BW-1:0]   out_fetch_beat,
    output wire              out_hold_data      // m_o_tvalid && !m_o_tready：强制锁存输出数据寄存器
);
    // ------------------------------------------------------------------
    // 主状态编码（显式编码防综合乱编；独立 ST_RESET 保证复位期间全部 tready/tvalid == 0）
    // ------------------------------------------------------------------
    localparam [1:0] ST_RESET     = 2'd0;
    localparam [1:0] ST_Q_RECV    = 2'd1;
    localparam [1:0] ST_KV_RUN    = 2'd2;
    localparam [1:0] ST_OUT_DRAIN = 2'd3;

    localparam [1:0] ING_RECV     = 2'd0;
    localparam [1:0] ING_ROPE     = 2'd1;

    localparam [1:0] PG_IDLE      = 2'd0;
    localparam [1:0] PG_PREFETCH  = 2'd1; // Slot 0: 仅加载 Group 0 的 Q (Q_FETCH_CYC 拍)
    localparam [1:0] PG_PIPE      = 2'd2; // Slots 1..N_GROUPS: A(g) || B(g-1) || C(g-2)
    localparam [1:0] PG_TAIL_FOLD = 2'd3; // Slot N_GROUPS+1: 仅收尾末组 Fold (FOLD_CYC 拍)

    localparam int O_BEATS_PER_HEAD = O_BEATS / H_Q; // 全尺寸 = 6 拍/头

    (* fsm_encoding = "none" *)
    logic [1:0] q_state;
    logic [1:0] ing_state;
    logic [1:0] pg_state;

    // 查询级计数器与 Ping-Pong 所有权信号量
    logic [Q_AW-1:0]   q_beat_cnt;
    logic [KV_BW-1:0]  kv_beat_cnt;
    logic [7:0]        rope_cnt;

    logic [1:0]        bank_full;        // 核心信号量：0=Producer独享写，1=Consumer独享读
    logic [1:0]        bank_is_last;     // 记录该 Bank 是否为本查询最后一页（tuser==1）
    logic              wr_bank;          // Producer 当前目标 Bank (0/1)
    logic              rd_bank;          // Consumer 当前读取 Bank (0/1)
    logic              ing_is_last;      // 当前正在做 RoPE 排空的页是否为末页
    logic              last_page_seen;   // Producer 已收完末页，停止继续接收新页
    logic              first_page;       // Consumer 当前处理页是否为本查询首页（X-Prop 阻断）

    // 组间 3 级流水计数器
    logic [GRP_W:0]    slot_idx;         // 0 .. N_GROUPS（注意多 1 bit 容纳 N_GROUPS）
    logic [8:0]        slot_cyc;         // 当前 slot 内拍号

    // 输出阶段计数器（带 AXI4-Stream 反压锁存）
    logic [O_BW-1:0]   out_issue_cnt;    // 已向数据通路发起的拍号 0..O_BEATS-1
    logic              out_issue_done;   // 已发起全部 O_BEATS 拍
    logic [O_BW-1:0]   out_sent_cnt;     // 当前停留在 m_o 输出寄存器的拍号
    logic [4:0]        out_head_wait;    // 每头倒数准备等待计数器
    logic [3:0]        out_sub_beat;     // 头内拍号 0..O_BEATS_PER_HEAD-1

    // ------------------------------------------------------------------
    // 组合握手与端口驱动
    // ------------------------------------------------------------------
    assign s_q_tready  = (q_state == ST_Q_RECV);
    wire   q_fire      = s_q_tvalid && s_q_tready;
    wire   q_last_beat = q_fire && (q_beat_cnt == Q_AW'(Q_BEATS - 1));

    assign qram_wr_en   = q_fire;
    assign qram_wr_addr = q_beat_cnt;

    // Producer 仅在 ST_KV_RUN、ING_RECV、未收完末页、且目标 Bank 空闲时拉高 s_kv_tready
    assign s_kv_tready   = (q_state == ST_KV_RUN) && (ing_state == ING_RECV) &&
                           (!last_page_seen) && (!bank_full[wr_bank]);
    assign kv_beat_fire  = s_kv_tvalid && s_kv_tready;
    assign kv_beat_idx   = kv_beat_cnt;
    wire   kv_page_last  = kv_beat_fire && (kv_beat_cnt == KV_BW'(KV_PAGE_BEATS - 1));

    assign rope_run_en   = (q_state == ST_KV_RUN) && (ing_state == ING_ROPE);
    assign rope_step     = rope_cnt;
    wire   rope_done     = rope_run_en && (rope_cnt == 8'(ROPE_EXTRA - 1));

    // Bank 写使能：仅在对应 Bank 归 Producer 所有（!bank_full[wr_bank]）且有写活动时拉高
    wire prod_writing = kv_beat_fire || rope_run_en;
    assign kv_wr_bank_en[0] = prod_writing && (wr_bank == 1'b0);
    assign kv_wr_bank_en[1] = prod_writing && (wr_bank == 1'b1);

    // Consumer 读使能：仅在 PG_PIPE 且 Stage B Compute 活跃时读取 rd_bank（此时必满足 bank_full[rd_bank]==1）
    wire comp_active_w = (q_state == ST_KV_RUN) && (pg_state == PG_PIPE) && (slot_cyc < 9'(COMP_CYC));
    assign kv_rd_bank_en[0] = comp_active_w && (rd_bank == 1'b0);
    assign kv_rd_bank_en[1] = comp_active_w && (rd_bank == 1'b1);

    // ------------------------------------------------------------------
    // 组间 3 级大流水控制输出译码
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
                    // Slot 0: 仅加载 Group 0 的 Q 到 buf 0
                    qfetch_en      = (slot_cyc < 9'(Q_FETCH_CYC));
                    qfetch_grp     = {GRP_W{1'b0}};
                    qfetch_step    = slot_cyc[7:0];
                    qfetch_buf_sel = 1'b0;
                end
                PG_PIPE: begin
                    // Stage B: 计算 Group (slot_idx - 1)，读 buf ((slot_idx - 1) & 1)
                    comp_en      = (slot_cyc < 9'(COMP_CYC));
                    comp_grp     = GRP_W'(slot_idx - {{GRP_W{1'b0}}, 1'b1});
                    comp_step    = slot_cyc;
                    comp_buf_sel = comp_grp[0];

                    // Stage A: 若 slot_idx < N_GROUPS，并行预取 Group (slot_idx) 到互补 buf
                    if (slot_idx < (GRP_W+1)'(N_GROUPS)) begin
                        qfetch_en      = (slot_cyc < 9'(Q_FETCH_CYC));
                        qfetch_grp     = slot_idx[GRP_W-1:0];
                        qfetch_step    = slot_cyc[7:0];
                        qfetch_buf_sel = slot_idx[0];
                    end

                    // Stage C: 若 slot_idx >= 2，并行折叠 Group (slot_idx - 2)
                    if (slot_idx >= (GRP_W+1)'(2)) begin
                        fold_en   = (slot_cyc < 9'(FOLD_CYC));
                        fold_grp  = GRP_W'(slot_idx - (GRP_W+1)'(2));
                        fold_step = slot_cyc[7:0];
                    end
                end
                PG_TAIL_FOLD: begin
                    // 仅收尾末组 Group (N_GROUPS - 1) 的 Fold
                    fold_en   = (slot_cyc < 9'(FOLD_CYC));
                    fold_grp  = GRP_W'(N_GROUPS - 1);
                    fold_step = slot_cyc[7:0];
                end
                default: begin
                end
            endcase
        end
    end

    // 输出阶段反压控制（严格锁存 m_o_tdata / m_o_tlast 直到 m_o_tready）
    assign out_drain_active = (q_state == ST_OUT_DRAIN);
    assign out_hold_data = m_o_tvalid && (!m_o_tready);
    wire   out_can_push  = (q_state == ST_OUT_DRAIN) && (!USE_EXT_DRAIN) && (!out_issue_done) &&
                           (!out_hold_data) && (out_head_wait == 5'd0);
    assign out_fetch_en   = out_can_push;
    assign out_fetch_beat = out_issue_cnt;

    wire   o_fire      = m_o_tvalid && m_o_tready;
    wire   o_last_fire = USE_EXT_DRAIN ? out_ext_done : (o_fire && m_o_tlast);

    // ------------------------------------------------------------------
    // 时序主控状态机（全控制寄存器带低有效异步复位 rst_n）
    // ------------------------------------------------------------------
    wire page_comp_done = (q_state == ST_KV_RUN) && (pg_state == PG_TAIL_FOLD) &&
                          (slot_cyc == 9'(FOLD_CYC - 1));

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            q_state        <= ST_RESET;
            ing_state      <= ING_RECV;
            pg_state       <= PG_IDLE;
            q_beat_cnt     <= {Q_AW{1'b0}};
            kv_beat_cnt    <= {KV_BW{1'b0}};
            rope_cnt       <= 8'd0;
            bank_full      <= 2'b00;
            bank_is_last   <= 2'b00;
            wr_bank        <= 1'b0;
            rd_bank        <= 1'b0;
            ing_is_last    <= 1'b0;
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
                // ------------------------------------------------------
                // 0. 复位安全态：撤离复位后第 1 拍无毛刺进入 ST_Q_RECV
                // ------------------------------------------------------
                ST_RESET: begin
                    q_state    <= ST_Q_RECV;
                    m_o_tvalid <= 1'b0;
                    m_o_tlast  <= 1'b0;
                end

                // ------------------------------------------------------
                // 1. 接收整笔 Q（512 拍）
                // ------------------------------------------------------
                ST_Q_RECV: begin
                    m_o_tvalid <= 1'b0;
                    m_o_tlast  <= 1'b0;
                    if (q_fire) begin
                        if (q_last_beat) begin
                            q_beat_cnt     <= {Q_AW{1'b0}};
                            q_state        <= ST_KV_RUN;
                            ing_state      <= ING_RECV;
                            pg_state       <= PG_IDLE;
                            kv_beat_cnt    <= {KV_BW{1'b0}};
                            rope_cnt       <= 8'd0;
                            bank_full      <= 2'b00;
                            bank_is_last   <= 2'b00;
                            wr_bank        <= 1'b0;
                            rd_bank        <= 1'b0;
                            ing_is_last    <= 1'b0;
                            last_page_seen <= 1'b0;
                            first_page     <= 1'b1;
                            slot_idx       <= {(GRP_W+1){1'b0}};
                            slot_cyc       <= 9'd0;
                        end else begin
                            q_beat_cnt <= q_beat_cnt + {{(Q_AW-1){1'b0}}, 1'b1};
                        end
                    end
                end

                // ------------------------------------------------------
                // 2. Ping-Pong 并行收页/RoPE + 组间 3 级大流水计算
                // ------------------------------------------------------
                ST_KV_RUN: begin
                    // (A) Producer：收页与 RoPE 排空
                    case (ing_state)
                        ING_RECV: begin
                            if (kv_beat_fire) begin
                                if (kv_page_last) begin
                                    kv_beat_cnt <= {KV_BW{1'b0}};
                                    if (ROPE_EXTRA == 0) begin
                                        bank_full[wr_bank]    <= 1'b1;
                                        bank_is_last[wr_bank] <= s_kv_tuser;
                                        last_page_seen        <= last_page_seen | s_kv_tuser;
                                        wr_bank               <= ~wr_bank;
                                    end else begin
                                        ing_is_last <= s_kv_tuser;
                                        rope_cnt    <= 8'd0;
                                        ing_state   <= ING_ROPE;
                                    end
                                end else begin
                                    kv_beat_cnt <= kv_beat_cnt + {{(KV_BW-1){1'b0}}, 1'b1};
                                end
                            end
                        end
                        ING_ROPE: begin
                            if (rope_done) begin
                                bank_full[wr_bank]    <= 1'b1;
                                bank_is_last[wr_bank] <= ing_is_last;
                                last_page_seen        <= last_page_seen | ing_is_last;
                                wr_bank               <= ~wr_bank;
                                rope_cnt              <= 8'd0;
                                ing_state             <= ING_RECV;
                            end else begin
                                rope_cnt <= rope_cnt + 8'd1;
                            end
                        end
                        default: ing_state <= ING_RECV;
                    endcase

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
                                    // 本查询全部页计算与折叠完毕 -> 启动输出排空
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

                // ------------------------------------------------------
                // 3. 流式输出 O（768 拍，严格支持任意周期反压锁存与背靠背清零）
                // ------------------------------------------------------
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
                        // 输出被下游收走且本拍未推入新数据（尾拍或头间倒数等待拍）
                        m_o_tvalid <= 1'b0;
                        m_o_tlast  <= 1'b0;
                    end

                    // 第 768 拍（m_o_tlast）握手完成 -> 清状态直返 ST_Q_RECV（背靠背零残留！）
                    if (o_last_fire) begin
                        q_state        <= ST_Q_RECV;
                        q_beat_cnt     <= {Q_AW{1'b0}};
                        kv_beat_cnt    <= {KV_BW{1'b0}};
                        rope_cnt       <= 8'd0;
                        bank_full      <= 2'b00;
                        bank_is_last   <= 2'b00;
                        wr_bank        <= 1'b0;
                        rd_bank        <= 1'b0;
                        ing_is_last    <= 1'b0;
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
    // ------------------------------------------------------------------
    // 工业级设计内嵌白盒 SVA（Design-Time Whitebox Invariants）
    // 既可在仿真期断言，也可在无界 k-induction / IC3-PDR 中提供归纳不变量
    // ------------------------------------------------------------------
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
            assert(ing_state <= ING_ROPE);
            assert(!(kv_wr_bank_en[0] && kv_rd_bank_en[0]));
            assert(!(kv_wr_bank_en[1] && kv_rd_bank_en[1]));
            assert(!(qfetch_en && comp_en && (qfetch_buf_sel == comp_buf_sel)));

            if (q_state == ST_RESET || q_state == ST_Q_RECV || q_state == ST_KV_RUN) begin
                assert(m_o_tvalid == 1'b0);
                assert(m_o_tlast  == 1'b0);
            end
            if (q_state == ST_RESET) begin
                assert(q_beat_cnt == {Q_AW{1'b0}});
            end
            if (q_state == ST_KV_RUN) begin
                assert(q_beat_cnt == {Q_AW{1'b0}});
                if (ing_state == ING_ROPE) begin
                    assert(kv_beat_cnt == {KV_BW{1'b0}});
                    assert(bank_full[wr_bank] == 1'b0);
                end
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

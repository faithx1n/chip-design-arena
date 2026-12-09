`timescale 1ns / 1ps

// 2-stage pipelined piecewise-linear exp(dx) in Q1.12 [0..4096]
// dx_q8 is signed [24:0] (<= 0 in normal Softmax usage, LSB = 2^-8)
module exp_pwl_pipe (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_vld,
    input  logic signed [24:0] in_dx_q8,
    output logic               out_vld,
    output logic [12:0]        out_w_q12
);
    logic        s1_vld;
    logic        s1_is_one;
    logic        s1_is_zero;
    logic [3:0]  s1_ipart;
    logic [3:0]  s1_idx;
    logic [4:0]  s1_frac;

    logic [10:0] neg_dx_c;
    logic [19:0] y_q16_c;

    always_comb begin
        neg_dx_c = 11'd0;
        y_q16_c  = 20'd0;
        if (in_dx_q8 < 25'sd0 && in_dx_q8 > -25'sd2048) begin
            neg_dx_c = 11'(-in_dx_q8);
            // 369 = round(256 * log2(e)) = 256 + 64 + 32 + 16 + 1
            y_q16_c  = ({9'd0, neg_dx_c} << 8)
                     + ({9'd0, neg_dx_c} << 6)
                     + ({9'd0, neg_dx_c} << 5)
                     + ({9'd0, neg_dx_c} << 4)
                     + {9'd0, neg_dx_c};
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            s1_vld     <= 1'b0;
            s1_is_one  <= 1'b0;
            s1_is_zero <= 1'b0;
            s1_ipart   <= 4'd0;
            s1_idx     <= 4'd0;
            s1_frac    <= 5'd0;
        end else begin
            s1_vld     <= in_vld;
            s1_is_one  <= (in_dx_q8 >= 25'sd0);
            s1_is_zero <= (in_dx_q8 <= -25'sd2048);
            s1_ipart   <= y_q16_c[19:16];
            s1_idx     <= y_q16_c[15:12];
            s1_frac    <= y_q16_c[11:7];
        end
    end

    logic [12:0] rom_y0;
    logic [8:0]  rom_dy;
    logic [13:0] interp_prod;
    logic [12:0] mant_q12;

    always_comb begin
        case (s1_idx)
            4'd0:  begin rom_y0 = 13'd4096; rom_dy = 9'd174; end
            4'd1:  begin rom_y0 = 13'd3922; rom_dy = 9'd166; end
            4'd2:  begin rom_y0 = 13'd3756; rom_dy = 9'd159; end
            4'd3:  begin rom_y0 = 13'd3597; rom_dy = 9'd153; end
            4'd4:  begin rom_y0 = 13'd3444; rom_dy = 9'd146; end
            4'd5:  begin rom_y0 = 13'd3298; rom_dy = 9'd140; end
            4'd6:  begin rom_y0 = 13'd3158; rom_dy = 9'd133; end
            4'd7:  begin rom_y0 = 13'd3025; rom_dy = 9'd129; end
            4'd8:  begin rom_y0 = 13'd2896; rom_dy = 9'd122; end
            4'd9:  begin rom_y0 = 13'd2774; rom_dy = 9'd118; end
            4'd10: begin rom_y0 = 13'd2656; rom_dy = 9'd112; end
            4'd11: begin rom_y0 = 13'd2544; rom_dy = 9'd109; end
            4'd12: begin rom_y0 = 13'd2435; rom_dy = 9'd103; end
            4'd13: begin rom_y0 = 13'd2332; rom_dy = 9'd99;  end
            4'd14: begin rom_y0 = 13'd2233; rom_dy = 9'd94;  end
            default: begin rom_y0 = 13'd2139; rom_dy = 9'd91; end
        endcase
        interp_prod = rom_dy * s1_frac;
        mant_q12    = rom_y0 - {4'd0, interp_prod[13:5]};
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            out_vld   <= 1'b0;
            out_w_q12 <= 13'd0;
        end else begin
            out_vld <= s1_vld;
            if (s1_is_one) begin
                out_w_q12 <= 13'd4096;
            end else if (s1_is_zero || s1_ipart >= 4'd13) begin
                out_w_q12 <= 13'd0;
            end else begin
                out_w_q12 <= (mant_q12 >> s1_ipart);
            end
        end
    end
endmodule


// Baseline Starter: Single-Group Sequential Stage-B Engine (with Q ping-pong prefetch)
// Notice: During comp_step 42..57 (16 cycles of Max + Exp), all 4 MAC multipliers and
// both KV SRAM read ports sit completely idle!
module fa3_group_engine (
    input  logic         clk,
    input  logic         rst_n,

    input  logic         start,
    output logic         busy,

    output logic         q_rd_en,
    output logic [6:0]   q_rd_addr,
    input  logic [63:0]  q_rd_data,

    output logic         rot_rd_en,
    output logic [3:0]   rot_rd_addr,
    input  logic [63:0]  rot_rd_data,

    output logic         nr_rd_en,
    output logic [4:0]   nr_rd_addr,
    input  logic [63:0]  nr_rd_data,

    output logic         m_o_tvalid,
    input  logic         m_o_tready,
    output logic [127:0] m_o_tdata,
    output logic [15:0]  m_o_tsum,
    output logic         m_o_tlast
);
    typedef enum logic [2:0] {
        ST_IDLE    = 3'd0,
        ST_PREF0   = 3'd1,
        ST_GRP     = 3'd2,
        ST_BP_WAIT = 3'd3,
        ST_DRAIN   = 3'd4
    } state_t;

    state_t      st_r;
    logic [3:0]  grp_idx;
    logic [2:0]  pref_step;
    logic [6:0]  comp_step;

    // Ping-pong Q local buffer: 2 banks x 5 words x 64-bit
    logic [63:0] q_buf [0:1][0:4];
    logic        q_wr_vld;
    logic        q_wr_bank;
    logic [2:0]  q_wr_sub;

    // Score s1/s2 mode:
    // 3'd0: rot r=0, 3'd1: rot r=1, 3'd2: nr c=0, 3'd3: nr c=1, 3'd4: nr c=2
    logic        sc_s1_vld, sc_s1_is_rot;
    logic [2:0]  sc_s1_mode;
    logic [2:0]  sc_s1_tok, sc_s1_qsub;
    logic        sc_s1_qbank;

    logic        sc_s2_vld;
    logic [2:0]  sc_s2_mode;
    logic [2:0]  sc_s2_tok;
    logic signed [33:0] dot4_s2;

    logic        va_s1_vld, va_s1_first, va_s1_last;
    logic [2:0]  va_s1_tok;
    logic [1:0]  va_s1_tile;
    logic [3:0]  va_s1_grp;

    logic        va_s2_vld, va_s2_first, va_s2_last;
    logic [1:0]  va_s2_tile;
    logic [3:0]  va_s2_grp;
    logic signed [33:0] va_prod_s2 [0:3];

    // Per-group accumulators & Softmax state
    logic signed [36:0] rot_part [0:7];
    logic signed [36:0] nr_run_acc;
    logic signed [23:0] score_q8 [0:7];
    logic signed [23:0] m_grp_r;
    logic [12:0]        w_q12 [0:7];
    logic [15:0]        l_sum_r;
    logic signed [31:0] va_acc [0:3];

    // Address helper counters for NR score (0..23) & V-accum (3 tiles x 8 tok)
    logic [2:0]  nr_sc_tok;
    logic [1:0]  nr_sc_sub;
    logic [1:0]  va_iss_tile;
    logic [2:0]  va_iss_tok;

    // Exp unit interface
    logic               exp_in_vld;
    logic signed [24:0] exp_in_dx;
    logic               exp_out_vld;
    logic [12:0]        exp_out_w;
    logic [2:0]         exp_tok_s1, exp_tok_s2;

    exp_pwl_pipe u_exp (
        .clk       (clk),
        .rst_n     (rst_n),
        .in_vld    (exp_in_vld),
        .in_dx_q8  (exp_in_dx),
        .out_vld   (exp_out_vld),
        .out_w_q12 (exp_out_w)
    );

    // Shared 4-lane 17x17 signed multiplier array
    logic signed [16:0] mac_a [0:3];
    logic signed [16:0] mac_b [0:3];
    logic signed [33:0] mac_p [0:3];
    logic [63:0]        sc_q_word;
    logic [63:0]        sc_kv_word;

    always_comb begin
        sc_q_word  = q_buf[sc_s1_qbank][sc_s1_qsub];
        sc_kv_word = sc_s1_is_rot ? rot_rd_data : nr_rd_data;
        for (int k = 0; k < 4; k = k + 1) begin
            if (va_s1_vld) begin
                mac_a[k] = $signed({nr_rd_data[16*k + 15], nr_rd_data[16*k +: 16]});
                mac_b[k] = $signed({4'd0, w_q12[va_s1_tok]});
            end else if (sc_s1_vld) begin
                mac_a[k] = $signed({sc_q_word[16*k + 15], sc_q_word[16*k +: 16]});
                mac_b[k] = $signed({sc_kv_word[16*k + 15], sc_kv_word[16*k +: 16]});
            end else begin
                mac_a[k] = 17'sd0;
                mac_b[k] = 17'sd0;
            end
            mac_p[k] = mac_a[k] * mac_b[k];
        end
    end

    // 8-way Combinational Max Tree for score_q8
    logic signed [23:0] mx_l1_0, mx_l1_1, mx_l1_2, mx_l1_3;
    logic signed [23:0] mx_l2_0, mx_l2_1;
    logic signed [23:0] mx_all;
    always_comb begin
        mx_l1_0 = (score_q8[0] >= score_q8[1]) ? score_q8[0] : score_q8[1];
        mx_l1_1 = (score_q8[2] >= score_q8[3]) ? score_q8[2] : score_q8[3];
        mx_l1_2 = (score_q8[4] >= score_q8[5]) ? score_q8[4] : score_q8[5];
        mx_l1_3 = (score_q8[6] >= score_q8[7]) ? score_q8[6] : score_q8[7];
        mx_l2_0 = (mx_l1_0 >= mx_l1_1) ? mx_l1_0 : mx_l1_1;
        mx_l2_1 = (mx_l1_2 >= mx_l1_3) ? mx_l1_2 : mx_l1_3;
        mx_all  = (mx_l2_0 >= mx_l2_1) ? mx_l2_0 : mx_l2_1;
    end

    // SRAM Read Request Generation
    always_comb begin
        q_rd_en     = 1'b0;
        q_rd_addr   = 7'd0;
        rot_rd_en   = 1'b0;
        rot_rd_addr = 4'd0;
        nr_rd_en    = 1'b0;
        nr_rd_addr  = 5'd0;

        if (st_r == ST_PREF0 && pref_step <= 3'd4) begin
            q_rd_en   = 1'b1;
            q_rd_addr = {4'd0, pref_step};
        end else if (st_r == ST_GRP) begin
            if (grp_idx < 4'd15 && comp_step <= 7'd4) begin
                q_rd_en   = 1'b1;
                q_rd_addr = {4'(grp_idx + 4'd1), comp_step[2:0]};
            end
            if (comp_step <= 7'd15) begin
                rot_rd_en   = 1'b1;
                rot_rd_addr = comp_step[3:0];
            end else if (comp_step <= 7'd39) begin
                nr_rd_en   = 1'b1;
                nr_rd_addr = 5'(comp_step - 7'd16);
            end else if (comp_step >= 7'd58 && comp_step <= 7'd81) begin
                nr_rd_en   = 1'b1;
                nr_rd_addr = ({1'b0, va_iss_tok, 1'b0} + {2'd0, va_iss_tok}) + {3'd0, va_iss_tile};
            end
        end
    end

    // Exp input feed during comp_step 43..50
    logic [2:0] exp_feed_idx;
    always_comb begin
        exp_in_vld   = (st_r == ST_GRP) && (comp_step >= 7'd43) && (comp_step <= 7'd50);
        exp_feed_idx = 3'(comp_step - 7'd43);
        if (exp_in_vld) begin
            exp_in_dx = $signed({score_q8[exp_feed_idx][23], score_q8[exp_feed_idx]})
                      - $signed({m_grp_r[23], m_grp_r});
        end else begin
            exp_in_dx = 25'sd0;
        end
    end

    // 8-Entry Synchronous Output FIFO (145-bit: {last[1], sum[16], data[128]})
    logic [144:0] out_fifo [0:7];
    logic [2:0]   fifo_wptr, fifo_rptr;
    logic [3:0]   fifo_cnt;
    logic         fifo_push, fifo_pop;
    logic [144:0] fifo_din;

    assign m_o_tvalid = (fifo_cnt != 4'd0);
    assign m_o_tdata  = out_fifo[fifo_rptr][127:0];
    assign m_o_tsum   = out_fifo[fifo_rptr][143:128];
    assign m_o_tlast  = out_fifo[fifo_rptr][144];
    assign fifo_pop   = m_o_tvalid && m_o_tready;
    assign busy       = (st_r != ST_IDLE);

    // Combinational next accumulators for s2
    logic signed [36:0] dot4_ext_c;
    logic signed [36:0] full_raw_c;
    logic signed [31:0] next_va_c [0:3];
    always_comb begin
        dot4_ext_c = $signed({{3{dot4_s2[33]}}, dot4_s2});
        full_raw_c = nr_run_acc + dot4_ext_c;
        for (int k = 0; k < 4; k = k + 1) begin
            next_va_c[k] = (va_s2_first ? 32'sd0 : va_acc[k]) + va_prod_s2[k][31:0];
        end
        fifo_push = va_s2_vld && va_s2_last;
        fifo_din  = {(va_s2_grp == 4'd15) && (va_s2_tile == 2'd2),
                     l_sum_r,
                     next_va_c[3], next_va_c[2], next_va_c[1], next_va_c[0]};
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            st_r        <= ST_IDLE;
            grp_idx     <= 4'd0;
            pref_step   <= 3'd0;
            comp_step   <= 7'd0;
            q_wr_vld    <= 1'b0;
            q_wr_bank   <= 1'b0;
            q_wr_sub    <= 3'd0;
            sc_s1_vld   <= 1'b0;
            sc_s1_is_rot<= 1'b0;
            sc_s1_mode  <= 3'd0;
            sc_s1_tok   <= 3'd0;
            sc_s1_qsub  <= 3'd0;
            sc_s1_qbank <= 1'b0;
            sc_s2_vld   <= 1'b0;
            sc_s2_mode  <= 3'd0;
            sc_s2_tok   <= 3'd0;
            dot4_s2     <= 34'sd0;
            va_s1_vld   <= 1'b0;
            va_s1_first <= 1'b0;
            va_s1_last  <= 1'b0;
            va_s1_tok   <= 3'd0;
            va_s1_tile  <= 2'd0;
            va_s1_grp   <= 4'd0;
            va_s2_vld   <= 1'b0;
            va_s2_first <= 1'b0;
            va_s2_last  <= 1'b0;
            va_s2_tile  <= 2'd0;
            va_s2_grp   <= 4'd0;
            for (int k = 0; k < 4; k = k + 1) va_prod_s2[k] <= 34'sd0;
            nr_sc_tok   <= 3'd0;
            nr_sc_sub   <= 2'd0;
            va_iss_tile <= 2'd0;
            va_iss_tok  <= 3'd0;
            exp_tok_s1  <= 3'd0;
            exp_tok_s2  <= 3'd0;
            m_grp_r     <= 24'sd0;
            l_sum_r     <= 16'd0;
            fifo_wptr   <= 3'd0;
            fifo_rptr   <= 3'd0;
            fifo_cnt    <= 4'd0;
        end else begin
            // Q buffer writeback (1 cycle after q_rd_en)
            q_wr_vld <= q_rd_en;
            if (st_r == ST_PREF0) begin
                q_wr_bank <= 1'b0;
                q_wr_sub  <= pref_step;
            end else begin
                q_wr_bank <= ~grp_idx[0];
                q_wr_sub  <= comp_step[2:0];
            end
            if (q_wr_vld) begin
                q_buf[q_wr_bank][q_wr_sub] <= q_rd_data;
            end

            // Main Control FSM
            case (st_r)
                ST_IDLE: begin
                    if (start) begin
                        st_r      <= ST_PREF0;
                        grp_idx   <= 4'd0;
                        pref_step <= 3'd0;
                    end
                end
                ST_PREF0: begin
                    if (pref_step == 3'd5) begin
                        st_r        <= ST_GRP;
                        comp_step   <= 7'd0;
                        nr_sc_tok   <= 3'd0;
                        nr_sc_sub   <= 2'd0;
                        va_iss_tile <= 2'd0;
                        va_iss_tok  <= 3'd0;
                    end else begin
                        pref_step <= pref_step + 3'd1;
                    end
                end
                ST_GRP: begin
                    if (comp_step >= 7'd16 && comp_step <= 7'd39) begin
                        if (nr_sc_sub == 2'd2) begin
                            nr_sc_sub <= 2'd0;
                            nr_sc_tok <= nr_sc_tok + 3'd1;
                        end else begin
                            nr_sc_sub <= nr_sc_sub + 2'd1;
                        end
                    end
                    if (comp_step >= 7'd58 && comp_step <= 7'd81) begin
                        if (va_iss_tok == 3'd7) begin
                            va_iss_tok  <= 3'd0;
                            va_iss_tile <= va_iss_tile + 2'd1;
                        end else begin
                            va_iss_tok <= va_iss_tok + 3'd1;
                        end
                    end

                    if (comp_step == 7'd83) begin
                        if (grp_idx == 4'd15) begin
                            st_r <= ST_DRAIN;
                        end else if (fifo_cnt <= 4'd4) begin
                            grp_idx     <= grp_idx + 4'd1;
                            comp_step   <= 7'd0;
                            nr_sc_tok   <= 3'd0;
                            nr_sc_sub   <= 2'd0;
                            va_iss_tile <= 2'd0;
                            va_iss_tok  <= 3'd0;
                        end else begin
                            st_r <= ST_BP_WAIT;
                        end
                    end else begin
                        comp_step <= comp_step + 7'd1;
                    end
                end
                ST_BP_WAIT: begin
                    if (fifo_cnt <= 4'd4) begin
                        st_r        <= ST_GRP;
                        grp_idx     <= grp_idx + 4'd1;
                        comp_step   <= 7'd0;
                        nr_sc_tok   <= 3'd0;
                        nr_sc_sub   <= 2'd0;
                        va_iss_tile <= 2'd0;
                        va_iss_tok  <= 3'd0;
                    end
                end
                ST_DRAIN: begin
                    if (fifo_cnt == 4'd0 || (fifo_cnt == 4'd1 && fifo_pop && !fifo_push)) begin
                        st_r <= ST_IDLE;
                    end
                end
                default: st_r <= ST_IDLE;
            endcase

            // Score Stage 1 & Stage 2
            if (st_r == ST_GRP && comp_step <= 7'd15) begin
                sc_s1_vld    <= 1'b1;
                sc_s1_is_rot <= 1'b1;
                sc_s1_mode   <= {2'd0, comp_step[0]};
                sc_s1_tok    <= comp_step[3:1];
                sc_s1_qsub   <= {2'd0, comp_step[0]};
                sc_s1_qbank  <= grp_idx[0];
            end else if (st_r == ST_GRP && comp_step >= 7'd16 && comp_step <= 7'd39) begin
                sc_s1_vld    <= 1'b1;
                sc_s1_is_rot <= 1'b0;
                sc_s1_mode   <= 3'd2 + {1'b0, nr_sc_sub};
                sc_s1_tok    <= nr_sc_tok;
                sc_s1_qsub   <= 3'd2 + {1'b0, nr_sc_sub};
                sc_s1_qbank  <= grp_idx[0];
            end else begin
                sc_s1_vld    <= 1'b0;
            end

            sc_s2_vld  <= sc_s1_vld;
            sc_s2_mode <= sc_s1_mode;
            sc_s2_tok  <= sc_s1_tok;
            if (sc_s1_vld) begin
                dot4_s2 <= (mac_p[0] + mac_p[1]) + (mac_p[2] + mac_p[3]);
            end

            // Softmax max & exp writeback
            if (st_r == ST_GRP && comp_step == 7'd42) begin
                m_grp_r <= mx_all;
                l_sum_r <= 16'd0;
            end
            exp_tok_s1 <= exp_feed_idx;
            exp_tok_s2 <= exp_tok_s1;
            if (exp_out_vld) begin
                l_sum_r <= l_sum_r + {3'd0, exp_out_w};
            end

            // V-Accum Stage 1 & Stage 2
            if (st_r == ST_GRP && comp_step >= 7'd58 && comp_step <= 7'd81) begin
                va_s1_vld   <= 1'b1;
                va_s1_tok   <= va_iss_tok;
                va_s1_tile  <= va_iss_tile;
                va_s1_first <= (va_iss_tok == 3'd0);
                va_s1_last  <= (va_iss_tok == 3'd7);
                va_s1_grp   <= grp_idx;
            end else begin
                va_s1_vld   <= 1'b0;
            end

            va_s2_vld   <= va_s1_vld;
            va_s2_first <= va_s1_first;
            va_s2_last  <= va_s1_last;
            va_s2_tile  <= va_s1_tile;
            va_s2_grp   <= va_s1_grp;
            if (va_s1_vld) begin
                for (int k = 0; k < 4; k = k + 1) begin
                    va_prod_s2[k] <= mac_p[k];
                end
            end

            // Output FIFO pointers & count
            if (fifo_push) begin
                out_fifo[fifo_wptr] <= fifo_din;
                fifo_wptr           <= fifo_wptr + 3'd1;
            end
            if (fifo_pop) begin
                fifo_rptr <= fifo_rptr + 3'd1;
            end
            case ({fifo_push, fifo_pop})
                2'b10:   fifo_cnt <= fifo_cnt + 4'd1;
                2'b01:   fifo_cnt <= fifo_cnt - 4'd1;
                default: fifo_cnt <= fifo_cnt;
            endcase
        end
    end

    // Datapath arrays (no async reset needed, gated by control valid signals)
    always_ff @(posedge clk) begin
        if (sc_s2_vld) begin
            case (sc_s2_mode)
                3'd0: rot_part[sc_s2_tok] <= dot4_ext_c;
                3'd1: rot_part[sc_s2_tok] <= rot_part[sc_s2_tok] + dot4_ext_c;
                3'd2: nr_run_acc          <= rot_part[sc_s2_tok] + dot4_ext_c;
                3'd3: nr_run_acc          <= nr_run_acc + dot4_ext_c;
                default: score_q8[sc_s2_tok] <= 24'((full_raw_c + 37'sd512) >>> 10);
            endcase
        end
        if (exp_out_vld) begin
            w_q12[exp_tok_s2] <= exp_out_w;
        end
        if (va_s2_vld) begin
            for (int k = 0; k < 4; k = k + 1) begin
                va_acc[k] <= next_va_c[k];
            end
        end
    end
endmodule

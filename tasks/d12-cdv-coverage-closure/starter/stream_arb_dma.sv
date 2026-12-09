`timescale 1ns/1ps

module stream_arb_dma #(
    parameter int DATA_W = 16
) (
    input  logic              clk,
    input  logic              rst_n,

    input  logic              soft_rst,
    input  logic              cfg_rr_mode,
    input  logic [2:0]        cfg_burst_len,
    input  logic              abort_req,
    output logic              err_abort,
    output logic              busy,

    input  logic              s0_tvalid,
    output logic              s0_tready,
    input  logic [DATA_W-1:0] s0_tdata,
    input  logic              s0_tlast,

    input  logic              s1_tvalid,
    output logic              s1_tready,
    input  logic [DATA_W-1:0] s1_tdata,
    input  logic              s1_tlast,

    output logic              m_tvalid,
    input  logic              m_tready,
    output logic [DATA_W-1:0] m_tdata,
    output logic              m_tlast,
    output logic              m_tid
);

    localparam logic [1:0] ST_IDLE   = 2'd0;
    localparam logic [1:0] ST_ACTIVE = 2'd1;
    localparam logic [1:0] ST_ABORT  = 2'd2;

    logic [1:0]        r_state;
    logic              r_rr_ptr;
    logic              r_active_ch;
    logic [2:0]        r_beat_cnt;
    logic              r_err_abort;

    logic              r_out_valid;
    logic [DATA_W-1:0] r_out_data;
    logic              r_out_last;
    logic              r_out_id;

    logic              r_skid_valid;
    logic [DATA_W-1:0] r_skid_data;
    logic              r_skid_last;
    logic              r_skid_id;

    logic              w_pipe_ready;
    logic              w_arb_sel;
    logic              w_in_fire;
    logic [DATA_W-1:0] w_in_data;
    logic              w_in_last;
    logic              w_in_ch;
    logic              w_beat_is_last;

    assign m_tvalid  = r_out_valid;
    assign m_tdata   = r_out_data;
    assign m_tlast   = r_out_last;
    assign m_tid     = r_out_id;
    assign err_abort = r_err_abort;
    assign busy      = (r_state == ST_ACTIVE) || r_out_valid || r_skid_valid;

    assign w_pipe_ready = !r_skid_valid;

    always_comb begin
        w_arb_sel = 1'b0;
        if (s0_tvalid && s1_tvalid) begin
            if (cfg_rr_mode) begin
                w_arb_sel = r_rr_ptr;
            end else begin
                w_arb_sel = 1'b0;
            end
        end else if (s1_tvalid) begin
            w_arb_sel = 1'b1;
        end else begin
            w_arb_sel = 1'b0;
        end
    end

    always_comb begin
        s0_tready = 1'b0;
        s1_tready = 1'b0;
        if (!r_err_abort && !abort_req && !soft_rst && w_pipe_ready) begin
            if (r_state == ST_IDLE) begin
                if (s0_tvalid && !w_arb_sel) begin
                    s0_tready = 1'b1;
                end else if (s1_tvalid && w_arb_sel) begin
                    s1_tready = 1'b1;
                end
            end else if (r_state == ST_ACTIVE) begin
                if (!r_active_ch) begin
                    s0_tready = 1'b1;
                end else begin
                    s1_tready = 1'b1;
                end
            end
        end
    end

    always_comb begin
        w_in_ch    = (r_state == ST_ACTIVE) ? r_active_ch : w_arb_sel;
        w_in_data  = w_in_ch ? s1_tdata  : s0_tdata;
        w_in_last  = w_in_ch ? s1_tlast  : s0_tlast;
        w_in_fire  = (s0_tvalid && s0_tready) || (s1_tvalid && s1_tready);

        if (r_state == ST_IDLE) begin
            w_beat_is_last = w_in_last || (cfg_burst_len == 3'd0);
        end else begin
            w_beat_is_last = w_in_last || (r_beat_cnt >= cfg_burst_len);
        end
    end

    always_ff @(posedge clk) begin
        if (!rst_n || soft_rst) begin
            r_state      <= ST_IDLE;
            r_rr_ptr     <= 1'b0;
            r_active_ch  <= 1'b0;
            r_beat_cnt   <= 3'd0;
            r_err_abort  <= 1'b0;

            r_out_valid  <= 1'b0;
            r_out_data   <= '0;
            r_out_last   <= 1'b0;
            r_out_id     <= 1'b0;

            r_skid_valid <= 1'b0;
            r_skid_data  <= '0;
            r_skid_last  <= 1'b0;
            r_skid_id    <= 1'b0;
        end else if (abort_req) begin
            r_state      <= ST_ABORT;
            r_beat_cnt   <= 3'd0;
            r_err_abort  <= 1'b1;
            r_out_valid  <= 1'b0;
            r_out_last   <= 1'b0;
            r_skid_valid <= 1'b0;
            r_skid_last  <= 1'b0;
        end else begin
            // Output register + 1-deep skid buffer datapath
            if (r_out_valid && m_tready) begin
                if (r_skid_valid) begin
                    r_out_valid  <= 1'b1;
                    r_out_data   <= r_skid_data;
                    r_out_last   <= r_skid_last;
                    r_out_id     <= r_skid_id;
                    r_skid_valid <= 1'b0;
                end else if (w_in_fire) begin
                    r_out_valid <= 1'b1;
                    r_out_data  <= w_in_data;
                    r_out_last  <= w_beat_is_last;
                    r_out_id    <= w_in_ch;
                end else begin
                    r_out_valid <= 1'b0;
                    r_out_last  <= 1'b0;
                end
            end else if (r_out_valid && !m_tready) begin
                if (!r_skid_valid && w_in_fire) begin
                    r_skid_valid <= 1'b1;
                    r_skid_data  <= w_in_data;
                    r_skid_last  <= w_beat_is_last;
                    r_skid_id    <= w_in_ch;
                end
            end else if (!r_out_valid && w_in_fire) begin
                r_out_valid <= 1'b1;
                r_out_data  <= w_in_data;
                r_out_last  <= w_beat_is_last;
                r_out_id    <= w_in_ch;
            end

            // Arbitration & burst FSM
            if (r_state == ST_IDLE) begin
                if (w_in_fire) begin
                    if (w_beat_is_last) begin
                        r_state    <= ST_IDLE;
                        r_beat_cnt <= 3'd0;
                        r_rr_ptr   <= ~w_in_ch;
                    end else begin
                        r_state     <= ST_ACTIVE;
                        r_active_ch <= w_in_ch;
                        r_beat_cnt  <= 3'd1;
                    end
                end
            end else if (r_state == ST_ACTIVE) begin
                if (w_in_fire) begin
                    if (w_beat_is_last) begin
                        r_state    <= ST_IDLE;
                        r_beat_cnt <= 3'd0;
                        r_rr_ptr   <= ~r_active_ch;
                    end else begin
                        r_beat_cnt <= r_beat_cnt + 3'd1;
                    end
                end
            end else begin
                // ST_ABORT remains sticky until soft_rst or !rst_n
                r_err_abort <= 1'b1;
            end
        end
    end

endmodule

`timescale 1ns/1ps
// Starter: 默认参数 PROC_CYC=4 漂移（规格与顶层要求 PROC_CYC=8）！
module ctrl_core #(
    parameter int H_Q         = 8,
    parameter int PROC_CYC    = 4,    // BUG #3: stale default (spec requires 8)
    parameter bit USE_EXT_OUT = 1'b0
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       s_tvalid,
    output wire       s_tready,
    output wire       proc_active,
    output wire       drain_active,
    input  wire       ext_drain_done,
    output logic      int_m_tvalid,
    input  wire       m_tready,
    output logic      int_m_tlast
);
    localparam [1:0] ST_RESET = 2'd0;
    localparam [1:0] ST_RECV  = 2'd1;
    localparam [1:0] ST_PROC  = 2'd2;
    localparam [1:0] ST_DRAIN = 2'd3;

    logic [1:0] state;
    logic       in_cnt;
    logic [3:0] proc_cnt;
    logic [4:0] out_cnt;

    assign s_tready     = (state == ST_RECV);
    assign proc_active  = (state == ST_PROC);
    assign drain_active = (state == ST_DRAIN);

    wire int_last_fire = int_m_tvalid && m_tready && int_m_tlast;
    wire drain_done    = USE_EXT_OUT ? ext_drain_done : int_last_fire;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state        <= ST_RESET;
            in_cnt       <= 1'b0;
            proc_cnt     <= 4'd0;
            out_cnt      <= 5'd0;
            int_m_tvalid <= 1'b0;
            int_m_tlast  <= 1'b0;
        end else begin
            case (state)
                ST_RESET: begin
                    state <= ST_RECV;
                end
                ST_RECV: begin
                    if (s_tvalid) begin
                        if (in_cnt == 1'b1) begin
                            in_cnt   <= 1'b0;
                            proc_cnt <= 4'd0;
                            state    <= ST_PROC;
                        end else begin
                            in_cnt <= 1'b1;
                        end
                    end
                end
                ST_PROC: begin
                    if (proc_cnt == 4'(PROC_CYC - 1)) begin
                        proc_cnt <= 4'd0;
                        out_cnt  <= 5'd0;
                        state    <= ST_DRAIN;
                        if (!USE_EXT_OUT) begin
                            int_m_tvalid <= 1'b1;
                            int_m_tlast  <= (5'(2 * H_Q - 1) == 5'd0);
                        end
                    end else begin
                        proc_cnt <= proc_cnt + 4'd1;
                    end
                end
                ST_DRAIN: begin
                    if (!USE_EXT_OUT && int_m_tvalid && m_tready) begin
                        if (out_cnt == 5'(2 * H_Q - 1)) begin
                            int_m_tvalid <= 1'b0;
                            int_m_tlast  <= 1'b0;
                            out_cnt      <= 5'd0;
                        end else begin
                            out_cnt     <= out_cnt + 5'd1;
                            int_m_tlast <= (out_cnt + 5'd1 == 5'(2 * H_Q - 1));
                        end
                    end
                    if (drain_done) begin
                        state        <= ST_RECV;
                        in_cnt       <= 1'b0;
                        proc_cnt     <= 4'd0;
                        out_cnt      <= 5'd0;
                        int_m_tvalid <= 1'b0;
                        int_m_tlast  <= 1'b0;
                    end
                end
            endcase
        end
    end
endmodule

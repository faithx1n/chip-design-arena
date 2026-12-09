`timescale 1ns/1ps
// Starter BUGGY ext_out_unit: 被死分支 FPV 掩盖的 2 个真实缺陷！
//   BUG #1: 未门控 m_o_tready，反压时直接丢拍破坏 AXI4-Stream！
//   BUG #2: 硬编码 4'd7（8 头），缺少 parameter int H_Q！
module ext_out_unit (
    input  wire  clk,
    input  wire  rst_n,
    input  wire  drain_active,
    output logic m_o_tvalid,
    input  wire  m_o_tready,
    output logic m_o_tlast,
    output wire  drain_done
);
    logic       active_r;
    logic [3:0] h_cnt;
    logic       b_cnt;

    assign drain_done = m_o_tvalid && m_o_tready && m_o_tlast;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            active_r   <= 1'b0;
            h_cnt      <= 4'd0;
            b_cnt      <= 1'b0;
            m_o_tvalid <= 1'b0;
            m_o_tlast  <= 1'b0;
        end else if (!drain_active) begin
            active_r   <= 1'b0;
            h_cnt      <= 4'd0;
            b_cnt      <= 1'b0;
            m_o_tvalid <= 1'b0;
            m_o_tlast  <= 1'b0;
        end else if (!active_r) begin
            active_r   <= 1'b1;
            h_cnt      <= 4'd0;
            b_cnt      <= 1'b0;
            m_o_tvalid <= 1'b1;
            m_o_tlast  <= 1'b0;
        end else begin
            // BUG #1: advances unconditionally ignoring m_o_tready!
            // BUG #2: hardcodes h_cnt == 4'd7 instead of H_Q - 1!
            if (b_cnt == 1'b1 && h_cnt == 4'd7) begin
                m_o_tvalid <= 1'b0;
                m_o_tlast  <= 1'b0;
            end else begin
                m_o_tvalid <= 1'b1;
                if (b_cnt == 1'b1) begin
                    b_cnt     <= 1'b0;
                    h_cnt     <= h_cnt + 4'd1;
                    m_o_tlast <= 1'b0;
                end else begin
                    b_cnt     <= 1'b1;
                    m_o_tlast <= (h_cnt == 4'd7);
                end
            end
        end
    end
endmodule

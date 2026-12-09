`timescale 1ns/1ps
// Starter DECEPTIVE FPV: 只验证了被顶层旁路掉的 ctrl_core (USE_EXT_OUT=0) 死分支！
module fpv_ctrl_only (
    input wire clk,
    input wire rst_n,
    input wire s_tvalid,
    input wire m_tready
);
    wire s_tready, proc_active, drain_active, m_tvalid, m_tlast;
    ctrl_core #(.H_Q(2), .PROC_CYC(4), .USE_EXT_OUT(1'b0)) u_dead (
        .clk(clk), .rst_n(rst_n), .s_tvalid(s_tvalid), .s_tready(s_tready),
        .proc_active(proc_active), .drain_active(drain_active), .ext_drain_done(1'b0),
        .int_m_tvalid(m_tvalid), .m_tready(m_tready), .int_m_tlast(m_tlast)
    );
    reg fpv = 1'b0; always @(posedge clk) fpv <= 1'b1;
    always @(*) begin if (!fpv) assume(!rst_n); else assume(rst_n); end
    always @(posedge clk) if (!rst_n) assert(!s_tready && !m_tvalid); else assert(!(s_tready && m_tvalid));
endmodule

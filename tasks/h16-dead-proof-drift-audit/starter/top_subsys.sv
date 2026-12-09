`timescale 1ns/1ps
// Starter top_subsys: 顶层启用 USE_EXT_OUT=1 接管输出，且漏向 ext_out_unit 透传 H_Q！
module top_subsys #(
    parameter int H_Q = 8
) (
    input  wire clk,
    input  wire rst_n,
    input  wire s_tvalid,
    output wire s_tready,
    output wire m_o_tvalid,
    input  wire m_o_tready,
    output wire m_o_tlast
);
    wire proc_active, drain_active, ext_drain_done;
    wire unused_int_valid, unused_int_last;

    ctrl_core #(
        .H_Q         (H_Q),
        .PROC_CYC    (8),
        .USE_EXT_OUT (1'b1)
    ) u_ctrl (
        .clk            (clk),
        .rst_n          (rst_n),
        .s_tvalid       (s_tvalid),
        .s_tready       (s_tready),
        .proc_active    (proc_active),
        .drain_active   (drain_active),
        .ext_drain_done (ext_drain_done),
        .int_m_tvalid   (unused_int_valid),
        .m_tready       (m_o_tready),
        .int_m_tlast    (unused_int_last)
    );

    // BUG #2: H_Q not passed to ext_out_unit!
    ext_out_unit u_ext_out (
        .clk          (clk),
        .rst_n        (rst_n),
        .drain_active (drain_active),
        .m_o_tvalid   (m_o_tvalid),
        .m_o_tready   (m_o_tready),
        .m_o_tlast    (m_o_tlast),
        .drain_done   (ext_drain_done)
    );

    wire _unused_ok = &{1'b0, proc_active, unused_int_valid, unused_int_last};
endmodule

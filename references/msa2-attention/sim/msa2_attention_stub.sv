// 测试夹具：只用来验证 harness 的驱动与握手，不是参考实现，也不参与评分。
`timescale 1ns/1ps

module msa2_attention #(parameter int H_Q = 128) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire [511:0]  s_q_tdata,
    input  wire          s_q_tvalid,
    output wire          s_q_tready,
    input  wire          s_q_tlast,
    input  wire [511:0]  s_kv_tdata,
    input  wire          s_kv_tvalid,
    output wire          s_kv_tready,
    input  wire          s_kv_tlast,
    input  wire          s_kv_tuser,
    output reg  [511:0]  m_o_tdata,
    output reg           m_o_tvalid,
    input  wire          m_o_tready,
    output reg           m_o_tlast
);

    localparam int O_BEATS = H_Q * 6;

    assign s_q_tready  = (state == 0);
    assign s_kv_tready = (state == 1);

    // 0: 等 Q（tlast 结束）  1: 等 KV 页（tlast 结束页，tuser 结束查询）  2: 发 O
    int state;
    int o_cnt;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state      <= 0;
            o_cnt      <= 0;
            m_o_tvalid <= 1'b0;
            m_o_tlast  <= 1'b0;
            m_o_tdata  <= '0;
        end else begin
            case (state)
                0: if (s_q_tvalid && s_q_tlast) state <= 1;
                1: if (s_kv_tvalid && s_kv_tlast && s_kv_tuser) begin
                       state <= 2;
                       o_cnt <= 0;
                   end
                2: begin
                       if (!m_o_tvalid || m_o_tready) begin
                           if (o_cnt == O_BEATS) begin
                               m_o_tvalid <= 1'b0;
                               m_o_tlast  <= 1'b0;
                               state      <= 0;
                           end else begin
                               m_o_tvalid <= 1'b1;
                               m_o_tdata  <= {{448{1'b0}}, 64'(o_cnt)};
                               m_o_tlast  <= (o_cnt == O_BEATS - 1);
                               o_cnt      <= o_cnt + 1;
                           end
                       end
                   end
                default: state <= 0;
            endcase
        end
    end
endmodule

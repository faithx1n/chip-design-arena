// 4-beat Q -> 4-beat O streaming packet framer (AXI4-Stream 1-stage register slice).
// Accepts well-formed 4-beat input frames (s_tlast on 4th beat) and emits exact 4-beat
// output frames (m_tlast strictly on 4th output beat and strictly after corresponding s_tlast).
module tx_framer (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        s_tvalid,
    output logic        s_tready,
    input  logic [31:0] s_tdata,
    input  logic        s_tlast,
    output logic        m_tvalid,
    input  logic        m_tready,
    output logic [31:0] m_tdata,
    output logic        m_tlast
);
    logic [2:0] out_beat;
    logic       s_fire;
    logic       m_fire;

    assign s_tready = !m_tvalid || m_tready;
    assign s_fire   = s_tvalid && s_tready;
    assign m_fire   = m_tvalid && m_tready;
    assign m_tlast  = m_tvalid && (out_beat == 3'd3);

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            m_tvalid <= 1'b0;
            m_tdata  <= 32'd0;
            out_beat <= 3'd0;
        end else begin
            if (s_fire) begin
                m_tvalid <= 1'b1;
                m_tdata  <= s_tdata;
            end else if (m_fire) begin
                m_tvalid <= 1'b0;
            end

            if (m_fire) begin
                if (out_beat == 3'd3) begin
                    out_beat <= 3'd0;
                end else begin
                    out_beat <= out_beat + 3'd1;
                end
            end
        end
    end
endmodule

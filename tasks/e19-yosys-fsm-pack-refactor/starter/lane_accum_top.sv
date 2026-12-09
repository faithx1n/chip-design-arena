`timescale 1ns/1ps

// Starter RTL（反例示范）：Verilator 零警告、功能正确，但 2D 未打包字节数组 + 4 通道逻辑 + FSM 全耦合在顶层单体模块中
module lane_accum_top (
    input  wire               clk,
    input  wire               rst_n,
    input  wire               cfg_wr_en,
    input  wire [1:0]         cfg_lane,
    input  wire [1:0]         cfg_word,
    input  wire [63:0]        cfg_data,
    input  wire               s_valid,
    input  wire [1:0]         s_step,
    input  wire               s_last,
    input  wire [63:0]        s_vec,
    output reg                m_valid,
    output reg  signed [19:0] m_lane0,
    output reg  signed [19:0] m_lane1,
    output reg  signed [19:0] m_lane2,
    output reg  signed [19:0] m_lane3
);
    localparam [1:0] ST_IDLE = 2'd0, ST_ACC = 2'd1, ST_OUT = 2'd2;
    reg [1:0] state;

    // 反模式：2D 未打包字节数组，导致动态字节 MUX 展开爆炸
    reg signed [7:0]  q_mem [0:3][0:31];
    reg signed [19:0] acc   [0:3];
    logic signed [19:0] psum [0:3];

    always_comb begin
        for (int l = 0; l < 4; l = l + 1) begin
            psum[l] = 20'sd0;
            for (int k = 0; k < 8; k = k + 1) begin
                logic signed [15:0] prod;
                prod = $signed(q_mem[l][{s_step, 3'd0} + k[4:0]]) * $signed(s_vec[k*8 +: 8]);
                psum[l] = psum[l] + {{4{prod[15]}}, prod};
            end
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state   <= ST_IDLE;
            m_valid <= 1'b0;
            m_lane0 <= 20'sd0;
            m_lane1 <= 20'sd0;
            m_lane2 <= 20'sd0;
            m_lane3 <= 20'sd0;
            for (int l = 0; l < 4; l = l + 1)
                acc[l] <= 20'sd0;
        end else begin
            m_valid <= 1'b0;
            if (cfg_wr_en) begin
                for (int k = 0; k < 8; k = k + 1)
                    q_mem[cfg_lane][{cfg_word, 3'd0} + k[4:0]] <= $signed(cfg_data[k*8 +: 8]);
            end

            case (state)
                ST_IDLE, ST_ACC: begin
                    if (s_valid) begin
                        for (int l = 0; l < 4; l = l + 1) begin
                            if (s_step == 2'd0)
                                acc[l] <= psum[l];
                            else
                                acc[l] <= acc[l] + psum[l];
                        end
                        state <= s_last ? ST_OUT : ST_ACC;
                    end
                end
                ST_OUT: begin
                    m_valid <= 1'b1;
                    m_lane0 <= acc[0];
                    m_lane1 <= acc[1];
                    m_lane2 <= acc[2];
                    m_lane3 <= acc[3];
                    state   <= ST_IDLE;
                end
                default: state <= ST_IDLE;
            endcase
        end
    end
endmodule

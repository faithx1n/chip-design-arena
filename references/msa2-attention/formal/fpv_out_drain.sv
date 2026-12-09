`timescale 1ns/1ps

// FPV-05: msa2_out_drain 纯黑盒协议与反压无界形式化证明
// 覆盖 MAS v2.0 §4.8 / §6.4 / §7.2：
//   1. 复位静默：!rst_n => m_o_tvalid==0, m_o_tlast==0, ml_rd_en==0, oacc_rd_en==0
//   2. AXI4-Stream 反压绝对冻结：m_o_tvalid && !m_o_tready 时，下一拍 m_o_tvalid / m_o_tlast / m_o_tdata 逐比特不变
//   3. 精确拍数守恒：每笔查询精确交付 6*H_Q 拍，m_o_tlast 仅在末拍 (6*H_Q - 1) 置 1
//   4. 单端口 SRAM 读地址零越界：ml_rd_addr < H_Q，oacc_rd_addr < 12*H_Q
//   5. 背靠背无复位排空可达性（cover）：经历输出反压并连续完成 2 笔查询排空
module fpv_out_drain #(
    parameter int H_Q = 2
) (
    input wire         clk,
    input wire         rst_n,
    input wire         env_start_drain,
    input wire         m_o_tready,
    input wire [63:0]  ml_rd_data,
    input wire [511:0] oacc_rd_data
);
    localparam int TOTAL_O_BEATS = H_Q * 6;

    // 模拟主控 FSM 的 drain_active 握手语义：启动后保持为 1 直至 drain_all_done 脉冲，下一拍拉低
    reg drain_active = 1'b0;

    wire         m_o_tvalid, m_o_tlast, drain_all_done;
    wire [511:0] m_o_tdata;
    wire         ml_rd_en, oacc_rd_en;
    wire [6:0]   ml_rd_addr;
    wire [10:0]  oacc_rd_addr;

    msa2_out_drain #(
        .H_Q (H_Q)
    ) u_dut (
        .clk            (clk),
        .rst_n          (rst_n),
        .drain_active   (drain_active),
        .m_o_tready     (m_o_tready),
        .m_o_tvalid     (m_o_tvalid),
        .m_o_tlast      (m_o_tlast),
        .m_o_tdata      (m_o_tdata),
        .drain_all_done (drain_all_done),
        .ml_rd_en       (ml_rd_en),
        .ml_rd_addr     (ml_rd_addr),
        .ml_rd_data     (ml_rd_data),
        .oacc_rd_en     (oacc_rd_en),
        .oacc_rd_addr   (oacc_rd_addr),
        .oacc_rd_data   (oacc_rd_data)
    );

    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
        else               assume(rst_n);
    end

    reg [9:0]   obs_o_cnt   = 10'd0;
    reg [2:0]   obs_drains  = 3'd0;
    reg         prev_stall  = 1'b0;
    reg         prev_tlast  = 1'b0;
    reg [511:0] prev_tdata  = 512'd0;
    reg         saw_bp      = 1'b0;

    always @(posedge clk) begin
        if (!rst_n) begin
            drain_active <= 1'b0;
            obs_o_cnt    <= 10'd0;
            obs_drains   <= 3'd0;
            prev_stall   <= 1'b0;
            prev_tlast   <= 1'b0;
            prev_tdata   <= 512'd0;
            saw_bp       <= 1'b0;
        end else begin
            if (!drain_active) begin
                if (env_start_drain) drain_active <= 1'b1;
            end else if (drain_all_done) begin
                drain_active <= 1'b0;
            end

            prev_stall <= m_o_tvalid && (!m_o_tready);
            prev_tlast <= m_o_tlast;
            prev_tdata <= m_o_tdata;
            if (m_o_tvalid && !m_o_tready) saw_bp <= 1'b1;

            if (m_o_tvalid && m_o_tready) begin
                if (obs_o_cnt == 10'(TOTAL_O_BEATS - 1)) begin
                    obs_o_cnt <= 10'd0;
                    if (obs_drains < 3'd7) obs_drains <= obs_drains + 3'd1;
                end else begin
                    obs_o_cnt <= obs_o_cnt + 10'd1;
                end
            end
        end
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            assert(m_o_tvalid     == 1'b0);
            assert(m_o_tlast      == 1'b0);
            assert(drain_all_done == 1'b0);
            assert(ml_rd_en       == 1'b0);
            assert(oacc_rd_en     == 1'b0);
        end else begin
            // 1. AXI4-Stream 协议与反压数据逐比特冻结
            assert(!m_o_tlast || m_o_tvalid);
            assert(drain_all_done == (m_o_tvalid && m_o_tready && m_o_tlast));
            if (prev_stall) begin
                assert(m_o_tvalid == 1'b1);
                assert(m_o_tlast  == prev_tlast);
                assert(m_o_tdata  == prev_tdata);
            end

            // 2. 未激活排空时绝不发起 SRAM 读或输出 valid
            if (!drain_active) begin
                assert(ml_rd_en   == 1'b0);
                assert(oacc_rd_en == 1'b0);
                assert(m_o_tvalid == 1'b0);
            end

`ifndef FULL_KIND
            // 3. 精确拍数守恒与唯一末拍 m_o_tlast（小参数由 abc pdr 无界全状态空间证明）
            if (m_o_tvalid) begin
                assert(m_o_tlast == (obs_o_cnt == 10'(TOTAL_O_BEATS - 1)));
            end
`endif

            // 4. SRAM 读地址零越界
            if (ml_rd_en)   assert({1'b0, ml_rd_addr} < 8'(H_Q));
            if (oacc_rd_en) assert(oacc_rd_addr < 11'(H_Q * 12));

            // 5. Cover 防虚假通过：经历反压并完成背靠背 2 笔查询排空
            cover(obs_drains == 3'd1 && saw_bp);
            cover(obs_drains == 3'd2 && saw_bp);
        end
    end
endmodule

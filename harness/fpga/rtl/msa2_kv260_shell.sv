`timescale 1ns/1ps

// =============================================================================
// KV260 FPGA 顶层适配壳：128-bit AXI-DMA <-> 512-bit msa2_attention + AXI-Lite 控制/周期计数器
//
// 协议约定（完全无死锁、无组合环路、与 references/msa2-attention/tb/env/axi_drivers.py 小端字节序 1:1 对齐）：
//   1. 主机通过 AXI-Lite 写入 REG_NUM_PAGES (0x04) = 页数 (1..255)
//   2. 主机通过 AXI-Lite 写入 REG_CMD (0x08) = 1 启动新查询（写 2 可触发 8 拍软复位）
//   3. 主机通过单路 128-bit AXI-DMA MM2S 连续发送：
//        [Q: 32,768 B = 2048 × 128b] + [KV: 4,096 × num_pages B = 256 × num_pages × 128b]
//      壳层自动按每 4 拍拼成 512-bit 小端拍，先送满 512 拍给 s_q（末拍自动置 s_q_tlast），
//      再送 64 × num_pages 拍给 s_kv（每 64 拍置 s_kv_tlast，末页末拍置 s_kv_tuser）。
//   4. 当 msa2_attention 输出 768 拍 512-bit BF16 结果（49,152 B）时，壳层拆分为
//      3072 × 128-bit 拍经 AXI-DMA S2MM 写回 DDR（仅在最终 128-bit 子拍置 m_axis_tlast）。
// =============================================================================
module msa2_kv260_shell #(
    parameter int H_Q = 128
) (
    input  wire         aclk,
    input  wire         aresetn,

    // 128-bit AXI4-Stream Input (from AXI-DMA MM2S)
    input  wire [127:0] s_axis_tdata,
    input  wire [15:0]  s_axis_tkeep,
    input  wire         s_axis_tvalid,
    output wire         s_axis_tready,
    input  wire         s_axis_tlast,

    // 128-bit AXI4-Stream Output (to AXI-DMA S2MM)
    output wire [127:0] m_axis_tdata,
    output wire [15:0]  m_axis_tkeep,
    output wire         m_axis_tvalid,
    input  wire         m_axis_tready,
    output wire         m_axis_tlast,

    // 32-bit AXI4-Lite Control & Telemetry Slave
    input  wire [5:0]   s_axi_awaddr,
    input  wire         s_axi_awvalid,
    output wire         s_axi_awready,
    input  wire [31:0]  s_axi_wdata,
    input  wire [3:0]   s_axi_wstrb,
    input  wire         s_axi_wvalid,
    output wire         s_axi_wready,
    output wire [1:0]   s_axi_bresp,
    output wire         s_axi_bvalid,
    input  wire         s_axi_bready,
    input  wire [5:0]   s_axi_araddr,
    input  wire         s_axi_arvalid,
    output wire         s_axi_arready,
    output wire [31:0]  s_axi_rdata,
    output wire [1:0]   s_axi_rresp,
    output wire         s_axi_rvalid,
    input  wire         s_axi_rready
);
    localparam int Q_BEATS       = (H_Q * 256) / 64;     // 512
    localparam int KV_PAGE_BEATS = 64;
    localparam int O_BEATS       = (H_Q * 192 * 2) / 64; // 768

    localparam logic [2:0] ST_IDLE    = 3'd0;
    localparam logic [2:0] ST_RECV_Q  = 3'd1;
    localparam logic [2:0] ST_RECV_KV = 3'd2;
    localparam logic [2:0] ST_WAIT_O  = 3'd3;

    // -------------------------------------------------------------------------
    // 1. AXI4-Lite 控制寄存器与状态/周期遥测
    // -------------------------------------------------------------------------
    logic        aw_seen, w_seen;
    logic [5:0]  aw_addr_q;
    logic [31:0] w_data_q;
    logic        bvalid_q;

    logic        rvalid_q;
    logic [31:0] rdata_q;

    logic [15:0] reg_num_pages;
    logic [3:0]  soft_rst_cnt;
    logic        cmd_start_pulse;

    assign s_axi_awready = !aw_seen && !bvalid_q;
    assign s_axi_wready  = !w_seen  && !bvalid_q;
    assign s_axi_bvalid  = bvalid_q;
    assign s_axi_bresp   = 2'b00;

    assign s_axi_arready = !rvalid_q;
    assign s_axi_rvalid  = rvalid_q;
    assign s_axi_rdata   = rdata_q;
    assign s_axi_rresp   = 2'b00;

    // 内部状态与计数信号前向声明
    logic [2:0]  state;
    logic        done_flag;
    logic [31:0] cyc_total;
    logic [31:0] cyc_compute;
    logic        cyc_total_en;
    logic        cyc_comp_en;
    logic [15:0] q_beats_sent;
    logic [15:0] kv_beats_sent;
    logic [15:0] o_beats_rcvd;

    wire dut_s_q_tready;
    wire dut_s_kv_tready;
    wire dut_m_o_tvalid;

    wire wr_fire = (aw_seen || (s_axi_awvalid && s_axi_awready)) &&
                   (w_seen  || (s_axi_wvalid  && s_axi_wready));
    wire [5:0]  wr_addr_eff = aw_seen ? aw_addr_q : s_axi_awaddr;
    wire [31:0] wr_data_eff = w_seen  ? w_data_q  : s_axi_wdata;

    always_ff @(posedge aclk or negedge aresetn) begin
        if (!aresetn) begin
            aw_seen         <= 1'b0;
            w_seen          <= 1'b0;
            aw_addr_q       <= 6'd0;
            w_data_q        <= 32'd0;
            bvalid_q        <= 1'b0;
            reg_num_pages   <= 16'd1;
            soft_rst_cnt    <= 4'd0;
            cmd_start_pulse <= 1'b0;
        end else begin
            cmd_start_pulse <= 1'b0;
            if (soft_rst_cnt != 4'd0) begin
                soft_rst_cnt <= soft_rst_cnt - 4'd1;
            end

            if (s_axi_awvalid && s_axi_awready) begin
                aw_seen   <= 1'b1;
                aw_addr_q <= s_axi_awaddr;
            end
            if (s_axi_wvalid && s_axi_wready) begin
                w_seen   <= 1'b1;
                w_data_q <= s_axi_wdata;
            end

            if (wr_fire && !bvalid_q) begin
                aw_seen  <= 1'b0;
                w_seen   <= 1'b0;
                bvalid_q <= 1'b1;
                case (wr_addr_eff[5:2])
                    4'h1: begin // 0x04 REG_NUM_PAGES
                        if (wr_data_eff[15:0] != 16'd0)
                            reg_num_pages <= wr_data_eff[15:0];
                    end
                    4'h2: begin // 0x08 REG_CMD: bit0=start, bit1=soft_reset
                        if (wr_data_eff[1]) begin
                            soft_rst_cnt <= 4'd12;
                        end else if (wr_data_eff[0]) begin
                            cmd_start_pulse <= 1'b1;
                        end
                    end
                    default: ;
                endcase
            end else if (bvalid_q && s_axi_bready) begin
                bvalid_q <= 1'b0;
            end
        end
    end

    always_ff @(posedge aclk or negedge aresetn) begin
        if (!aresetn) begin
            rvalid_q <= 1'b0;
            rdata_q  <= 32'd0;
        end else begin
            if (s_axi_arvalid && s_axi_arready) begin
                rvalid_q <= 1'b1;
                case (s_axi_araddr[5:2])
                    4'h0: rdata_q <= 32'h4D53_4132; // "MSA2"
                    4'h1: rdata_q <= {16'd0, reg_num_pages};
                    4'h2: rdata_q <= {28'd0, soft_rst_cnt};
                    4'h3: rdata_q <= {o_beats_rcvd, 5'd0, state, 3'd0,
                                      dut_m_o_tvalid, dut_s_kv_tready, dut_s_q_tready,
                                      done_flag, (state != ST_IDLE)};
                    4'h4: rdata_q <= cyc_total;
                    4'h5: rdata_q <= cyc_compute;
                    4'h6: rdata_q <= {kv_beats_sent, q_beats_sent};
                    4'h7: rdata_q <= 32'h0003_0001; // V3.1 KV260 Shell
                    default: rdata_q <= 32'hDEAD_BEEF;
                endcase
            end else if (rvalid_q && s_axi_rready) begin
                rvalid_q <= 1'b0;
            end
        end
    end

    wire dut_rst_n = aresetn && (soft_rst_cnt == 4'd0);

    // -------------------------------------------------------------------------
    // 2. 输入解串器：128-bit AXI-DMA -> 512-bit s_q / s_kv
    // -------------------------------------------------------------------------
    logic [127:0] in_buf [0:3];
    logic [1:0]   in_sub;
    logic         in_full;
    logic         in_is_kv;
    logic [9:0]   q_cnt;
    logic [5:0]   kv_beat_in_page;
    logic [15:0]  kv_page_cnt;

    wire in_accept_state = (state == ST_RECV_Q) || (state == ST_RECV_KV);
    assign s_axis_tready = dut_rst_n && in_accept_state && !in_full;

    wire [511:0] in_word_512 = {in_buf[3], in_buf[2], in_buf[1], in_buf[0]};

    wire dut_s_q_tvalid  = in_full && !in_is_kv;
    wire dut_s_q_tlast   = (q_cnt == 10'(Q_BEATS - 1));
    wire dut_s_kv_tvalid = in_full && in_is_kv;
    wire dut_s_kv_tlast  = (kv_beat_in_page == 6'(KV_PAGE_BEATS - 1));
    wire dut_s_kv_tuser  = dut_s_kv_tlast && (kv_page_cnt == (reg_num_pages - 16'd1));

    wire q_hs  = dut_s_q_tvalid  && dut_s_q_tready;
    wire kv_hs = dut_s_kv_tvalid && dut_s_kv_tready;

    // -------------------------------------------------------------------------
    // 3. 输出串化器：512-bit m_o -> 128-bit AXI-DMA S2MM
    // -------------------------------------------------------------------------
    wire [511:0] dut_m_o_tdata;
    wire         dut_m_o_tlast;
    logic [127:0] out_buf [0:3];
    logic [1:0]   out_sub;
    logic         out_full;
    logic         out_last_q;

    wire dut_m_o_tready = dut_rst_n && !out_full;
    wire o_in_hs  = dut_m_o_tvalid && dut_m_o_tready;
    wire o_out_hs = out_full && m_axis_tready;

    assign m_axis_tvalid = out_full;
    assign m_axis_tdata  = out_buf[out_sub];
    assign m_axis_tkeep  = 16'hFFFF;
    assign m_axis_tlast  = out_last_q && (out_sub == 2'd3);

    // -------------------------------------------------------------------------
    // 4. 主控与周期计数状态机
    // -------------------------------------------------------------------------
    always_ff @(posedge aclk or negedge dut_rst_n) begin
        if (!dut_rst_n) begin
            state           <= ST_IDLE;
            done_flag       <= 1'b0;
            in_sub          <= 2'd0;
            in_full         <= 1'b0;
            in_is_kv        <= 1'b0;
            q_cnt           <= 10'd0;
            kv_beat_in_page <= 6'd0;
            kv_page_cnt     <= 16'd0;
            out_sub         <= 2'd0;
            out_full        <= 1'b0;
            out_last_q      <= 1'b0;
            cyc_total       <= 32'd0;
            cyc_compute     <= 32'd0;
            cyc_total_en    <= 1'b0;
            cyc_comp_en     <= 1'b0;
            q_beats_sent    <= 16'd0;
            kv_beats_sent   <= 16'd0;
            o_beats_rcvd    <= 16'd0;
        end else begin
            // 周期计数
            if (cyc_total_en) cyc_total   <= cyc_total + 32'd1;
            if (cyc_comp_en)  cyc_compute <= cyc_compute + 32'd1;

            // 命令启动新一轮查询
            if (cmd_start_pulse && state == ST_IDLE) begin
                state           <= ST_RECV_Q;
                done_flag       <= 1'b0;
                in_sub          <= 2'd0;
                in_full         <= 1'b0;
                in_is_kv        <= 1'b0;
                q_cnt           <= 10'd0;
                kv_beat_in_page <= 6'd0;
                kv_page_cnt     <= 16'd0;
                cyc_total       <= 32'd0;
                cyc_compute     <= 32'd0;
                cyc_total_en    <= 1'b0;
                cyc_comp_en     <= 1'b0;
                q_beats_sent    <= 16'd0;
                kv_beats_sent   <= 16'd0;
                o_beats_rcvd    <= 16'd0;
            end

            // 接收 128-bit DMA 流并拼成 512-bit
            if (s_axis_tvalid && s_axis_tready) begin
                if (!cyc_total_en) cyc_total_en <= 1'b1;
                in_buf[in_sub] <= s_axis_tdata;
                if (in_sub == 2'd3) begin
                    in_sub   <= 2'd0;
                    in_full  <= 1'b1;
                    in_is_kv <= (state == ST_RECV_KV);
                end else begin
                    in_sub <= in_sub + 2'd1;
                end
            end

            // 向 DUT 发射 512-bit s_q
            if (q_hs) begin
                in_full      <= 1'b0;
                q_beats_sent <= q_beats_sent + 16'd1;
                if (!cyc_comp_en) cyc_comp_en <= 1'b1;
                if (q_cnt == 10'(Q_BEATS - 1)) begin
                    q_cnt <= 10'd0;
                    state <= ST_RECV_KV;
                end else begin
                    q_cnt <= q_cnt + 10'd1;
                end
            end

            // 向 DUT 发射 512-bit s_kv
            if (kv_hs) begin
                in_full       <= 1'b0;
                kv_beats_sent <= kv_beats_sent + 16'd1;
                if (kv_beat_in_page == 6'(KV_PAGE_BEATS - 1)) begin
                    kv_beat_in_page <= 6'd0;
                    if (kv_page_cnt == (reg_num_pages - 16'd1)) begin
                        kv_page_cnt <= 16'd0;
                        state       <= ST_WAIT_O;
                    end else begin
                        kv_page_cnt <= kv_page_cnt + 16'd1;
                    end
                end else begin
                    kv_beat_in_page <= kv_beat_in_page + 6'd1;
                end
            end

            // 接收 DUT 512-bit m_o 并拆分为 4 × 128-bit
            if (o_in_hs) begin
                out_buf[0]   <= dut_m_o_tdata[127:0];
                out_buf[1]   <= dut_m_o_tdata[255:128];
                out_buf[2]   <= dut_m_o_tdata[383:256];
                out_buf[3]   <= dut_m_o_tdata[511:384];
                out_last_q   <= dut_m_o_tlast;
                out_full     <= 1'b1;
                out_sub      <= 2'd0;
                o_beats_rcvd <= o_beats_rcvd + 16'd1;
                if (dut_m_o_tlast) begin
                    cyc_comp_en <= 1'b0;
                end
            end

            if (o_out_hs) begin
                if (out_sub == 2'd3) begin
                    out_full <= 1'b0;
                    out_sub  <= 2'd0;
                    if (out_last_q) begin
                        cyc_total_en <= 1'b0;
                        done_flag    <= 1'b1;
                        state        <= ST_IDLE;
                    end
                end else begin
                    out_sub <= out_sub + 2'd1;
                end
            end
        end
    end

    // -------------------------------------------------------------------------
    // 5. 例化冻结版 msa2_attention 核心（TARGET_FPGA=1 推断 BRAM36/URAM288）
    // -------------------------------------------------------------------------
    msa2_attention #(
        .H_Q (H_Q)
    ) u_dut (
        .clk         (aclk),
        .rst_n       (dut_rst_n),
        .s_q_tdata   (in_word_512),
        .s_q_tvalid  (dut_s_q_tvalid),
        .s_q_tready  (dut_s_q_tready),
        .s_q_tlast   (dut_s_q_tlast),
        .s_kv_tdata  (in_word_512),
        .s_kv_tvalid (dut_s_kv_tvalid),
        .s_kv_tready (dut_s_kv_tready),
        .s_kv_tlast  (dut_s_kv_tlast),
        .s_kv_tuser  (dut_s_kv_tuser),
        .m_o_tdata   (dut_m_o_tdata),
        .m_o_tvalid  (dut_m_o_tvalid),
        .m_o_tready  (dut_m_o_tready),
        .m_o_tlast   (dut_m_o_tlast)
    );

    wire _unused_ok = &{1'b0, s_axis_tkeep, s_axis_tlast, s_axi_wstrb, s_axi_araddr[1:0], s_axi_awaddr[1:0]};
endmodule

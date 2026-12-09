`timescale 1ns/1ps

// 4-State X-Prop 免疫专项测试台（iverilog -g2012 -DTARGET_FPGA）
// 所有未初始化 SRAM 单元默认均为 4-state X；运行 2 笔完整查询（首页 + 多页）并断言输出零 X/Z！
module tb_xprop_v3;
    logic         clk = 1'b0;
    logic         rst_n = 1'b0;
    logic [511:0] s_q_tdata = 512'd0;
    logic         s_q_tvalid = 1'b0;
    wire          s_q_tready;
    logic         s_q_tlast = 1'b0;
    logic [511:0] s_kv_tdata = 512'd0;
    logic         s_kv_tvalid = 1'b0;
    wire          s_kv_tready;
    logic         s_kv_tlast = 1'b0;
    logic         s_kv_tuser = 1'b0;
    wire  [511:0] m_o_tdata;
    wire          m_o_tvalid;
    logic         m_o_tready = 1'b1;
    wire          m_o_tlast;

    always #5 clk = ~clk;

    msa2_attention #(.H_Q(128)) dut (
        .clk        (clk),
        .rst_n      (rst_n),
        .s_q_tdata  (s_q_tdata),
        .s_q_tvalid (s_q_tvalid),
        .s_q_tready (s_q_tready),
        .s_q_tlast  (s_q_tlast),
        .s_kv_tdata (s_kv_tdata),
        .s_kv_tvalid(s_kv_tvalid),
        .s_kv_tready(s_kv_tready),
        .s_kv_tlast (s_kv_tlast),
        .s_kv_tuser (s_kv_tuser),
        .m_o_tdata  (m_o_tdata),
        .m_o_tvalid (m_o_tvalid),
        .m_o_tready (m_o_tready),
        .m_o_tlast  (m_o_tlast)
    );

    integer q_i, p_i, b_i, o_cnt, q_num;

    task run_query(input integer n_pages, input logic [7:0] seed_q, input logic [7:0] seed_kv);
        begin
            // Send 512 beats Q
            for (q_i = 0; q_i < 512; q_i = q_i + 1) begin
                s_q_tvalid = 1'b1;
                s_q_tdata  = {64{seed_q}};
                s_q_tlast  = (q_i == 511);
                @(posedge clk);
                while (!s_q_tready) @(posedge clk);
            end
            s_q_tvalid = 1'b0;
            s_q_tlast  = 1'b0;

            // Send n_pages KV
            for (p_i = 0; p_i < n_pages; p_i = p_i + 1) begin
                for (b_i = 0; b_i < 64; b_i = b_i + 1) begin
                    s_kv_tvalid = 1'b1;
                    s_kv_tdata  = {64{seed_kv}};
                    s_kv_tlast  = (b_i == 63);
                    s_kv_tuser  = (b_i == 63) && (p_i == n_pages - 1);
                    @(posedge clk);
                    while (!s_kv_tready) @(posedge clk);
                end
            end
            s_kv_tvalid = 1'b0;
            s_kv_tlast  = 1'b0;
            s_kv_tuser  = 1'b0;

            // Receive 768 beats O, assert ZERO X/Z on every output bit
            o_cnt = 0;
            while (o_cnt < 768) begin
                @(posedge clk);
                if (^m_o_tvalid === 1'bx) begin
                    $display("FAIL: m_o_tvalid is X!");
                    $fatal(1);
                end
                if (m_o_tvalid && m_o_tready) begin
                    if (^m_o_tdata === 1'bx || ^m_o_tlast === 1'bx) begin
                        $display("FAIL: X/Z escaped to m_o_tdata/tlast at beat %0d!", o_cnt);
                        $fatal(1);
                    end
                    o_cnt = o_cnt + 1;
                end
            end
        end
    endtask

    initial begin
        rst_n = 1'b0;
        repeat (5) @(posedge clk);
        rst_n = 1'b1;
        // Query 1: 2 pages (tests first_page X-Prop bypass + multi-page fold)
        run_query(2, 8'h38, 8'h38); // FP8 1.0
        // Query 2: back-to-back 1 page (tests zero residual)
        run_query(1, 8'hB8, 8'h3C); // FP8 -1.0, 1.5
        $display("4-STATE X-PROP PASS: 0 X/Z bits across 2 back-to-back queries (1536 output beats)!");
        $finish;
    end
endmodule

// cocotb + Verilator 冒烟测试用的最小设计：8 位计数器，同步复位
`timescale 1ns/1ps

module dut (
    input  wire       clk,
    input  wire       rst,
    output reg  [7:0] count
);
    always @(posedge clk) begin
        if (rst) count <= 8'd0;
        else     count <= count + 8'd1;
    end
endmodule

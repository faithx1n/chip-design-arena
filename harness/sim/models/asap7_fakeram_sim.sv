// 官方平台仿真模型：ORFS ASAP7 全部 17 个 FakeRAM 宏（仅仿真用，不可综合）。
// 由 harness/sim/run_sim.sh 统一通过 Verilator `-v` 库参数挂载，提交方不得在 rtl/ 中自带宏仿真定义。
// 接口与行为对齐 /OpenROAD-flow-scripts/flow/platforms/asap7/verilog/fakeram*.{v,sv}：
//   单端口、上升沿同步读/写、ce_in/we_in 高有效、1 拍读延迟。
`timescale 1ns/1ps

`define ASAP7_FAKERAM_MODULE(MOD_NAME, DEPTH, WIDTH, AWIDTH) \
module MOD_NAME ( \
    output reg [WIDTH-1:0]  rd_out, \
    input      [AWIDTH-1:0] addr_in, \
    input                   we_in, \
    input      [WIDTH-1:0]  wd_in, \
    input                   clk, \
    input                   ce_in \
); \
    reg [WIDTH-1:0] mem [0:DEPTH-1]; \
    always @(posedge clk) begin \
        if (ce_in) begin \
            if (we_in) mem[addr_in] <= wd_in; \
            rd_out <= mem[addr_in]; \
        end \
    end \
endmodule

`ASAP7_FAKERAM_MODULE(fakeram7_128x64,   128,   64,  7)
`ASAP7_FAKERAM_MODULE(fakeram7_2048x39,  2048,  39, 11)
`ASAP7_FAKERAM_MODULE(fakeram7_256x256,  256,  256,  8)
`ASAP7_FAKERAM_MODULE(fakeram7_256x32,   256,   32,  8)
`ASAP7_FAKERAM_MODULE(fakeram7_256x34,   256,   34,  8)
`ASAP7_FAKERAM_MODULE(fakeram7_64x21,    64,    21,  6)
`ASAP7_FAKERAM_MODULE(fakeram7_64x25,    64,    25,  6)
`ASAP7_FAKERAM_MODULE(fakeram7_64x256,   64,   256,  6)
`ASAP7_FAKERAM_MODULE(fakeram7_64x28,    64,    28,  6)
`ASAP7_FAKERAM_MODULE(fakeram_2048x128,  2048, 128, 11)
`ASAP7_FAKERAM_MODULE(fakeram_256x128,   256,  128,  8)
`ASAP7_FAKERAM_MODULE(fakeram_256x64,    256,   64,  8)
`ASAP7_FAKERAM_MODULE(fakeram_32x46,     32,    46,  5)
`ASAP7_FAKERAM_MODULE(fakeram_512x128,   512,  128,  9)
`ASAP7_FAKERAM_MODULE(fakeram_512x8,     512,    8,  9)
`ASAP7_FAKERAM_MODULE(fakeram_64x20,     64,    20,  6)
`ASAP7_FAKERAM_MODULE(fakeram_64x22,     64,    22,  6)

`undef ASAP7_FAKERAM_MODULE

`timescale 1ns/1ps

// 工艺无关单端口同步 SRAM 封装层（1-cycle 同步读延迟）
// 规范：业务 RTL 严禁直接出现 foundry FakeRAM 或 FPGA 原语名，全部经本封装隔离。
//   - 默认（ASIC ASAP7 / ORFS）：例化官方白名单 FakeRAM 宏
//   - 定义 `TARGET_FPGA`（AMD KV260 Vivado）：推断 Xilinx BRAM36 / URAM288，保持完全一致的 1 拍读时序
module sram_sp_wrapper #(
    parameter int    DEPTH      = 512,
    parameter int    DATA_W     = 128,
    parameter int    ADDR_W     = $clog2(DEPTH),
    /* verilator lint_off UNUSEDPARAM */
    parameter FPGA_STYLE = "block"   // Vivado ram_style 属性，兼容 Verilator/Yosys/Vivado
    /* verilator lint_on UNUSEDPARAM */
) (
    input  wire                clk,
    input  wire                ce_in,
    input  wire                we_in,
    input  wire [ADDR_W-1:0]   addr_in,
    input  wire [DATA_W-1:0]   wd_in,
    output wire [DATA_W-1:0]   rd_out
);

`ifdef TARGET_FPGA
    (* ram_style = FPGA_STYLE *)
    reg [DATA_W-1:0] mem [0:DEPTH-1];
    reg [DATA_W-1:0] rd_q;

    always_ff @(posedge clk) begin
        if (ce_in) begin
            if (we_in) begin
                mem[addr_in] <= wd_in;
            end
            rd_q <= mem[addr_in];
        end
    end
    assign rd_out = rd_q;
`else
    generate
        if (DEPTH == 512 && DATA_W == 128) begin : gen_512x128
            fakeram_512x128 u_macro (
                .clk     (clk),
                .ce_in   (ce_in),
                .we_in   (we_in),
                .addr_in (addr_in),
                .wd_in   (wd_in),
                .rd_out  (rd_out)
            );
        end else if (DEPTH == 64 && DATA_W == 256) begin : gen_64x256
            fakeram7_64x256 u_macro (
                .clk     (clk),
                .ce_in   (ce_in),
                .we_in   (we_in),
                .addr_in (addr_in),
                .wd_in   (wd_in),
                .rd_out  (rd_out)
            );
        end else if (DEPTH == 256 && DATA_W == 256) begin : gen_256x256
            fakeram7_256x256 u_macro (
                .clk     (clk),
                .ce_in   (ce_in),
                .we_in   (we_in),
                .addr_in (addr_in),
                .wd_in   (wd_in),
                .rd_out  (rd_out)
            );
        end else if (DEPTH == 2048 && DATA_W == 128) begin : gen_2048x128
            fakeram_2048x128 u_macro (
                .clk     (clk),
                .ce_in   (ce_in),
                .we_in   (we_in),
                .addr_in (addr_in),
                .wd_in   (wd_in),
                .rd_out  (rd_out)
            );
        end else if (DEPTH == 128 && DATA_W == 64) begin : gen_128x64
            fakeram7_128x64 u_macro (
                .clk     (clk),
                .ce_in   (ce_in),
                .we_in   (we_in),
                .addr_in (addr_in),
                .wd_in   (wd_in),
                .rd_out  (rd_out)
            );
        end else begin : gen_unsupported
            // 静态拦截非法尺寸，防止综合阶段悄悄退化成触发器数组
            initial begin
                $error("sram_sp_wrapper: unsupported ASAP7 FakeRAM geometry DEPTH=%0d DATA_W=%0d", DEPTH, DATA_W);
            end
            assign rd_out = {DATA_W{1'b0}};
        end
    endgenerate
`endif

endmodule

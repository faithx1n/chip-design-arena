// Top-level hierarchical attention tile integrating 2x M5 hardened macros + 2x M4 FakeRAM SRAMs
module hier_attn_tile (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        we_i,
    input  wire [5:0]  addr_i,
    input  wire [31:0] din_i,
    output reg  [31:0] dout_o
);
    wire [255:0] sram_q [0:1];
    wire [31:0]  lane_y [0:1];
    reg  [31:0]  sram_cap [0:1];
    reg  [31:0]  lane_cap [0:1];

    genvar i;
    generate
        for (i = 0; i < 2; i = i + 1) begin : gen_sram
            fakeram7_64x256 u_sram (
                .clk    (clk),
                .ce_in  (1'b1),
                .we_in  (we_i),
                .addr_in(addr_i),
                .wd_in  ({8{din_i}}),
                .rd_out (sram_q[i])
            );
        end
    endgenerate

    generate
        for (i = 0; i < 2; i = i + 1) begin : gen_lane
            mini_mac_macro u_lane (
                .clk   (clk),
                .rst_n (rst_n),
                .a_in  (sram_cap[i]),
                .b_in  (din_i),
                .y_out (lane_y[i])
            );
        end
    endgenerate

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sram_cap[0] <= 32'd0;
            sram_cap[1] <= 32'd0;
            lane_cap[0] <= 32'd0;
            lane_cap[1] <= 32'd0;
            dout_o      <= 32'd0;
        end else begin
            sram_cap[0] <= sram_q[0][31:0] ^ sram_q[0][63:32];
            sram_cap[1] <= sram_q[1][31:0] ^ sram_q[1][63:32];
            lane_cap[0] <= lane_y[0];
            lane_cap[1] <= lane_y[1];
            dout_o      <= lane_cap[0] + lane_cap[1];
        end
    end
endmodule

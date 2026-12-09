// 16-bit 4-operation registered ALU core (Gold RTL for Yosys EQY LEC-1).
// op = 2'b00: ADD (a + b)
// op = 2'b01: SUB (a - b)
// op = 2'b10: XOR (a ^ b)
// op = 2'b11: AND (a & b)
module alu_core (
    input  logic        clk,
    input  logic        rst_n,
    input  logic [1:0]  op,
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [15:0] y,
    output logic        zero_flag
);
    logic [15:0] res_comb;

    always_comb begin
        unique case (op)
            2'b00: res_comb = a + b;
            2'b01: res_comb = a - b;
            2'b10: res_comb = a ^ b;
            2'b11: res_comb = a & b;
            default: res_comb = 16'd0;
        endcase
    end

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            y         <= 16'd0;
            zero_flag <= 1'b1;
        end else begin
            y         <= res_comb;
            zero_flag <= (res_comb == 16'd0);
        end
    end
endmodule

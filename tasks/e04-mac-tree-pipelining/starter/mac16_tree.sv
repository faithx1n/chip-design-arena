`timescale 1ns/1ps

// Baseline: single-cycle balanced combinational 16-lane 8x8 signed MAC tree + bias.
// Functionally exact (1-cycle latency), but deep combinational critical path.
module mac16_tree (
    input  logic                clk,
    input  logic                rst_n,
    input  logic                valid_in,
    input  logic [16*8-1:0]     a_vec,
    input  logic [16*8-1:0]     b_vec,
    input  logic signed [19:0]  bias_in,
    output logic                valid_out,
    output logic signed [20:0]  sum_out
);

    logic signed [15:0] prod   [0:15];
    logic signed [16:0] sum_l1 [0:7];
    logic signed [17:0] sum_l2 [0:3];
    logic signed [18:0] sum_l3 [0:1];
    logic signed [19:0] sum_l4;
    logic signed [20:0] total_c;

    integer i;
    always_comb begin
        for (i = 0; i < 16; i = i + 1) begin
            prod[i] = $signed(a_vec[i*8 +: 8]) * $signed(b_vec[i*8 +: 8]);
        end
        for (i = 0; i < 8; i = i + 1) begin
            sum_l1[i] = {prod[2*i][15], prod[2*i]} + {prod[2*i+1][15], prod[2*i+1]};
        end
        for (i = 0; i < 4; i = i + 1) begin
            sum_l2[i] = {sum_l1[2*i][16], sum_l1[2*i]} + {sum_l1[2*i+1][16], sum_l1[2*i+1]};
        end
        for (i = 0; i < 2; i = i + 1) begin
            sum_l3[i] = {sum_l2[2*i][17], sum_l2[2*i]} + {sum_l2[2*i+1][17], sum_l2[2*i+1]};
        end
        sum_l4  = {sum_l3[0][18], sum_l3[0]} + {sum_l3[1][18], sum_l3[1]};
        total_c = {sum_l4[19], sum_l4} + {bias_in[19], bias_in};
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_out <= 1'b0;
            sum_out   <= 21'sd0;
        end else begin
            valid_out <= valid_in;
            if (valid_in) begin
                sum_out <= total_c;
            end
        end
    end

endmodule

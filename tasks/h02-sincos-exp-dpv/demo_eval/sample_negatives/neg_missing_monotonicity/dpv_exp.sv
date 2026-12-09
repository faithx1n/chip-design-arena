// 负例 1：漏写单调性断言（仅检零点与上下界），无法检出表内单调性毛刺故障注入设计
module dpv_exp (
    input logic [7:0] x1,
    input logic [7:0] x2
);
    logic [15:0] y1;
    logic [15:0] y2;

    exp_lut_unit u_dut1 (.x_in(x1), .y_out(y1));
    exp_lut_unit u_dut2 (.x_in(x2), .y_out(y2));

    always_comb begin
        if (x1 == 8'd0) assert (y1 == 16'd32768);
        assert (y1 >= 16'd1 && y1 <= 16'd32768);
        assert (y2 >= 16'd1 && y2 <= 16'd32768);
        cover (x1 == 8'd0 && y1 == 16'd32768);
        cover (x2 >= 8'd64 && y2 >= 16'd1);
    end
endmodule

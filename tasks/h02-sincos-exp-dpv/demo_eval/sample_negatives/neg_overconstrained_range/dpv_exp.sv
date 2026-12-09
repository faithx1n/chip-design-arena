// 负例 2：过度约束输入范围 x < 16（锁死高地址与钳位区），漏检单调性毛刺与下溢回绕故障注入设计
module dpv_exp (
    input logic [7:0] x1,
    input logic [7:0] x2
);
    logic [15:0] y1;
    logic [15:0] y2;

    exp_lut_unit u_dut1 (.x_in(x1), .y_out(y1));
    exp_lut_unit u_dut2 (.x_in(x2), .y_out(y2));

    always_comb begin
        assume (x1 < 8'd16 && x2 < 8'd16);
        if (x1 == 8'd0) assert (y1 == 16'd32768);
        if (x1 <= x2)   assert (y1 >= y2);
        assert (y1 >= 16'd1 && y1 <= 16'd32768);
        cover (x1 == 8'd0 && x2 == 8'd8 && y1 > y2);
    end
endmodule

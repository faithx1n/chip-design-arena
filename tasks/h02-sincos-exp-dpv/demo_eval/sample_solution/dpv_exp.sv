// SOTA 参考解：h02-sincos-exp-dpv（单侧零点/有界性无冗余分解 + 全局关系单调性 + 饱和区等价钳位 + 紧凑双证人 cover）
module dpv_exp (
    input logic [7:0] x1,
    input logic [7:0] x2
);
    logic [15:0] y1, y2;

    exp_lut_unit u_dut1 (.x_in(x1), .y_out(y1));
    exp_lut_unit u_dut2 (.x_in(x2), .y_out(y2));

    always_comb begin
        // 1. 零点精确性 + 非零下界与上限有界 [1, 32768]（x1 覆盖全 8-bit 域，无需在 x2 重复）
        if (x1 == 8'd0) assert (y1 == 16'd32768);
        assert (y1 != 16'd0 && y1 <= 16'd32768);

        // 2. 全局单调非增性 + 尾部饱和区 [63..255] 恒值无回绕
        if (x1 <= x2) assert (y1 >= y2);
        if (x1 >= 8'd63 && x2 >= 8'd63) assert (y1 == y2);

        // 3. 防虚假通过覆盖：同时覆盖零点精确值、严格下降区间与尾部饱和钳位区
        cover (x1 == 8'd0 && x2 == 8'd16 && y1 > y2);
        cover (x1 == 8'd63 && x2 >= 8'd64 && y1 == y2);
    end
endmodule

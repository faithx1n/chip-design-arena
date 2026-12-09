// 参考解：八分之一波 [0, pi/4] 对称折叠（单张 33 项共享无符号查找表 + pi/4 正余弦交叉互换与象限符号还原，0 LSB 误差）
module sincos_unit (
    input  logic [7:0]         phase,
    output logic signed [15:0] sin_q14,
    output logic signed [15:0] cos_q14
);
    logic [2:0]  oct;
    logic [4:0]  oct_off;
    logic [5:0]  lut_idx;
    logic [14:0] lo_mag, hi_mag;
    logic [14:0] sin_abs, cos_abs;
    logic        swap_sc, neg_s, neg_c;

    always_comb begin
        oct     = phase[7:5];
        oct_off = phase[4:0];
        lut_idx = oct[0] ? (6'd32 - {1'b0, oct_off}) : {1'b0, oct_off};

        case (lut_idx)
            6'd0:    begin lo_mag = 15'd0;     hi_mag = 15'd16384; end
            6'd1:    begin lo_mag = 15'd402;   hi_mag = 15'd16379; end
            6'd2:    begin lo_mag = 15'd804;   hi_mag = 15'd16364; end
            6'd3:    begin lo_mag = 15'd1205;  hi_mag = 15'd16340; end
            6'd4:    begin lo_mag = 15'd1606;  hi_mag = 15'd16305; end
            6'd5:    begin lo_mag = 15'd2006;  hi_mag = 15'd16261; end
            6'd6:    begin lo_mag = 15'd2404;  hi_mag = 15'd16207; end
            6'd7:    begin lo_mag = 15'd2801;  hi_mag = 15'd16143; end
            6'd8:    begin lo_mag = 15'd3196;  hi_mag = 15'd16069; end
            6'd9:    begin lo_mag = 15'd3590;  hi_mag = 15'd15986; end
            6'd10:   begin lo_mag = 15'd3981;  hi_mag = 15'd15893; end
            6'd11:   begin lo_mag = 15'd4370;  hi_mag = 15'd15791; end
            6'd12:   begin lo_mag = 15'd4756;  hi_mag = 15'd15679; end
            6'd13:   begin lo_mag = 15'd5139;  hi_mag = 15'd15557; end
            6'd14:   begin lo_mag = 15'd5520;  hi_mag = 15'd15426; end
            6'd15:   begin lo_mag = 15'd5897;  hi_mag = 15'd15286; end
            6'd16:   begin lo_mag = 15'd6270;  hi_mag = 15'd15137; end
            6'd17:   begin lo_mag = 15'd6639;  hi_mag = 15'd14978; end
            6'd18:   begin lo_mag = 15'd7005;  hi_mag = 15'd14811; end
            6'd19:   begin lo_mag = 15'd7366;  hi_mag = 15'd14635; end
            6'd20:   begin lo_mag = 15'd7723;  hi_mag = 15'd14449; end
            6'd21:   begin lo_mag = 15'd8076;  hi_mag = 15'd14256; end
            6'd22:   begin lo_mag = 15'd8423;  hi_mag = 15'd14053; end
            6'd23:   begin lo_mag = 15'd8765;  hi_mag = 15'd13842; end
            6'd24:   begin lo_mag = 15'd9102;  hi_mag = 15'd13623; end
            6'd25:   begin lo_mag = 15'd9434;  hi_mag = 15'd13395; end
            6'd26:   begin lo_mag = 15'd9760;  hi_mag = 15'd13160; end
            6'd27:   begin lo_mag = 15'd10080; hi_mag = 15'd12916; end
            6'd28:   begin lo_mag = 15'd10394; hi_mag = 15'd12665; end
            6'd29:   begin lo_mag = 15'd10702; hi_mag = 15'd12406; end
            6'd30:   begin lo_mag = 15'd11003; hi_mag = 15'd12140; end
            6'd31:   begin lo_mag = 15'd11297; hi_mag = 15'd11866; end
            default: begin lo_mag = 15'd11585; hi_mag = 15'd11585; end
        endcase

        swap_sc = oct[1] ^ oct[0];
        neg_s   = oct[2];
        neg_c   = oct[2] ^ oct[1];

        sin_abs = swap_sc ? hi_mag : lo_mag;
        cos_abs = swap_sc ? lo_mag : hi_mag;

        sin_q14 = neg_s ? -$signed({1'b0, sin_abs}) : $signed({1'b0, sin_abs});
        cos_q14 = neg_c ? -$signed({1'b0, cos_abs}) : $signed({1'b0, cos_abs});
    end
endmodule

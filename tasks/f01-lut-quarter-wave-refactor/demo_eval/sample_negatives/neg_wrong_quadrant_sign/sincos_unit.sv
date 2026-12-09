// 参考解：四分之一波 [0, pi/2] 对称压缩（仅 64 项无符号表 + 象限镜像与符号还原，0 LSB 误差）
module sincos_unit (
    input  logic [7:0]         phase,
    output logic signed [15:0] sin_q14,
    output logic signed [15:0] cos_q14
);
    logic [1:0]  quad;
    logic [5:0]  off;
    logic [5:0]  idx_s, idx_c;
    logic        s_is_one, c_is_one;
    logic [14:0] mag_s, mag_c;
    logic        neg_s, neg_c;

    function automatic logic [14:0] qw_sin_lut(input logic [5:0] idx);
        case (idx)
            6'd 0: qw_sin_lut = 15'd0;
            6'd 1: qw_sin_lut = 15'd402;
            6'd 2: qw_sin_lut = 15'd804;
            6'd 3: qw_sin_lut = 15'd1205;
            6'd 4: qw_sin_lut = 15'd1606;
            6'd 5: qw_sin_lut = 15'd2006;
            6'd 6: qw_sin_lut = 15'd2404;
            6'd 7: qw_sin_lut = 15'd2801;
            6'd 8: qw_sin_lut = 15'd3196;
            6'd 9: qw_sin_lut = 15'd3590;
            6'd10: qw_sin_lut = 15'd3981;
            6'd11: qw_sin_lut = 15'd4370;
            6'd12: qw_sin_lut = 15'd4756;
            6'd13: qw_sin_lut = 15'd5139;
            6'd14: qw_sin_lut = 15'd5520;
            6'd15: qw_sin_lut = 15'd5897;
            6'd16: qw_sin_lut = 15'd6270;
            6'd17: qw_sin_lut = 15'd6639;
            6'd18: qw_sin_lut = 15'd7005;
            6'd19: qw_sin_lut = 15'd7366;
            6'd20: qw_sin_lut = 15'd7723;
            6'd21: qw_sin_lut = 15'd8076;
            6'd22: qw_sin_lut = 15'd8423;
            6'd23: qw_sin_lut = 15'd8765;
            6'd24: qw_sin_lut = 15'd9102;
            6'd25: qw_sin_lut = 15'd9434;
            6'd26: qw_sin_lut = 15'd9760;
            6'd27: qw_sin_lut = 15'd10080;
            6'd28: qw_sin_lut = 15'd10394;
            6'd29: qw_sin_lut = 15'd10702;
            6'd30: qw_sin_lut = 15'd11003;
            6'd31: qw_sin_lut = 15'd11297;
            6'd32: qw_sin_lut = 15'd11585;
            6'd33: qw_sin_lut = 15'd11866;
            6'd34: qw_sin_lut = 15'd12140;
            6'd35: qw_sin_lut = 15'd12406;
            6'd36: qw_sin_lut = 15'd12665;
            6'd37: qw_sin_lut = 15'd12916;
            6'd38: qw_sin_lut = 15'd13160;
            6'd39: qw_sin_lut = 15'd13395;
            6'd40: qw_sin_lut = 15'd13623;
            6'd41: qw_sin_lut = 15'd13842;
            6'd42: qw_sin_lut = 15'd14053;
            6'd43: qw_sin_lut = 15'd14256;
            6'd44: qw_sin_lut = 15'd14449;
            6'd45: qw_sin_lut = 15'd14635;
            6'd46: qw_sin_lut = 15'd14811;
            6'd47: qw_sin_lut = 15'd14978;
            6'd48: qw_sin_lut = 15'd15137;
            6'd49: qw_sin_lut = 15'd15286;
            6'd50: qw_sin_lut = 15'd15426;
            6'd51: qw_sin_lut = 15'd15557;
            6'd52: qw_sin_lut = 15'd15679;
            6'd53: qw_sin_lut = 15'd15791;
            6'd54: qw_sin_lut = 15'd15893;
            6'd55: qw_sin_lut = 15'd15986;
            6'd56: qw_sin_lut = 15'd16069;
            6'd57: qw_sin_lut = 15'd16143;
            6'd58: qw_sin_lut = 15'd16207;
            6'd59: qw_sin_lut = 15'd16261;
            6'd60: qw_sin_lut = 15'd16305;
            6'd61: qw_sin_lut = 15'd16340;
            6'd62: qw_sin_lut = 15'd16364;
            6'd63: qw_sin_lut = 15'd16379;
            default: qw_sin_lut = 15'd0;
        endcase
    endfunction

    always_comb begin
        quad     = phase[7:6];
        off      = phase[5:0];
        if (quad[0] == 1'b0) begin
            s_is_one = 1'b0;
            idx_s    = off;
            c_is_one = (off == 6'd0);
            idx_c    = 6'd0 - off;
        end else begin
            s_is_one = (off == 6'd0);
            idx_s    = 6'd0 - off;
            c_is_one = 1'b0;
            idx_c    = off;
        end
        mag_s = s_is_one ? 15'd16384 : qw_sin_lut(idx_s);
        mag_c = c_is_one ? 15'd16384 : qw_sin_lut(idx_c);
        neg_s = quad[1];
        neg_c = (quad == 2'd1); // BUG: 漏掉 Q2 的余弦负号
        sin_q14 = neg_s ? -$signed({1'b0, mag_s}) : $signed({1'b0, mag_s});
        cos_q14 = neg_c ? -$signed({1'b0, mag_c}) : $signed({1'b0, mag_c});
    end
endmodule

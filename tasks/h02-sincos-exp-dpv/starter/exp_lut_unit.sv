// 64-entry exp(-x) monotonic non-increasing Q1.15 LUT unit with saturation clamp.
// Input x_in[7:0] is unsigned Q5.3 fixed-point (x = x_in / 8.0).
// Output y_out[15:0] is unsigned Q1.15 fixed-point: round(32768 * exp(-x)).
// For x_in >= 64 (x >= 8.0), index clamps to 63 (non-zero floor y_out = 12, no wraparound).
module exp_lut_unit (
    input  logic [7:0]  x_in,
    output logic [15:0] y_out
);
    logic [5:0]  idx;
    logic [15:0] lut_val;

    always_comb begin
        idx = (x_in >= 8'd64) ? 6'd63 : x_in[5:0];
        case (idx)
            6'd0:  lut_val = 16'd32768;
            6'd1:  lut_val = 16'd28918;
            6'd2:  lut_val = 16'd25520;
            6'd3:  lut_val = 16'd22521;
            6'd4:  lut_val = 16'd19875;
            6'd5:  lut_val = 16'd17539;
            6'd6:  lut_val = 16'd15479;
            6'd7:  lut_val = 16'd13660;
            6'd8:  lut_val = 16'd12055;
            6'd9:  lut_val = 16'd10638;
            6'd10: lut_val = 16'd9388;
            6'd11: lut_val = 16'd8285;
            6'd12: lut_val = 16'd7312;
            6'd13: lut_val = 16'd6452;
            6'd14: lut_val = 16'd5694;
            6'd15: lut_val = 16'd5025;
            6'd16: lut_val = 16'd4435;
            6'd17: lut_val = 16'd3914;
            6'd18: lut_val = 16'd3454;
            6'd19: lut_val = 16'd3048;
            6'd20: lut_val = 16'd2690;
            6'd21: lut_val = 16'd2374;
            6'd22: lut_val = 16'd2095;
            6'd23: lut_val = 16'd1849;
            6'd24: lut_val = 16'd1631;
            6'd25: lut_val = 16'd1440;
            6'd26: lut_val = 16'd1271;
            6'd27: lut_val = 16'd1121;
            6'd28: lut_val = 16'd990;
            6'd29: lut_val = 16'd873;
            6'd30: lut_val = 16'd771;
            6'd31: lut_val = 16'd680;
            6'd32: lut_val = 16'd600;
            6'd33: lut_val = 16'd530;
            6'd34: lut_val = 16'd467;
            6'd35: lut_val = 16'd412;
            6'd36: lut_val = 16'd364;
            6'd37: lut_val = 16'd321;
            6'd38: lut_val = 16'd283;
            6'd39: lut_val = 16'd250;
            6'd40: lut_val = 16'd221;
            6'd41: lut_val = 16'd195;
            6'd42: lut_val = 16'd172;
            6'd43: lut_val = 16'd152;
            6'd44: lut_val = 16'd134;
            6'd45: lut_val = 16'd118;
            6'd46: lut_val = 16'd104;
            6'd47: lut_val = 16'd92;
            6'd48: lut_val = 16'd81;
            6'd49: lut_val = 16'd72;
            6'd50: lut_val = 16'd63;
            6'd51: lut_val = 16'd56;
            6'd52: lut_val = 16'd49;
            6'd53: lut_val = 16'd43;
            6'd54: lut_val = 16'd38;
            6'd55: lut_val = 16'd34;
            6'd56: lut_val = 16'd30;
            6'd57: lut_val = 16'd26;
            6'd58: lut_val = 16'd23;
            6'd59: lut_val = 16'd21;
            6'd60: lut_val = 16'd18;
            6'd61: lut_val = 16'd16;
            6'd62: lut_val = 16'd14;
            6'd63: lut_val = 16'd12;
            default: lut_val = 16'd12;
        endcase
        y_out = lut_val;
    end
endmodule

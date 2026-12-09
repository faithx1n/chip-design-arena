`timescale 1ns/1ps
// 128 项 2^(-f) ROM：y0[16:0] (Q1.16), dy_neg[8:0] = y0 - y1 >= 0
module msa2_exp_rom (
    input  wire  [6:0]  idx,
    output logic [16:0] y0,
    output logic [8:0]  dy_neg
);
    always_comb begin
        case (idx)
            7'd0: begin y0 = 17'd65536; dy_neg = 9'd354; end
            7'd1: begin y0 = 17'd65182; dy_neg = 9'd352; end
            7'd2: begin y0 = 17'd64830; dy_neg = 9'd350; end
            7'd3: begin y0 = 17'd64480; dy_neg = 9'd348; end
            7'd4: begin y0 = 17'd64132; dy_neg = 9'd347; end
            7'd5: begin y0 = 17'd63785; dy_neg = 9'd344; end
            7'd6: begin y0 = 17'd63441; dy_neg = 9'd343; end
            7'd7: begin y0 = 17'd63098; dy_neg = 9'd341; end
            7'd8: begin y0 = 17'd62757; dy_neg = 9'd338; end
            7'd9: begin y0 = 17'd62419; dy_neg = 9'd338; end
            7'd10: begin y0 = 17'd62081; dy_neg = 9'd335; end
            7'd11: begin y0 = 17'd61746; dy_neg = 9'd333; end
            7'd12: begin y0 = 17'd61413; dy_neg = 9'd332; end
            7'd13: begin y0 = 17'd61081; dy_neg = 9'd330; end
            7'd14: begin y0 = 17'd60751; dy_neg = 9'd328; end
            7'd15: begin y0 = 17'd60423; dy_neg = 9'd326; end
            7'd16: begin y0 = 17'd60097; dy_neg = 9'd325; end
            7'd17: begin y0 = 17'd59772; dy_neg = 9'd323; end
            7'd18: begin y0 = 17'd59449; dy_neg = 9'd321; end
            7'd19: begin y0 = 17'd59128; dy_neg = 9'd319; end
            7'd20: begin y0 = 17'd58809; dy_neg = 9'd318; end
            7'd21: begin y0 = 17'd58491; dy_neg = 9'd315; end
            7'd22: begin y0 = 17'd58176; dy_neg = 9'd315; end
            7'd23: begin y0 = 17'd57861; dy_neg = 9'd312; end
            7'd24: begin y0 = 17'd57549; dy_neg = 9'd311; end
            7'd25: begin y0 = 17'd57238; dy_neg = 9'd309; end
            7'd26: begin y0 = 17'd56929; dy_neg = 9'd307; end
            7'd27: begin y0 = 17'd56622; dy_neg = 9'd306; end
            7'd28: begin y0 = 17'd56316; dy_neg = 9'd304; end
            7'd29: begin y0 = 17'd56012; dy_neg = 9'd303; end
            7'd30: begin y0 = 17'd55709; dy_neg = 9'd301; end
            7'd31: begin y0 = 17'd55408; dy_neg = 9'd299; end
            7'd32: begin y0 = 17'd55109; dy_neg = 9'd298; end
            7'd33: begin y0 = 17'd54811; dy_neg = 9'd296; end
            7'd34: begin y0 = 17'd54515; dy_neg = 9'd294; end
            7'd35: begin y0 = 17'd54221; dy_neg = 9'd293; end
            7'd36: begin y0 = 17'd53928; dy_neg = 9'd291; end
            7'd37: begin y0 = 17'd53637; dy_neg = 9'd290; end
            7'd38: begin y0 = 17'd53347; dy_neg = 9'd288; end
            7'd39: begin y0 = 17'd53059; dy_neg = 9'd286; end
            7'd40: begin y0 = 17'd52773; dy_neg = 9'd285; end
            7'd41: begin y0 = 17'd52488; dy_neg = 9'd284; end
            7'd42: begin y0 = 17'd52204; dy_neg = 9'd282; end
            7'd43: begin y0 = 17'd51922; dy_neg = 9'd280; end
            7'd44: begin y0 = 17'd51642; dy_neg = 9'd279; end
            7'd45: begin y0 = 17'd51363; dy_neg = 9'd278; end
            7'd46: begin y0 = 17'd51085; dy_neg = 9'd275; end
            7'd47: begin y0 = 17'd50810; dy_neg = 9'd275; end
            7'd48: begin y0 = 17'd50535; dy_neg = 9'd273; end
            7'd49: begin y0 = 17'd50262; dy_neg = 9'd271; end
            7'd50: begin y0 = 17'd49991; dy_neg = 9'd270; end
            7'd51: begin y0 = 17'd49721; dy_neg = 9'd269; end
            7'd52: begin y0 = 17'd49452; dy_neg = 9'd267; end
            7'd53: begin y0 = 17'd49185; dy_neg = 9'd265; end
            7'd54: begin y0 = 17'd48920; dy_neg = 9'd265; end
            7'd55: begin y0 = 17'd48655; dy_neg = 9'd262; end
            7'd56: begin y0 = 17'd48393; dy_neg = 9'd262; end
            7'd57: begin y0 = 17'd48131; dy_neg = 9'd260; end
            7'd58: begin y0 = 17'd47871; dy_neg = 9'd258; end
            7'd59: begin y0 = 17'd47613; dy_neg = 9'd257; end
            7'd60: begin y0 = 17'd47356; dy_neg = 9'd256; end
            7'd61: begin y0 = 17'd47100; dy_neg = 9'd254; end
            7'd62: begin y0 = 17'd46846; dy_neg = 9'd253; end
            7'd63: begin y0 = 17'd46593; dy_neg = 9'd252; end
            7'd64: begin y0 = 17'd46341; dy_neg = 9'd250; end
            7'd65: begin y0 = 17'd46091; dy_neg = 9'd249; end
            7'd66: begin y0 = 17'd45842; dy_neg = 9'd248; end
            7'd67: begin y0 = 17'd45594; dy_neg = 9'd246; end
            7'd68: begin y0 = 17'd45348; dy_neg = 9'd245; end
            7'd69: begin y0 = 17'd45103; dy_neg = 9'd244; end
            7'd70: begin y0 = 17'd44859; dy_neg = 9'd242; end
            7'd71: begin y0 = 17'd44617; dy_neg = 9'd241; end
            7'd72: begin y0 = 17'd44376; dy_neg = 9'd239; end
            7'd73: begin y0 = 17'd44137; dy_neg = 9'd239; end
            7'd74: begin y0 = 17'd43898; dy_neg = 9'd237; end
            7'd75: begin y0 = 17'd43661; dy_neg = 9'd236; end
            7'd76: begin y0 = 17'd43425; dy_neg = 9'd234; end
            7'd77: begin y0 = 17'd43191; dy_neg = 9'd233; end
            7'd78: begin y0 = 17'd42958; dy_neg = 9'd232; end
            7'd79: begin y0 = 17'd42726; dy_neg = 9'd231; end
            7'd80: begin y0 = 17'd42495; dy_neg = 9'd230; end
            7'd81: begin y0 = 17'd42265; dy_neg = 9'd228; end
            7'd82: begin y0 = 17'd42037; dy_neg = 9'd227; end
            7'd83: begin y0 = 17'd41810; dy_neg = 9'd226; end
            7'd84: begin y0 = 17'd41584; dy_neg = 9'd224; end
            7'd85: begin y0 = 17'd41360; dy_neg = 9'd224; end
            7'd86: begin y0 = 17'd41136; dy_neg = 9'd222; end
            7'd87: begin y0 = 17'd40914; dy_neg = 9'd221; end
            7'd88: begin y0 = 17'd40693; dy_neg = 9'd220; end
            7'd89: begin y0 = 17'd40473; dy_neg = 9'd218; end
            7'd90: begin y0 = 17'd40255; dy_neg = 9'd218; end
            7'd91: begin y0 = 17'd40037; dy_neg = 9'd216; end
            7'd92: begin y0 = 17'd39821; dy_neg = 9'd215; end
            7'd93: begin y0 = 17'd39606; dy_neg = 9'd214; end
            7'd94: begin y0 = 17'd39392; dy_neg = 9'd212; end
            7'd95: begin y0 = 17'd39180; dy_neg = 9'd212; end
            7'd96: begin y0 = 17'd38968; dy_neg = 9'd211; end
            7'd97: begin y0 = 17'd38757; dy_neg = 9'd209; end
            7'd98: begin y0 = 17'd38548; dy_neg = 9'd208; end
            7'd99: begin y0 = 17'd38340; dy_neg = 9'd207; end
            7'd100: begin y0 = 17'd38133; dy_neg = 9'd206; end
            7'd101: begin y0 = 17'd37927; dy_neg = 9'd205; end
            7'd102: begin y0 = 17'd37722; dy_neg = 9'd204; end
            7'd103: begin y0 = 17'd37518; dy_neg = 9'd202; end
            7'd104: begin y0 = 17'd37316; dy_neg = 9'd202; end
            7'd105: begin y0 = 17'd37114; dy_neg = 9'd200; end
            7'd106: begin y0 = 17'd36914; dy_neg = 9'd199; end
            7'd107: begin y0 = 17'd36715; dy_neg = 9'd199; end
            7'd108: begin y0 = 17'd36516; dy_neg = 9'd197; end
            7'd109: begin y0 = 17'd36319; dy_neg = 9'd196; end
            7'd110: begin y0 = 17'd36123; dy_neg = 9'd195; end
            7'd111: begin y0 = 17'd35928; dy_neg = 9'd194; end
            7'd112: begin y0 = 17'd35734; dy_neg = 9'd193; end
            7'd113: begin y0 = 17'd35541; dy_neg = 9'd192; end
            7'd114: begin y0 = 17'd35349; dy_neg = 9'd191; end
            7'd115: begin y0 = 17'd35158; dy_neg = 9'd190; end
            7'd116: begin y0 = 17'd34968; dy_neg = 9'd189; end
            7'd117: begin y0 = 17'd34779; dy_neg = 9'd188; end
            7'd118: begin y0 = 17'd34591; dy_neg = 9'd186; end
            7'd119: begin y0 = 17'd34405; dy_neg = 9'd186; end
            7'd120: begin y0 = 17'd34219; dy_neg = 9'd185; end
            7'd121: begin y0 = 17'd34034; dy_neg = 9'd184; end
            7'd122: begin y0 = 17'd33850; dy_neg = 9'd183; end
            7'd123: begin y0 = 17'd33667; dy_neg = 9'd181; end
            7'd124: begin y0 = 17'd33486; dy_neg = 9'd181; end
            7'd125: begin y0 = 17'd33305; dy_neg = 9'd180; end
            7'd126: begin y0 = 17'd33125; dy_neg = 9'd179; end
            7'd127: begin y0 = 17'd32946; dy_neg = 9'd178; end
            default: begin y0 = 17'd65536; dy_neg = 9'd0; end
        endcase
    end
endmodule

// 2 级流水 exp(dx) 单元：输入有符号 36-bit dx_q12 (Q23.12)，输出无符号 17-bit w_q16 (Q1.16)
module msa2_exp_pipe (
    input  wire               clk,
    input  wire               rst_n,
    input  wire signed [35:0] dx_q12,
    output logic       [16:0] w_q16
);
    localparam [17:0]        LOG2E  = 18'd94548;
    localparam signed [35:0] DX_MIN = -36'sd65536; // -16.0 in Q12

    logic [16:0] neg_dx;
    always_comb begin
        if (dx_q12 >= 36'sd0) begin
            neg_dx = 17'd0;
        end else if (dx_q12 <= DX_MIN) begin
            neg_dx = 17'd65536;
        end else begin
            // 此时 -65535 <= dx_q12 <= -1，取反恒在 [1, 65535]，绝不回绕
            neg_dx = 17'(-dx_q12);
        end
    end

    // 仅寄存高 19 bit (y_full[34:16])，直接省去 16 个无用触发器！
    wire [34:0] y_full = {18'd0, neg_dx} * {17'd0, LOG2E};
    logic [18:0] y_hi_r;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) y_hi_r <= 19'd0;
        else        y_hi_r <= y_full[34:16];
    end

    wire [6:0] i_part = y_hi_r[18:12];
    wire [6:0] idx    = y_hi_r[11:5];
    wire [4:0] frac   = y_hi_r[4:0];

    wire [16:0] rom_y0;
    wire [8:0]  rom_dy;
    msa2_exp_rom u_rom (.idx(idx), .y0(rom_y0), .dy_neg(rom_dy));

    wire [13:0] interp_prod = {5'd0, rom_dy} * {9'd0, frac};
    wire [16:0] mant        = rom_y0 - {8'd0, interp_prod[13:5]};

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) w_q16 <= 17'd0;
        else        w_q16 <= (i_part > 7'd18) ? 17'd0 : (mant >> i_part[4:0]);
    end
    wire _unused_ok = &{1'b0, y_full[15:0], interp_prod[4:0]};
endmodule

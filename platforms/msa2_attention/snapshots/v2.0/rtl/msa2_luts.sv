// 由 gen_luts.py 自动生成，禁止手改
`timescale 1ns/1ps

// 128 项四分之一波 sin ROM：y0[15:0] (Q15), dy[8:0] = y1 - y0 >= 0
module msa2_qw_sin_rom (
    input  wire [6:0]  idx,
    output logic [15:0] y0,
    output logic [8:0]  dy
);
    always_comb begin
        case (idx)
            7'd0: begin y0 = 16'd0; dy = 9'd402; end
            7'd1: begin y0 = 16'd402; dy = 9'd402; end
            7'd2: begin y0 = 16'd804; dy = 9'd402; end
            7'd3: begin y0 = 16'd1206; dy = 9'd402; end
            7'd4: begin y0 = 16'd1608; dy = 9'd401; end
            7'd5: begin y0 = 16'd2009; dy = 9'd402; end
            7'd6: begin y0 = 16'd2411; dy = 9'd400; end
            7'd7: begin y0 = 16'd2811; dy = 9'd401; end
            7'd8: begin y0 = 16'd3212; dy = 9'd400; end
            7'd9: begin y0 = 16'd3612; dy = 9'd399; end
            7'd10: begin y0 = 16'd4011; dy = 9'd399; end
            7'd11: begin y0 = 16'd4410; dy = 9'd398; end
            7'd12: begin y0 = 16'd4808; dy = 9'd397; end
            7'd13: begin y0 = 16'd5205; dy = 9'd397; end
            7'd14: begin y0 = 16'd5602; dy = 9'd396; end
            7'd15: begin y0 = 16'd5998; dy = 9'd395; end
            7'd16: begin y0 = 16'd6393; dy = 9'd394; end
            7'd17: begin y0 = 16'd6787; dy = 9'd393; end
            7'd18: begin y0 = 16'd7180; dy = 9'd391; end
            7'd19: begin y0 = 16'd7571; dy = 9'd391; end
            7'd20: begin y0 = 16'd7962; dy = 9'd389; end
            7'd21: begin y0 = 16'd8351; dy = 9'd389; end
            7'd22: begin y0 = 16'd8740; dy = 9'd387; end
            7'd23: begin y0 = 16'd9127; dy = 9'd385; end
            7'd24: begin y0 = 16'd9512; dy = 9'd384; end
            7'd25: begin y0 = 16'd9896; dy = 9'd383; end
            7'd26: begin y0 = 16'd10279; dy = 9'd381; end
            7'd27: begin y0 = 16'd10660; dy = 9'd379; end
            7'd28: begin y0 = 16'd11039; dy = 9'd378; end
            7'd29: begin y0 = 16'd11417; dy = 9'd376; end
            7'd30: begin y0 = 16'd11793; dy = 9'd374; end
            7'd31: begin y0 = 16'd12167; dy = 9'd373; end
            7'd32: begin y0 = 16'd12540; dy = 9'd370; end
            7'd33: begin y0 = 16'd12910; dy = 9'd369; end
            7'd34: begin y0 = 16'd13279; dy = 9'd367; end
            7'd35: begin y0 = 16'd13646; dy = 9'd364; end
            7'd36: begin y0 = 16'd14010; dy = 9'd363; end
            7'd37: begin y0 = 16'd14373; dy = 9'd360; end
            7'd38: begin y0 = 16'd14733; dy = 9'd358; end
            7'd39: begin y0 = 16'd15091; dy = 9'd356; end
            7'd40: begin y0 = 16'd15447; dy = 9'd353; end
            7'd41: begin y0 = 16'd15800; dy = 9'd351; end
            7'd42: begin y0 = 16'd16151; dy = 9'd349; end
            7'd43: begin y0 = 16'd16500; dy = 9'd346; end
            7'd44: begin y0 = 16'd16846; dy = 9'd344; end
            7'd45: begin y0 = 16'd17190; dy = 9'd341; end
            7'd46: begin y0 = 16'd17531; dy = 9'd338; end
            7'd47: begin y0 = 16'd17869; dy = 9'd336; end
            7'd48: begin y0 = 16'd18205; dy = 9'd333; end
            7'd49: begin y0 = 16'd18538; dy = 9'd330; end
            7'd50: begin y0 = 16'd18868; dy = 9'd327; end
            7'd51: begin y0 = 16'd19195; dy = 9'd325; end
            7'd52: begin y0 = 16'd19520; dy = 9'd321; end
            7'd53: begin y0 = 16'd19841; dy = 9'd319; end
            7'd54: begin y0 = 16'd20160; dy = 9'd315; end
            7'd55: begin y0 = 16'd20475; dy = 9'd313; end
            7'd56: begin y0 = 16'd20788; dy = 9'd309; end
            7'd57: begin y0 = 16'd21097; dy = 9'd306; end
            7'd58: begin y0 = 16'd21403; dy = 9'd303; end
            7'd59: begin y0 = 16'd21706; dy = 9'd300; end
            7'd60: begin y0 = 16'd22006; dy = 9'd296; end
            7'd61: begin y0 = 16'd22302; dy = 9'd293; end
            7'd62: begin y0 = 16'd22595; dy = 9'd289; end
            7'd63: begin y0 = 16'd22884; dy = 9'd286; end
            7'd64: begin y0 = 16'd23170; dy = 9'd283; end
            7'd65: begin y0 = 16'd23453; dy = 9'd279; end
            7'd66: begin y0 = 16'd23732; dy = 9'd276; end
            7'd67: begin y0 = 16'd24008; dy = 9'd271; end
            7'd68: begin y0 = 16'd24279; dy = 9'd269; end
            7'd69: begin y0 = 16'd24548; dy = 9'd264; end
            7'd70: begin y0 = 16'd24812; dy = 9'd261; end
            7'd71: begin y0 = 16'd25073; dy = 9'd257; end
            7'd72: begin y0 = 16'd25330; dy = 9'd253; end
            7'd73: begin y0 = 16'd25583; dy = 9'd250; end
            7'd74: begin y0 = 16'd25833; dy = 9'd245; end
            7'd75: begin y0 = 16'd26078; dy = 9'd242; end
            7'd76: begin y0 = 16'd26320; dy = 9'd237; end
            7'd77: begin y0 = 16'd26557; dy = 9'd234; end
            7'd78: begin y0 = 16'd26791; dy = 9'd229; end
            7'd79: begin y0 = 16'd27020; dy = 9'd226; end
            7'd80: begin y0 = 16'd27246; dy = 9'd221; end
            7'd81: begin y0 = 16'd27467; dy = 9'd217; end
            7'd82: begin y0 = 16'd27684; dy = 9'd213; end
            7'd83: begin y0 = 16'd27897; dy = 9'd209; end
            7'd84: begin y0 = 16'd28106; dy = 9'd205; end
            7'd85: begin y0 = 16'd28311; dy = 9'd200; end
            7'd86: begin y0 = 16'd28511; dy = 9'd196; end
            7'd87: begin y0 = 16'd28707; dy = 9'd192; end
            7'd88: begin y0 = 16'd28899; dy = 9'd187; end
            7'd89: begin y0 = 16'd29086; dy = 9'd183; end
            7'd90: begin y0 = 16'd29269; dy = 9'd179; end
            7'd91: begin y0 = 16'd29448; dy = 9'd174; end
            7'd92: begin y0 = 16'd29622; dy = 9'd170; end
            7'd93: begin y0 = 16'd29792; dy = 9'd165; end
            7'd94: begin y0 = 16'd29957; dy = 9'd161; end
            7'd95: begin y0 = 16'd30118; dy = 9'd156; end
            7'd96: begin y0 = 16'd30274; dy = 9'd151; end
            7'd97: begin y0 = 16'd30425; dy = 9'd147; end
            7'd98: begin y0 = 16'd30572; dy = 9'd143; end
            7'd99: begin y0 = 16'd30715; dy = 9'd138; end
            7'd100: begin y0 = 16'd30853; dy = 9'd133; end
            7'd101: begin y0 = 16'd30986; dy = 9'd128; end
            7'd102: begin y0 = 16'd31114; dy = 9'd124; end
            7'd103: begin y0 = 16'd31238; dy = 9'd119; end
            7'd104: begin y0 = 16'd31357; dy = 9'd114; end
            7'd105: begin y0 = 16'd31471; dy = 9'd110; end
            7'd106: begin y0 = 16'd31581; dy = 9'd105; end
            7'd107: begin y0 = 16'd31686; dy = 9'd100; end
            7'd108: begin y0 = 16'd31786; dy = 9'd95; end
            7'd109: begin y0 = 16'd31881; dy = 9'd91; end
            7'd110: begin y0 = 16'd31972; dy = 9'd86; end
            7'd111: begin y0 = 16'd32058; dy = 9'd80; end
            7'd112: begin y0 = 16'd32138; dy = 9'd76; end
            7'd113: begin y0 = 16'd32214; dy = 9'd72; end
            7'd114: begin y0 = 16'd32286; dy = 9'd66; end
            7'd115: begin y0 = 16'd32352; dy = 9'd61; end
            7'd116: begin y0 = 16'd32413; dy = 9'd57; end
            7'd117: begin y0 = 16'd32470; dy = 9'd52; end
            7'd118: begin y0 = 16'd32522; dy = 9'd46; end
            7'd119: begin y0 = 16'd32568; dy = 9'd42; end
            7'd120: begin y0 = 16'd32610; dy = 9'd37; end
            7'd121: begin y0 = 16'd32647; dy = 9'd32; end
            7'd122: begin y0 = 16'd32679; dy = 9'd27; end
            7'd123: begin y0 = 16'd32706; dy = 9'd23; end
            7'd124: begin y0 = 16'd32729; dy = 9'd17; end
            7'd125: begin y0 = 16'd32746; dy = 9'd12; end
            7'd126: begin y0 = 16'd32758; dy = 9'd8; end
            7'd127: begin y0 = 16'd32766; dy = 9'd2; end
            default: begin y0 = 16'd0; dy = 9'd0; end
        endcase
    end
endmodule

// 2 级流水四分之一波 sin/cos 单元：46-bit 圈数定点 (F=46 mod 1.0) -> 有符号 17-bit Q1.15
module msa2_qw_sincos (
    input  wire               clk,
    input  wire               rst_n,
    input  wire [45:0]        turn,
    output logic signed [16:0] cos_q15,
    output logic signed [16:0] sin_q15
);
    wire [1:0]  quad  = turn[45:44];
    wire [43:0] rem   = turn[43:0];
    wire [6:0]  idx_s = rem[43:37];
    wire [9:0]  fr_s  = rem[36:27];

    wire        c_is_one = (rem == 44'd0);
    wire [43:0] rem_c    = 44'd0 - rem;
    wire [6:0]  idx_c    = c_is_one ? 7'd0 : rem_c[43:37];
    wire [9:0]  fr_c     = c_is_one ? 10'd0 : rem_c[36:27];

    wire [15:0] sy0, cy0;
    wire [8:0]  sdy, cdy;
    msa2_qw_sin_rom u_rom_s (.idx(idx_s), .y0(sy0), .dy(sdy));
    msa2_qw_sin_rom u_rom_c (.idx(idx_c), .y0(cy0), .dy(cdy));

    logic [1:0]  quad_r;
    logic        c_is_one_r;
    logic [15:0] sy0_r, cy0_r;
    logic [8:0]  sdy_r, cdy_r;
    logic [9:0]  frs_r, frc_r;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            quad_r     <= 2'd0;
            c_is_one_r <= 1'b1;
            sy0_r      <= 16'd0;
            cy0_r      <= 16'd0;
            sdy_r      <= 9'd0;
            cdy_r      <= 9'd0;
            frs_r      <= 10'd0;
            frc_r      <= 10'd0;
        end else begin
            quad_r     <= quad;
            c_is_one_r <= c_is_one;
            sy0_r      <= sy0;
            cy0_r      <= cy0;
            sdy_r      <= sdy;
            cdy_r      <= cdy;
            frs_r      <= fr_s;
            frc_r      <= fr_c;
        end
    end

    wire [18:0] smul   = {10'd0, sdy_r} * {9'd0, frs_r};
    wire [18:0] cmul   = {10'd0, cdy_r} * {9'd0, frc_r};
    wire [16:0] s_base = {1'b0, sy0_r} + {8'd0, smul[18:10]};
    wire [16:0] c_base = c_is_one_r ? 17'd32768 : ({1'b0, cy0_r} + {8'd0, cmul[18:10]});

    wire signed [16:0] s_pos = $signed(s_base);
    wire signed [16:0] c_pos = $signed(c_base);

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cos_q15 <= 17'sd32768;
            sin_q15 <= 17'sd0;
        end else begin
            case (quad_r)
                2'd0:    begin cos_q15 <=  c_pos; sin_q15 <=  s_pos; end
                2'd1:    begin cos_q15 <= -s_pos; sin_q15 <=  c_pos; end
                2'd2:    begin cos_q15 <= -c_pos; sin_q15 <= -s_pos; end
                default: begin cos_q15 <=  s_pos; sin_q15 <= -c_pos; end
            endcase
        end
    end
    wire _unused_ok = &{1'b0, rem_c[26:0], smul[9:0], cmul[9:0]};
endmodule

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

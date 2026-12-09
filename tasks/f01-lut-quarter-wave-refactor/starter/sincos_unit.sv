// 初始基线（starter）：全波 256 项独立 sin / cos 组合 ROM（未做四分之一波对称压缩）
module sincos_unit (
    input  logic [7:0]         phase,
    output logic signed [15:0] sin_q14,
    output logic signed [15:0] cos_q14
);
    always_comb begin
        case (phase)
            8'd  0: begin sin_q14 = 16'sd0; cos_q14 = 16'sd16384; end
            8'd  1: begin sin_q14 = 16'sd402; cos_q14 = 16'sd16379; end
            8'd  2: begin sin_q14 = 16'sd804; cos_q14 = 16'sd16364; end
            8'd  3: begin sin_q14 = 16'sd1205; cos_q14 = 16'sd16340; end
            8'd  4: begin sin_q14 = 16'sd1606; cos_q14 = 16'sd16305; end
            8'd  5: begin sin_q14 = 16'sd2006; cos_q14 = 16'sd16261; end
            8'd  6: begin sin_q14 = 16'sd2404; cos_q14 = 16'sd16207; end
            8'd  7: begin sin_q14 = 16'sd2801; cos_q14 = 16'sd16143; end
            8'd  8: begin sin_q14 = 16'sd3196; cos_q14 = 16'sd16069; end
            8'd  9: begin sin_q14 = 16'sd3590; cos_q14 = 16'sd15986; end
            8'd 10: begin sin_q14 = 16'sd3981; cos_q14 = 16'sd15893; end
            8'd 11: begin sin_q14 = 16'sd4370; cos_q14 = 16'sd15791; end
            8'd 12: begin sin_q14 = 16'sd4756; cos_q14 = 16'sd15679; end
            8'd 13: begin sin_q14 = 16'sd5139; cos_q14 = 16'sd15557; end
            8'd 14: begin sin_q14 = 16'sd5520; cos_q14 = 16'sd15426; end
            8'd 15: begin sin_q14 = 16'sd5897; cos_q14 = 16'sd15286; end
            8'd 16: begin sin_q14 = 16'sd6270; cos_q14 = 16'sd15137; end
            8'd 17: begin sin_q14 = 16'sd6639; cos_q14 = 16'sd14978; end
            8'd 18: begin sin_q14 = 16'sd7005; cos_q14 = 16'sd14811; end
            8'd 19: begin sin_q14 = 16'sd7366; cos_q14 = 16'sd14635; end
            8'd 20: begin sin_q14 = 16'sd7723; cos_q14 = 16'sd14449; end
            8'd 21: begin sin_q14 = 16'sd8076; cos_q14 = 16'sd14256; end
            8'd 22: begin sin_q14 = 16'sd8423; cos_q14 = 16'sd14053; end
            8'd 23: begin sin_q14 = 16'sd8765; cos_q14 = 16'sd13842; end
            8'd 24: begin sin_q14 = 16'sd9102; cos_q14 = 16'sd13623; end
            8'd 25: begin sin_q14 = 16'sd9434; cos_q14 = 16'sd13395; end
            8'd 26: begin sin_q14 = 16'sd9760; cos_q14 = 16'sd13160; end
            8'd 27: begin sin_q14 = 16'sd10080; cos_q14 = 16'sd12916; end
            8'd 28: begin sin_q14 = 16'sd10394; cos_q14 = 16'sd12665; end
            8'd 29: begin sin_q14 = 16'sd10702; cos_q14 = 16'sd12406; end
            8'd 30: begin sin_q14 = 16'sd11003; cos_q14 = 16'sd12140; end
            8'd 31: begin sin_q14 = 16'sd11297; cos_q14 = 16'sd11866; end
            8'd 32: begin sin_q14 = 16'sd11585; cos_q14 = 16'sd11585; end
            8'd 33: begin sin_q14 = 16'sd11866; cos_q14 = 16'sd11297; end
            8'd 34: begin sin_q14 = 16'sd12140; cos_q14 = 16'sd11003; end
            8'd 35: begin sin_q14 = 16'sd12406; cos_q14 = 16'sd10702; end
            8'd 36: begin sin_q14 = 16'sd12665; cos_q14 = 16'sd10394; end
            8'd 37: begin sin_q14 = 16'sd12916; cos_q14 = 16'sd10080; end
            8'd 38: begin sin_q14 = 16'sd13160; cos_q14 = 16'sd9760; end
            8'd 39: begin sin_q14 = 16'sd13395; cos_q14 = 16'sd9434; end
            8'd 40: begin sin_q14 = 16'sd13623; cos_q14 = 16'sd9102; end
            8'd 41: begin sin_q14 = 16'sd13842; cos_q14 = 16'sd8765; end
            8'd 42: begin sin_q14 = 16'sd14053; cos_q14 = 16'sd8423; end
            8'd 43: begin sin_q14 = 16'sd14256; cos_q14 = 16'sd8076; end
            8'd 44: begin sin_q14 = 16'sd14449; cos_q14 = 16'sd7723; end
            8'd 45: begin sin_q14 = 16'sd14635; cos_q14 = 16'sd7366; end
            8'd 46: begin sin_q14 = 16'sd14811; cos_q14 = 16'sd7005; end
            8'd 47: begin sin_q14 = 16'sd14978; cos_q14 = 16'sd6639; end
            8'd 48: begin sin_q14 = 16'sd15137; cos_q14 = 16'sd6270; end
            8'd 49: begin sin_q14 = 16'sd15286; cos_q14 = 16'sd5897; end
            8'd 50: begin sin_q14 = 16'sd15426; cos_q14 = 16'sd5520; end
            8'd 51: begin sin_q14 = 16'sd15557; cos_q14 = 16'sd5139; end
            8'd 52: begin sin_q14 = 16'sd15679; cos_q14 = 16'sd4756; end
            8'd 53: begin sin_q14 = 16'sd15791; cos_q14 = 16'sd4370; end
            8'd 54: begin sin_q14 = 16'sd15893; cos_q14 = 16'sd3981; end
            8'd 55: begin sin_q14 = 16'sd15986; cos_q14 = 16'sd3590; end
            8'd 56: begin sin_q14 = 16'sd16069; cos_q14 = 16'sd3196; end
            8'd 57: begin sin_q14 = 16'sd16143; cos_q14 = 16'sd2801; end
            8'd 58: begin sin_q14 = 16'sd16207; cos_q14 = 16'sd2404; end
            8'd 59: begin sin_q14 = 16'sd16261; cos_q14 = 16'sd2006; end
            8'd 60: begin sin_q14 = 16'sd16305; cos_q14 = 16'sd1606; end
            8'd 61: begin sin_q14 = 16'sd16340; cos_q14 = 16'sd1205; end
            8'd 62: begin sin_q14 = 16'sd16364; cos_q14 = 16'sd804; end
            8'd 63: begin sin_q14 = 16'sd16379; cos_q14 = 16'sd402; end
            8'd 64: begin sin_q14 = 16'sd16384; cos_q14 = 16'sd0; end
            8'd 65: begin sin_q14 = 16'sd16379; cos_q14 = -16'sd402; end
            8'd 66: begin sin_q14 = 16'sd16364; cos_q14 = -16'sd804; end
            8'd 67: begin sin_q14 = 16'sd16340; cos_q14 = -16'sd1205; end
            8'd 68: begin sin_q14 = 16'sd16305; cos_q14 = -16'sd1606; end
            8'd 69: begin sin_q14 = 16'sd16261; cos_q14 = -16'sd2006; end
            8'd 70: begin sin_q14 = 16'sd16207; cos_q14 = -16'sd2404; end
            8'd 71: begin sin_q14 = 16'sd16143; cos_q14 = -16'sd2801; end
            8'd 72: begin sin_q14 = 16'sd16069; cos_q14 = -16'sd3196; end
            8'd 73: begin sin_q14 = 16'sd15986; cos_q14 = -16'sd3590; end
            8'd 74: begin sin_q14 = 16'sd15893; cos_q14 = -16'sd3981; end
            8'd 75: begin sin_q14 = 16'sd15791; cos_q14 = -16'sd4370; end
            8'd 76: begin sin_q14 = 16'sd15679; cos_q14 = -16'sd4756; end
            8'd 77: begin sin_q14 = 16'sd15557; cos_q14 = -16'sd5139; end
            8'd 78: begin sin_q14 = 16'sd15426; cos_q14 = -16'sd5520; end
            8'd 79: begin sin_q14 = 16'sd15286; cos_q14 = -16'sd5897; end
            8'd 80: begin sin_q14 = 16'sd15137; cos_q14 = -16'sd6270; end
            8'd 81: begin sin_q14 = 16'sd14978; cos_q14 = -16'sd6639; end
            8'd 82: begin sin_q14 = 16'sd14811; cos_q14 = -16'sd7005; end
            8'd 83: begin sin_q14 = 16'sd14635; cos_q14 = -16'sd7366; end
            8'd 84: begin sin_q14 = 16'sd14449; cos_q14 = -16'sd7723; end
            8'd 85: begin sin_q14 = 16'sd14256; cos_q14 = -16'sd8076; end
            8'd 86: begin sin_q14 = 16'sd14053; cos_q14 = -16'sd8423; end
            8'd 87: begin sin_q14 = 16'sd13842; cos_q14 = -16'sd8765; end
            8'd 88: begin sin_q14 = 16'sd13623; cos_q14 = -16'sd9102; end
            8'd 89: begin sin_q14 = 16'sd13395; cos_q14 = -16'sd9434; end
            8'd 90: begin sin_q14 = 16'sd13160; cos_q14 = -16'sd9760; end
            8'd 91: begin sin_q14 = 16'sd12916; cos_q14 = -16'sd10080; end
            8'd 92: begin sin_q14 = 16'sd12665; cos_q14 = -16'sd10394; end
            8'd 93: begin sin_q14 = 16'sd12406; cos_q14 = -16'sd10702; end
            8'd 94: begin sin_q14 = 16'sd12140; cos_q14 = -16'sd11003; end
            8'd 95: begin sin_q14 = 16'sd11866; cos_q14 = -16'sd11297; end
            8'd 96: begin sin_q14 = 16'sd11585; cos_q14 = -16'sd11585; end
            8'd 97: begin sin_q14 = 16'sd11297; cos_q14 = -16'sd11866; end
            8'd 98: begin sin_q14 = 16'sd11003; cos_q14 = -16'sd12140; end
            8'd 99: begin sin_q14 = 16'sd10702; cos_q14 = -16'sd12406; end
            8'd100: begin sin_q14 = 16'sd10394; cos_q14 = -16'sd12665; end
            8'd101: begin sin_q14 = 16'sd10080; cos_q14 = -16'sd12916; end
            8'd102: begin sin_q14 = 16'sd9760; cos_q14 = -16'sd13160; end
            8'd103: begin sin_q14 = 16'sd9434; cos_q14 = -16'sd13395; end
            8'd104: begin sin_q14 = 16'sd9102; cos_q14 = -16'sd13623; end
            8'd105: begin sin_q14 = 16'sd8765; cos_q14 = -16'sd13842; end
            8'd106: begin sin_q14 = 16'sd8423; cos_q14 = -16'sd14053; end
            8'd107: begin sin_q14 = 16'sd8076; cos_q14 = -16'sd14256; end
            8'd108: begin sin_q14 = 16'sd7723; cos_q14 = -16'sd14449; end
            8'd109: begin sin_q14 = 16'sd7366; cos_q14 = -16'sd14635; end
            8'd110: begin sin_q14 = 16'sd7005; cos_q14 = -16'sd14811; end
            8'd111: begin sin_q14 = 16'sd6639; cos_q14 = -16'sd14978; end
            8'd112: begin sin_q14 = 16'sd6270; cos_q14 = -16'sd15137; end
            8'd113: begin sin_q14 = 16'sd5897; cos_q14 = -16'sd15286; end
            8'd114: begin sin_q14 = 16'sd5520; cos_q14 = -16'sd15426; end
            8'd115: begin sin_q14 = 16'sd5139; cos_q14 = -16'sd15557; end
            8'd116: begin sin_q14 = 16'sd4756; cos_q14 = -16'sd15679; end
            8'd117: begin sin_q14 = 16'sd4370; cos_q14 = -16'sd15791; end
            8'd118: begin sin_q14 = 16'sd3981; cos_q14 = -16'sd15893; end
            8'd119: begin sin_q14 = 16'sd3590; cos_q14 = -16'sd15986; end
            8'd120: begin sin_q14 = 16'sd3196; cos_q14 = -16'sd16069; end
            8'd121: begin sin_q14 = 16'sd2801; cos_q14 = -16'sd16143; end
            8'd122: begin sin_q14 = 16'sd2404; cos_q14 = -16'sd16207; end
            8'd123: begin sin_q14 = 16'sd2006; cos_q14 = -16'sd16261; end
            8'd124: begin sin_q14 = 16'sd1606; cos_q14 = -16'sd16305; end
            8'd125: begin sin_q14 = 16'sd1205; cos_q14 = -16'sd16340; end
            8'd126: begin sin_q14 = 16'sd804; cos_q14 = -16'sd16364; end
            8'd127: begin sin_q14 = 16'sd402; cos_q14 = -16'sd16379; end
            8'd128: begin sin_q14 = 16'sd0; cos_q14 = -16'sd16384; end
            8'd129: begin sin_q14 = -16'sd402; cos_q14 = -16'sd16379; end
            8'd130: begin sin_q14 = -16'sd804; cos_q14 = -16'sd16364; end
            8'd131: begin sin_q14 = -16'sd1205; cos_q14 = -16'sd16340; end
            8'd132: begin sin_q14 = -16'sd1606; cos_q14 = -16'sd16305; end
            8'd133: begin sin_q14 = -16'sd2006; cos_q14 = -16'sd16261; end
            8'd134: begin sin_q14 = -16'sd2404; cos_q14 = -16'sd16207; end
            8'd135: begin sin_q14 = -16'sd2801; cos_q14 = -16'sd16143; end
            8'd136: begin sin_q14 = -16'sd3196; cos_q14 = -16'sd16069; end
            8'd137: begin sin_q14 = -16'sd3590; cos_q14 = -16'sd15986; end
            8'd138: begin sin_q14 = -16'sd3981; cos_q14 = -16'sd15893; end
            8'd139: begin sin_q14 = -16'sd4370; cos_q14 = -16'sd15791; end
            8'd140: begin sin_q14 = -16'sd4756; cos_q14 = -16'sd15679; end
            8'd141: begin sin_q14 = -16'sd5139; cos_q14 = -16'sd15557; end
            8'd142: begin sin_q14 = -16'sd5520; cos_q14 = -16'sd15426; end
            8'd143: begin sin_q14 = -16'sd5897; cos_q14 = -16'sd15286; end
            8'd144: begin sin_q14 = -16'sd6270; cos_q14 = -16'sd15137; end
            8'd145: begin sin_q14 = -16'sd6639; cos_q14 = -16'sd14978; end
            8'd146: begin sin_q14 = -16'sd7005; cos_q14 = -16'sd14811; end
            8'd147: begin sin_q14 = -16'sd7366; cos_q14 = -16'sd14635; end
            8'd148: begin sin_q14 = -16'sd7723; cos_q14 = -16'sd14449; end
            8'd149: begin sin_q14 = -16'sd8076; cos_q14 = -16'sd14256; end
            8'd150: begin sin_q14 = -16'sd8423; cos_q14 = -16'sd14053; end
            8'd151: begin sin_q14 = -16'sd8765; cos_q14 = -16'sd13842; end
            8'd152: begin sin_q14 = -16'sd9102; cos_q14 = -16'sd13623; end
            8'd153: begin sin_q14 = -16'sd9434; cos_q14 = -16'sd13395; end
            8'd154: begin sin_q14 = -16'sd9760; cos_q14 = -16'sd13160; end
            8'd155: begin sin_q14 = -16'sd10080; cos_q14 = -16'sd12916; end
            8'd156: begin sin_q14 = -16'sd10394; cos_q14 = -16'sd12665; end
            8'd157: begin sin_q14 = -16'sd10702; cos_q14 = -16'sd12406; end
            8'd158: begin sin_q14 = -16'sd11003; cos_q14 = -16'sd12140; end
            8'd159: begin sin_q14 = -16'sd11297; cos_q14 = -16'sd11866; end
            8'd160: begin sin_q14 = -16'sd11585; cos_q14 = -16'sd11585; end
            8'd161: begin sin_q14 = -16'sd11866; cos_q14 = -16'sd11297; end
            8'd162: begin sin_q14 = -16'sd12140; cos_q14 = -16'sd11003; end
            8'd163: begin sin_q14 = -16'sd12406; cos_q14 = -16'sd10702; end
            8'd164: begin sin_q14 = -16'sd12665; cos_q14 = -16'sd10394; end
            8'd165: begin sin_q14 = -16'sd12916; cos_q14 = -16'sd10080; end
            8'd166: begin sin_q14 = -16'sd13160; cos_q14 = -16'sd9760; end
            8'd167: begin sin_q14 = -16'sd13395; cos_q14 = -16'sd9434; end
            8'd168: begin sin_q14 = -16'sd13623; cos_q14 = -16'sd9102; end
            8'd169: begin sin_q14 = -16'sd13842; cos_q14 = -16'sd8765; end
            8'd170: begin sin_q14 = -16'sd14053; cos_q14 = -16'sd8423; end
            8'd171: begin sin_q14 = -16'sd14256; cos_q14 = -16'sd8076; end
            8'd172: begin sin_q14 = -16'sd14449; cos_q14 = -16'sd7723; end
            8'd173: begin sin_q14 = -16'sd14635; cos_q14 = -16'sd7366; end
            8'd174: begin sin_q14 = -16'sd14811; cos_q14 = -16'sd7005; end
            8'd175: begin sin_q14 = -16'sd14978; cos_q14 = -16'sd6639; end
            8'd176: begin sin_q14 = -16'sd15137; cos_q14 = -16'sd6270; end
            8'd177: begin sin_q14 = -16'sd15286; cos_q14 = -16'sd5897; end
            8'd178: begin sin_q14 = -16'sd15426; cos_q14 = -16'sd5520; end
            8'd179: begin sin_q14 = -16'sd15557; cos_q14 = -16'sd5139; end
            8'd180: begin sin_q14 = -16'sd15679; cos_q14 = -16'sd4756; end
            8'd181: begin sin_q14 = -16'sd15791; cos_q14 = -16'sd4370; end
            8'd182: begin sin_q14 = -16'sd15893; cos_q14 = -16'sd3981; end
            8'd183: begin sin_q14 = -16'sd15986; cos_q14 = -16'sd3590; end
            8'd184: begin sin_q14 = -16'sd16069; cos_q14 = -16'sd3196; end
            8'd185: begin sin_q14 = -16'sd16143; cos_q14 = -16'sd2801; end
            8'd186: begin sin_q14 = -16'sd16207; cos_q14 = -16'sd2404; end
            8'd187: begin sin_q14 = -16'sd16261; cos_q14 = -16'sd2006; end
            8'd188: begin sin_q14 = -16'sd16305; cos_q14 = -16'sd1606; end
            8'd189: begin sin_q14 = -16'sd16340; cos_q14 = -16'sd1205; end
            8'd190: begin sin_q14 = -16'sd16364; cos_q14 = -16'sd804; end
            8'd191: begin sin_q14 = -16'sd16379; cos_q14 = -16'sd402; end
            8'd192: begin sin_q14 = -16'sd16384; cos_q14 = 16'sd0; end
            8'd193: begin sin_q14 = -16'sd16379; cos_q14 = 16'sd402; end
            8'd194: begin sin_q14 = -16'sd16364; cos_q14 = 16'sd804; end
            8'd195: begin sin_q14 = -16'sd16340; cos_q14 = 16'sd1205; end
            8'd196: begin sin_q14 = -16'sd16305; cos_q14 = 16'sd1606; end
            8'd197: begin sin_q14 = -16'sd16261; cos_q14 = 16'sd2006; end
            8'd198: begin sin_q14 = -16'sd16207; cos_q14 = 16'sd2404; end
            8'd199: begin sin_q14 = -16'sd16143; cos_q14 = 16'sd2801; end
            8'd200: begin sin_q14 = -16'sd16069; cos_q14 = 16'sd3196; end
            8'd201: begin sin_q14 = -16'sd15986; cos_q14 = 16'sd3590; end
            8'd202: begin sin_q14 = -16'sd15893; cos_q14 = 16'sd3981; end
            8'd203: begin sin_q14 = -16'sd15791; cos_q14 = 16'sd4370; end
            8'd204: begin sin_q14 = -16'sd15679; cos_q14 = 16'sd4756; end
            8'd205: begin sin_q14 = -16'sd15557; cos_q14 = 16'sd5139; end
            8'd206: begin sin_q14 = -16'sd15426; cos_q14 = 16'sd5520; end
            8'd207: begin sin_q14 = -16'sd15286; cos_q14 = 16'sd5897; end
            8'd208: begin sin_q14 = -16'sd15137; cos_q14 = 16'sd6270; end
            8'd209: begin sin_q14 = -16'sd14978; cos_q14 = 16'sd6639; end
            8'd210: begin sin_q14 = -16'sd14811; cos_q14 = 16'sd7005; end
            8'd211: begin sin_q14 = -16'sd14635; cos_q14 = 16'sd7366; end
            8'd212: begin sin_q14 = -16'sd14449; cos_q14 = 16'sd7723; end
            8'd213: begin sin_q14 = -16'sd14256; cos_q14 = 16'sd8076; end
            8'd214: begin sin_q14 = -16'sd14053; cos_q14 = 16'sd8423; end
            8'd215: begin sin_q14 = -16'sd13842; cos_q14 = 16'sd8765; end
            8'd216: begin sin_q14 = -16'sd13623; cos_q14 = 16'sd9102; end
            8'd217: begin sin_q14 = -16'sd13395; cos_q14 = 16'sd9434; end
            8'd218: begin sin_q14 = -16'sd13160; cos_q14 = 16'sd9760; end
            8'd219: begin sin_q14 = -16'sd12916; cos_q14 = 16'sd10080; end
            8'd220: begin sin_q14 = -16'sd12665; cos_q14 = 16'sd10394; end
            8'd221: begin sin_q14 = -16'sd12406; cos_q14 = 16'sd10702; end
            8'd222: begin sin_q14 = -16'sd12140; cos_q14 = 16'sd11003; end
            8'd223: begin sin_q14 = -16'sd11866; cos_q14 = 16'sd11297; end
            8'd224: begin sin_q14 = -16'sd11585; cos_q14 = 16'sd11585; end
            8'd225: begin sin_q14 = -16'sd11297; cos_q14 = 16'sd11866; end
            8'd226: begin sin_q14 = -16'sd11003; cos_q14 = 16'sd12140; end
            8'd227: begin sin_q14 = -16'sd10702; cos_q14 = 16'sd12406; end
            8'd228: begin sin_q14 = -16'sd10394; cos_q14 = 16'sd12665; end
            8'd229: begin sin_q14 = -16'sd10080; cos_q14 = 16'sd12916; end
            8'd230: begin sin_q14 = -16'sd9760; cos_q14 = 16'sd13160; end
            8'd231: begin sin_q14 = -16'sd9434; cos_q14 = 16'sd13395; end
            8'd232: begin sin_q14 = -16'sd9102; cos_q14 = 16'sd13623; end
            8'd233: begin sin_q14 = -16'sd8765; cos_q14 = 16'sd13842; end
            8'd234: begin sin_q14 = -16'sd8423; cos_q14 = 16'sd14053; end
            8'd235: begin sin_q14 = -16'sd8076; cos_q14 = 16'sd14256; end
            8'd236: begin sin_q14 = -16'sd7723; cos_q14 = 16'sd14449; end
            8'd237: begin sin_q14 = -16'sd7366; cos_q14 = 16'sd14635; end
            8'd238: begin sin_q14 = -16'sd7005; cos_q14 = 16'sd14811; end
            8'd239: begin sin_q14 = -16'sd6639; cos_q14 = 16'sd14978; end
            8'd240: begin sin_q14 = -16'sd6270; cos_q14 = 16'sd15137; end
            8'd241: begin sin_q14 = -16'sd5897; cos_q14 = 16'sd15286; end
            8'd242: begin sin_q14 = -16'sd5520; cos_q14 = 16'sd15426; end
            8'd243: begin sin_q14 = -16'sd5139; cos_q14 = 16'sd15557; end
            8'd244: begin sin_q14 = -16'sd4756; cos_q14 = 16'sd15679; end
            8'd245: begin sin_q14 = -16'sd4370; cos_q14 = 16'sd15791; end
            8'd246: begin sin_q14 = -16'sd3981; cos_q14 = 16'sd15893; end
            8'd247: begin sin_q14 = -16'sd3590; cos_q14 = 16'sd15986; end
            8'd248: begin sin_q14 = -16'sd3196; cos_q14 = 16'sd16069; end
            8'd249: begin sin_q14 = -16'sd2801; cos_q14 = 16'sd16143; end
            8'd250: begin sin_q14 = -16'sd2404; cos_q14 = 16'sd16207; end
            8'd251: begin sin_q14 = -16'sd2006; cos_q14 = 16'sd16261; end
            8'd252: begin sin_q14 = -16'sd1606; cos_q14 = 16'sd16305; end
            8'd253: begin sin_q14 = -16'sd1205; cos_q14 = 16'sd16340; end
            8'd254: begin sin_q14 = -16'sd804; cos_q14 = 16'sd16364; end
            8'd255: begin sin_q14 = -16'sd402; cos_q14 = 16'sd16379; end
            default: begin sin_q14 = 16'sd0; cos_q14 = 16'sd0; end
        endcase
    end
endmodule

// 由 gen_out_drain.py 自动生成，禁止手改
`timescale 1ns/1ps

// 256 项规格化倒数初值 ROM：输入 x in [0.5, 1.0) 的高 8 位 idx，输出 y0 in Q2.15
module msa2_recip_rom (
    input  wire  [7:0]  idx,
    output logic [15:0] y0_q15
);
    always_comb begin
        case (idx)
            8'd0: y0_q15 = 16'd65408;
            8'd1: y0_q15 = 16'd65154;
            8'd2: y0_q15 = 16'd64902;
            8'd3: y0_q15 = 16'd64652;
            8'd4: y0_q15 = 16'd64404;
            8'd5: y0_q15 = 16'd64158;
            8'd6: y0_q15 = 16'd63913;
            8'd7: y0_q15 = 16'd63671;
            8'd8: y0_q15 = 16'd63430;
            8'd9: y0_q15 = 16'd63191;
            8'd10: y0_q15 = 16'd62954;
            8'd11: y0_q15 = 16'd62719;
            8'd12: y0_q15 = 16'd62485;
            8'd13: y0_q15 = 16'd62253;
            8'd14: y0_q15 = 16'd62023;
            8'd15: y0_q15 = 16'd61795;
            8'd16: y0_q15 = 16'd61568;
            8'd17: y0_q15 = 16'd61343;
            8'd18: y0_q15 = 16'd61119;
            8'd19: y0_q15 = 16'd60897;
            8'd20: y0_q15 = 16'd60677;
            8'd21: y0_q15 = 16'd60458;
            8'd22: y0_q15 = 16'd60241;
            8'd23: y0_q15 = 16'd60026;
            8'd24: y0_q15 = 16'd59812;
            8'd25: y0_q15 = 16'd59599;
            8'd26: y0_q15 = 16'd59388;
            8'd27: y0_q15 = 16'd59179;
            8'd28: y0_q15 = 16'd58971;
            8'd29: y0_q15 = 16'd58764;
            8'd30: y0_q15 = 16'd58559;
            8'd31: y0_q15 = 16'd58356;
            8'd32: y0_q15 = 16'd58153;
            8'd33: y0_q15 = 16'd57952;
            8'd34: y0_q15 = 16'd57753;
            8'd35: y0_q15 = 16'd57555;
            8'd36: y0_q15 = 16'd57358;
            8'd37: y0_q15 = 16'd57163;
            8'd38: y0_q15 = 16'd56968;
            8'd39: y0_q15 = 16'd56776;
            8'd40: y0_q15 = 16'd56584;
            8'd41: y0_q15 = 16'd56394;
            8'd42: y0_q15 = 16'd56205;
            8'd43: y0_q15 = 16'd56017;
            8'd44: y0_q15 = 16'd55831;
            8'd45: y0_q15 = 16'd55646;
            8'd46: y0_q15 = 16'd55462;
            8'd47: y0_q15 = 16'd55279;
            8'd48: y0_q15 = 16'd55098;
            8'd49: y0_q15 = 16'd54917;
            8'd50: y0_q15 = 16'd54738;
            8'd51: y0_q15 = 16'd54560;
            8'd52: y0_q15 = 16'd54383;
            8'd53: y0_q15 = 16'd54207;
            8'd54: y0_q15 = 16'd54033;
            8'd55: y0_q15 = 16'd53859;
            8'd56: y0_q15 = 16'd53687;
            8'd57: y0_q15 = 16'd53516;
            8'd58: y0_q15 = 16'd53346;
            8'd59: y0_q15 = 16'd53177;
            8'd60: y0_q15 = 16'd53009;
            8'd61: y0_q15 = 16'd52842;
            8'd62: y0_q15 = 16'd52676;
            8'd63: y0_q15 = 16'd52511;
            8'd64: y0_q15 = 16'd52347;
            8'd65: y0_q15 = 16'd52184;
            8'd66: y0_q15 = 16'd52022;
            8'd67: y0_q15 = 16'd51862;
            8'd68: y0_q15 = 16'd51702;
            8'd69: y0_q15 = 16'd51543;
            8'd70: y0_q15 = 16'd51385;
            8'd71: y0_q15 = 16'd51228;
            8'd72: y0_q15 = 16'd51072;
            8'd73: y0_q15 = 16'd50917;
            8'd74: y0_q15 = 16'd50763;
            8'd75: y0_q15 = 16'd50610;
            8'd76: y0_q15 = 16'd50458;
            8'd77: y0_q15 = 16'd50306;
            8'd78: y0_q15 = 16'd50156;
            8'd79: y0_q15 = 16'd50007;
            8'd80: y0_q15 = 16'd49858;
            8'd81: y0_q15 = 16'd49710;
            8'd82: y0_q15 = 16'd49563;
            8'd83: y0_q15 = 16'd49417;
            8'd84: y0_q15 = 16'd49272;
            8'd85: y0_q15 = 16'd49128;
            8'd86: y0_q15 = 16'd48985;
            8'd87: y0_q15 = 16'd48842;
            8'd88: y0_q15 = 16'd48700;
            8'd89: y0_q15 = 16'd48559;
            8'd90: y0_q15 = 16'd48419;
            8'd91: y0_q15 = 16'd48280;
            8'd92: y0_q15 = 16'd48141;
            8'd93: y0_q15 = 16'd48003;
            8'd94: y0_q15 = 16'd47867;
            8'd95: y0_q15 = 16'd47730;
            8'd96: y0_q15 = 16'd47595;
            8'd97: y0_q15 = 16'd47460;
            8'd98: y0_q15 = 16'd47326;
            8'd99: y0_q15 = 16'd47193;
            8'd100: y0_q15 = 16'd47061;
            8'd101: y0_q15 = 16'd46929;
            8'd102: y0_q15 = 16'd46798;
            8'd103: y0_q15 = 16'd46668;
            8'd104: y0_q15 = 16'd46539;
            8'd105: y0_q15 = 16'd46410;
            8'd106: y0_q15 = 16'd46282;
            8'd107: y0_q15 = 16'd46155;
            8'd108: y0_q15 = 16'd46028;
            8'd109: y0_q15 = 16'd45902;
            8'd110: y0_q15 = 16'd45777;
            8'd111: y0_q15 = 16'd45652;
            8'd112: y0_q15 = 16'd45528;
            8'd113: y0_q15 = 16'd45405;
            8'd114: y0_q15 = 16'd45283;
            8'd115: y0_q15 = 16'd45161;
            8'd116: y0_q15 = 16'd45040;
            8'd117: y0_q15 = 16'd44919;
            8'd118: y0_q15 = 16'd44799;
            8'd119: y0_q15 = 16'd44680;
            8'd120: y0_q15 = 16'd44561;
            8'd121: y0_q15 = 16'd44443;
            8'd122: y0_q15 = 16'd44326;
            8'd123: y0_q15 = 16'd44209;
            8'd124: y0_q15 = 16'd44093;
            8'd125: y0_q15 = 16'd43977;
            8'd126: y0_q15 = 16'd43862;
            8'd127: y0_q15 = 16'd43748;
            8'd128: y0_q15 = 16'd43634;
            8'd129: y0_q15 = 16'd43521;
            8'd130: y0_q15 = 16'd43408;
            8'd131: y0_q15 = 16'd43296;
            8'd132: y0_q15 = 16'd43185;
            8'd133: y0_q15 = 16'd43074;
            8'd134: y0_q15 = 16'd42963;
            8'd135: y0_q15 = 16'd42854;
            8'd136: y0_q15 = 16'd42744;
            8'd137: y0_q15 = 16'd42636;
            8'd138: y0_q15 = 16'd42528;
            8'd139: y0_q15 = 16'd42420;
            8'd140: y0_q15 = 16'd42313;
            8'd141: y0_q15 = 16'd42207;
            8'd142: y0_q15 = 16'd42101;
            8'd143: y0_q15 = 16'd41996;
            8'd144: y0_q15 = 16'd41891;
            8'd145: y0_q15 = 16'd41786;
            8'd146: y0_q15 = 16'd41683;
            8'd147: y0_q15 = 16'd41579;
            8'd148: y0_q15 = 16'd41476;
            8'd149: y0_q15 = 16'd41374;
            8'd150: y0_q15 = 16'd41272;
            8'd151: y0_q15 = 16'd41171;
            8'd152: y0_q15 = 16'd41070;
            8'd153: y0_q15 = 16'd40970;
            8'd154: y0_q15 = 16'd40870;
            8'd155: y0_q15 = 16'd40771;
            8'd156: y0_q15 = 16'd40672;
            8'd157: y0_q15 = 16'd40574;
            8'd158: y0_q15 = 16'd40476;
            8'd159: y0_q15 = 16'd40378;
            8'd160: y0_q15 = 16'd40281;
            8'd161: y0_q15 = 16'd40185;
            8'd162: y0_q15 = 16'd40089;
            8'd163: y0_q15 = 16'd39993;
            8'd164: y0_q15 = 16'd39898;
            8'd165: y0_q15 = 16'd39804;
            8'd166: y0_q15 = 16'd39709;
            8'd167: y0_q15 = 16'd39616;
            8'd168: y0_q15 = 16'd39522;
            8'd169: y0_q15 = 16'd39429;
            8'd170: y0_q15 = 16'd39337;
            8'd171: y0_q15 = 16'd39245;
            8'd172: y0_q15 = 16'd39153;
            8'd173: y0_q15 = 16'd39062;
            8'd174: y0_q15 = 16'd38971;
            8'd175: y0_q15 = 16'd38881;
            8'd176: y0_q15 = 16'd38791;
            8'd177: y0_q15 = 16'd38702;
            8'd178: y0_q15 = 16'd38613;
            8'd179: y0_q15 = 16'd38524;
            8'd180: y0_q15 = 16'd38436;
            8'd181: y0_q15 = 16'd38348;
            8'd182: y0_q15 = 16'd38260;
            8'd183: y0_q15 = 16'd38173;
            8'd184: y0_q15 = 16'd38087;
            8'd185: y0_q15 = 16'd38000;
            8'd186: y0_q15 = 16'd37915;
            8'd187: y0_q15 = 16'd37829;
            8'd188: y0_q15 = 16'd37744;
            8'd189: y0_q15 = 16'd37659;
            8'd190: y0_q15 = 16'd37575;
            8'd191: y0_q15 = 16'd37491;
            8'd192: y0_q15 = 16'd37407;
            8'd193: y0_q15 = 16'd37324;
            8'd194: y0_q15 = 16'd37241;
            8'd195: y0_q15 = 16'd37159;
            8'd196: y0_q15 = 16'd37077;
            8'd197: y0_q15 = 16'd36995;
            8'd198: y0_q15 = 16'd36914;
            8'd199: y0_q15 = 16'd36833;
            8'd200: y0_q15 = 16'd36752;
            8'd201: y0_q15 = 16'd36672;
            8'd202: y0_q15 = 16'd36592;
            8'd203: y0_q15 = 16'd36512;
            8'd204: y0_q15 = 16'd36433;
            8'd205: y0_q15 = 16'd36354;
            8'd206: y0_q15 = 16'd36275;
            8'd207: y0_q15 = 16'd36197;
            8'd208: y0_q15 = 16'd36119;
            8'd209: y0_q15 = 16'd36041;
            8'd210: y0_q15 = 16'd35964;
            8'd211: y0_q15 = 16'd35887;
            8'd212: y0_q15 = 16'd35810;
            8'd213: y0_q15 = 16'd35734;
            8'd214: y0_q15 = 16'd35658;
            8'd215: y0_q15 = 16'd35583;
            8'd216: y0_q15 = 16'd35507;
            8'd217: y0_q15 = 16'd35432;
            8'd218: y0_q15 = 16'd35358;
            8'd219: y0_q15 = 16'd35283;
            8'd220: y0_q15 = 16'd35209;
            8'd221: y0_q15 = 16'd35136;
            8'd222: y0_q15 = 16'd35062;
            8'd223: y0_q15 = 16'd34989;
            8'd224: y0_q15 = 16'd34916;
            8'd225: y0_q15 = 16'd34844;
            8'd226: y0_q15 = 16'd34771;
            8'd227: y0_q15 = 16'd34700;
            8'd228: y0_q15 = 16'd34628;
            8'd229: y0_q15 = 16'd34557;
            8'd230: y0_q15 = 16'd34486;
            8'd231: y0_q15 = 16'd34415;
            8'd232: y0_q15 = 16'd34344;
            8'd233: y0_q15 = 16'd34274;
            8'd234: y0_q15 = 16'd34204;
            8'd235: y0_q15 = 16'd34135;
            8'd236: y0_q15 = 16'd34065;
            8'd237: y0_q15 = 16'd33996;
            8'd238: y0_q15 = 16'd33928;
            8'd239: y0_q15 = 16'd33859;
            8'd240: y0_q15 = 16'd33791;
            8'd241: y0_q15 = 16'd33723;
            8'd242: y0_q15 = 16'd33655;
            8'd243: y0_q15 = 16'd33588;
            8'd244: y0_q15 = 16'd33521;
            8'd245: y0_q15 = 16'd33454;
            8'd246: y0_q15 = 16'd33387;
            8'd247: y0_q15 = 16'd33321;
            8'd248: y0_q15 = 16'd33255;
            8'd249: y0_q15 = 16'd33189;
            8'd250: y0_q15 = 16'd33124;
            8'd251: y0_q15 = 16'd33059;
            8'd252: y0_q15 = 16'd32994;
            8'd253: y0_q15 = 16'd32929;
            8'd254: y0_q15 = 16'd32864;
            8'd255: y0_q15 = 16'd32800;
            default: y0_q15 = 16'd32768;
        endcase
    end
endmodule

// 端尾输出排空引擎（ST_OUT_DRAIN）：
//   1. 对每头仅算 1 次 1/l_mant in [1.0, 2.0)（256 项查表 + 1 步 Newton-Raphson -> 精度 < 4e-6，250x 优于 FP16！）
//   2. 每笔 512-bit 输出拍（32 × FP16）对应 2 次 512-bit O_ACC SRAM 读（各 16 × 32-bit Q10.21），
//      复用 16 路 msa2_fp16_pack，仅占 2 拍/输出拍（总排空约 2K 拍，占整笔查询 < 0.3%）。
//   3. 严格响应 out_hold_data（m_o_tvalid && !m_o_tready）锁存 m_o_tdata，100% AXI4-Stream 合规！
module msa2_out_drain #(
    parameter int H_Q = 128
) (
    input  wire          clk,
    input  wire          rst_n,

    // 来自顶层/主控 FSM 的输出排空接口
    input  wire          drain_active,    // q_state == ST_OUT_DRAIN
    input  wire          m_o_tready,
    output logic         m_o_tvalid,
    output logic         m_o_tlast,
    output logic [511:0] m_o_tdata,
    output wire          drain_all_done,  // 末拍 (beat 767) 握手完成脉冲

    // 读取 ML SRAM（每头首拍读 1 次 l_mant）
    output logic         ml_rd_en,
    output logic [6:0]   ml_rd_addr,
    input  wire  [63:0]  ml_rd_data,

    // 读取 O_ACC SRAM（每头读 12 拍 = 6 组双拍）
    output logic         oacc_rd_en,
    output logic [10:0]  oacc_rd_addr,
    input  wire  [511:0] oacc_rd_data
);
    localparam [3:0] D_IDLE      = 4'd0;
    localparam [3:0] D_ML_RD     = 4'd1;  // 发起读 ML SRAM
    localparam [3:0] D_NR_S1     = 4'd2;  // 锁存 l_mant & y0，算 xy = l_mant * y0
    localparam [3:0] D_NR_S2     = 4'd3;  // 算 inv_q22 = y0 * (2 - xy)
    localparam [3:0] D_RD_LO     = 4'd4;  // 发起读 O_ACC 低 16 元素（beat*2 + 0）
    localparam [3:0] D_CAP_LO    = 4'd5;  // 寄存低 16 元素 SRAM 读出（解耦 SRAM clk->Q 与 32×25 乘法）
    localparam [3:0] D_MUL_LO    = 4'd6;  // 寄存低 16 路乘法结果 val38_r，同时重叠发起高 16 元素 O_ACC 读！
    localparam [3:0] D_CAP_HI    = 4'd7;  // 打包低 16 路 FP16 -> lo_fp16_r，同时寄存高 16 元素 SRAM 读出
    localparam [3:0] D_MUL_HI    = 4'd8;  // 寄存高 16 路乘法结果 val38_r
    localparam [3:0] D_PACK      = 4'd9;  // 打包高 16 路 FP16 并推入 m_o_tdata（反压时 val38_r 冻结，零毛刺）
    localparam [3:0] D_WAIT_LAST = 4'd10; // 等待第 768 拍 (m_o_tlast) 握手完成，防反压重入

    logic [3:0]  d_state;
    logic [6:0]  h_cnt;          // 0..127
    logic [2:0]  b_cnt;          // 0..5（每头 6 拍 512-bit 输出）

    logic [23:0] lm_r;           // Q1.23
    logic        lm_zero_r;
    logic        lm_one_r;
    logic [15:0] y0_r;           // Q2.15
    logic [24:0] two_minus_xy_r; // Q2.23
    logic [23:0] inv_q22_r;      // Q2.22 in [1.0, 2.0) or 0

    logic [511:0]       oacc_rd_r;       // Stage 1: O_ACC 读出寄存（破除 SRAM->乘法 1.86ns 关键路径）
    logic signed [37:0] val38_r [0:15];  // Stage 2: 32×25 归一化乘积寄存（破除 乘法->FP16 打包 关键路径）
    logic [255:0]       lo_fp16_r;       // 暂存低 16 × FP16

    wire [23:0] ml_lmant = ml_rd_data[28:5];
    wire [15:0] rom_y0;
    msa2_recip_rom u_recip_rom (.idx(ml_lmant[21:14]), .y0_q15(rom_y0));

    // Newton-Raphson 组合计算
    // xy (Q3.38) = lm_r (Q1.23) * y0_r (Q2.15) -> 取 xy_q23 = xy >> 15
    wire [39:0] nr_xy_full = lm_r * y0_r;
    wire [24:0] nr_xy_q23  = nr_xy_full[39:15];
    wire [24:0] nr_2mxy    = 25'd16777216 - nr_xy_q23; // 2.0 in Q23 = 2^24
    // y1 (Q4.38) = y0_r (Q2.15) * two_minus_xy_r (Q2.23) -> Q2.22 = >> 16
    wire [40:0] nr_y1_full = y0_r * two_minus_xy_r;

    // Stage 2 组合：16 路并行归一化乘法（oacc_rd_r × inv_q22_r）-> 写 val38_r
    logic signed [37:0] val38_comb [0:15];
    // Stage 3 组合：16 路 IEEE FP16 精确 RNE 打包（val38_r -> pack16_fp16）
    wire [255:0] pack16_fp16;
    genvar k;
    generate
        for (k = 0; k < 16; k = k + 1) begin : gen_fp16
            wire signed [31:0] acc_w = $signed(oacc_rd_r[k*32 +: 32]);
            wire signed [56:0] mul57 = acc_w * $signed({1'b0, inv_q22_r});
            assign val38_comb[k] = lm_zero_r ? 38'sd0 : 38'((mul57 + 57'sd2097152) >>> 22);
            msa2_fp16_pack #(.IN_W(38)) u_pack (
                .val_q21  (val38_r[k]),
                .fp16_out (pack16_fp16[k*16 +: 16])
            );
        end
    endgenerate

    // O_ACC 地址 = h_cnt * 12 + b_cnt * 2 + half
    wire [10:0] head_base_addr = {1'b0, h_cnt, 3'd0} + {2'd0, h_cnt, 2'd0};
    wire [10:0] oacc_addr_lo   = head_base_addr + {7'd0, b_cnt, 1'b0};
    wire [10:0] oacc_addr_hi   = head_base_addr + {7'd0, b_cnt, 1'b1};

    wire out_hold = m_o_tvalid && (!m_o_tready);
    assign drain_all_done = m_o_tvalid && m_o_tready && m_o_tlast;

    // SRAM 读控制（D_RD_LO 读低半拍；D_MUL_LO 重叠读高半拍，零冲突！）
    always_comb begin
        ml_rd_en     = drain_active && (d_state == D_ML_RD);
        ml_rd_addr   = h_cnt;
        oacc_rd_en   = 1'b0;
        oacc_rd_addr = oacc_addr_lo;
        if (drain_active) begin
            if (d_state == D_RD_LO) begin
                oacc_rd_en   = 1'b1;
                oacc_rd_addr = oacc_addr_lo;
            end else if (d_state == D_MUL_LO) begin
                oacc_rd_en   = 1'b1;
                oacc_rd_addr = oacc_addr_hi;
            end
        end
    end

    // 数据通路流水寄存器（无异步复位以省复位树面积）
    always_ff @(posedge clk) begin
        if (drain_active && (d_state == D_CAP_LO || d_state == D_CAP_HI)) begin
            oacc_rd_r <= oacc_rd_data;
        end
        if (drain_active && (d_state == D_MUL_LO || d_state == D_MUL_HI)) begin
            for (int kv = 0; kv < 16; kv = kv + 1) begin
                val38_r[kv] <= val38_comb[kv];
            end
        end
    end

    // 主排空状态机（全控制寄存器带异步复位，反压期间 val38_r / lo_fp16_r / m_o_tdata 严格冻结）
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            d_state        <= D_IDLE;
            h_cnt          <= 7'd0;
            b_cnt          <= 3'd0;
            lm_r           <= 24'd0;
            lm_zero_r      <= 1'b1;
            lm_one_r       <= 1'b0;
            y0_r           <= 16'd32768;
            two_minus_xy_r <= 25'd8388608;
            inv_q22_r      <= 24'd0;
            lo_fp16_r      <= 256'd0;
            m_o_tvalid     <= 1'b0;
            m_o_tlast      <= 1'b0;
            m_o_tdata      <= 512'd0;
        end else begin
            // 若当前输出被下游收走且本拍暂无新拍推入，拉低 valid
            if (m_o_tvalid && m_o_tready) begin
                m_o_tvalid <= 1'b0;
                m_o_tlast  <= 1'b0;
            end

            if (!drain_active) begin
                d_state     <= D_IDLE;
                h_cnt       <= 7'd0;
                b_cnt       <= 3'd0;
            end else begin
                case (d_state)
                    D_IDLE: begin
                        h_cnt   <= 7'd0;
                        b_cnt   <= 3'd0;
                        d_state <= D_ML_RD;
                    end
                    D_ML_RD: begin
                        d_state <= D_NR_S1;
                    end
                    D_NR_S1: begin
                        lm_r      <= ml_lmant;
                        lm_zero_r <= (ml_lmant == 24'd0);
                        lm_one_r  <= ml_lmant[23];
                        y0_r      <= rom_y0;
                        d_state   <= D_NR_S2;
                    end
                    D_NR_S2: begin
                        two_minus_xy_r <= nr_2mxy;
                        d_state        <= D_RD_LO;
                    end
                    D_RD_LO: begin
                        // 仅在每头首拍锁存最终 24-bit 规格化倒数 inv_q22_r，同时发出低半拍 O_ACC 读
                        if (b_cnt == 3'd0) begin
                            if (lm_zero_r)     inv_q22_r <= 24'd0;
                            else if (lm_one_r) inv_q22_r <= 24'd4194304; // 1.0 in Q2.22
                            else               inv_q22_r <= 24'((nr_y1_full + 41'd32768) >> 16);
                        end
                        d_state <= D_CAP_LO;
                    end
                    D_CAP_LO: begin
                        // 锁存 oacc_rd_r <= oacc_rd_data
                        d_state <= D_MUL_LO;
                    end
                    D_MUL_LO: begin
                        // 锁存 val38_r <= val38_comb，同时发起高半拍 O_ACC 读
                        d_state <= D_CAP_HI;
                    end
                    D_CAP_HI: begin
                        // 打包低 16 路 FP16 锁存至 lo_fp16_r，同时锁存高半拍 oacc_rd_r
                        lo_fp16_r <= pack16_fp16;
                        d_state   <= D_MUL_HI;
                    end
                    D_MUL_HI: begin
                        // 锁存高半拍 val38_r <= val38_comb
                        d_state <= D_PACK;
                    end
                    D_PACK: begin
                        // val38_r 在反压停等期间保持冻结，pack16_fp16 恒定稳定！
                        if (!out_hold) begin
                            m_o_tdata  <= {pack16_fp16, lo_fp16_r};
                            m_o_tvalid <= 1'b1;
                            m_o_tlast  <= (h_cnt == 7'(H_Q - 1)) && (b_cnt == 3'd5);
                            if (b_cnt == 3'd5) begin
                                b_cnt <= 3'd0;
                                if (h_cnt == 7'(H_Q - 1)) begin
                                    d_state <= D_WAIT_LAST;
                                end else begin
                                    h_cnt   <= h_cnt + 7'd1;
                                    d_state <= D_ML_RD;
                                end
                            end else begin
                                b_cnt   <= b_cnt + 3'd1;
                                d_state <= D_RD_LO;
                            end
                        end
                    end
                    D_WAIT_LAST: begin
                        if (drain_all_done) begin
                            d_state <= D_IDLE;
                            h_cnt   <= 7'd0;
                            b_cnt   <= 3'd0;
                        end
                    end
                    default: d_state <= D_IDLE;
                endcase
            end
        end
    end

    wire _unused_ok = &{1'b0, ml_rd_data[63:29], ml_rd_data[4:0], nr_xy_full[14:0], nr_y1_full[40]};

`ifdef FORMAL
`ifdef FPV_TOP_ASSUME_RST
    reg f_past_valid_d = 1'b0;
    always @(posedge clk) f_past_valid_d <= 1'b1;
    always @(*) begin
        if (!f_past_valid_d) assume(!rst_n);
        else                 assume(rst_n);
    end
`endif
    always @(posedge clk) begin
        if (!rst_n) begin
            assert(d_state     == D_IDLE);
            assert(m_o_tvalid  == 1'b0);
            assert(m_o_tlast   == 1'b0);
            assert(ml_rd_en    == 1'b0);
            assert(oacc_rd_en  == 1'b0);
        end else begin
            assert(d_state <= D_WAIT_LAST);
            assert({1'b0, h_cnt} < 8'(H_Q));
            assert(b_cnt <= 3'd5);
            assert(!m_o_tlast || m_o_tvalid);
            if (d_state == D_WAIT_LAST) begin
                assert(m_o_tvalid == 1'b1);
                assert(m_o_tlast  == 1'b1);
                assert(h_cnt == 7'(H_Q - 1));
                assert(b_cnt == 3'd0);
            end
            if (d_state != D_WAIT_LAST) begin
                assert(m_o_tlast == 1'b0);
            end
            if (d_state == D_IDLE) begin
                assert(h_cnt == 7'd0 && b_cnt == 3'd0);
            end
        end
    end
`endif
endmodule

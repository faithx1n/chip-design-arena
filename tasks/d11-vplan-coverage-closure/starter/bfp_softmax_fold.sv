`timescale 1ns/1ps

// BFP32 Online-Softmax Exponent, Rescale Fold & FP8 Decoder (D11 Coverage Closure DUT)
// Legal operating contract:
//   - Any valid page has l_loc_q8 >= 12'd256 (l_loc >= 1.0 in Q4.8)
//   - Accumulated denominator l_new_q8 <= 20'd524288 (2048.0 in Q12.8, N_pages <= 128)
module bfp_softmax_fold (
    input  wire                clk,
    input  wire                rst_n,
    input  wire                valid_in,
    input  wire                first_page,
    input  wire signed [15:0]  m_page,
    input  wire signed [15:0]  m_old,
    input  wire        [19:0]  l_old_q8,
    input  wire        [11:0]  l_loc_q8,
    input  wire        [8:0]   gamma_q8,
    input  wire        [3:0]   s_old,
    input  wire signed [31:0]  o_old,
    input  wire signed [31:0]  v_new,
    input  wire        [7:0]   fp8_sample,

    output logic               valid_out,
    output logic signed [15:0] m_new,
    output logic        [3:0]  s_new,
    output logic signed [4:0]  ds,
    output logic signed [31:0] o_out,
    output logic        [18:0] fp8_mag,
    output logic               fp8_is_nan,
    output logic               denom_zero_flag
);
    // 1. Running max (explicit >, ==, < branches for coverage visibility)
    logic signed [15:0] m_new_c;
    always_comb begin
        if (first_page) begin
            m_new_c = m_page;
        end else if (m_page > m_old) begin
            m_new_c = m_page;
        end else if (m_page == m_old) begin
            m_new_c = m_old;
        end else begin
            m_new_c = m_old;
        end
    end

    // 2. Rescaled denominator l_new_q8 (Q12.8) and BFP32 exponent s_new (0..11)
    wire [28:0] l_old_mul   = l_old_q8 * gamma_q8;
    wire [20:0] l_old_sc    = first_page ? 21'd0 : l_old_mul[28:8];
    wire [20:0] l_new_q8_c  = l_old_sc + {9'd0, l_loc_q8};
    wire [20:0] l_ceil_sum  = l_new_q8_c + 21'd255;
    wire [12:0] l_int_ceil  = l_ceil_sum[20:8];
    wire [12:0] l_int_m1    = (l_int_ceil <= 13'd1) ? 13'd0 : (l_int_ceil - 13'd1);

    logic [3:0] s_new_c;
    always_comb begin
        if      (l_int_m1[11]) s_new_c = 4'd12; // UNREACHABLE_GUARD: l_new <= 2048 => l_int_m1 <= 2047
        else if (l_int_m1[10]) s_new_c = 4'd11;
        else if (l_int_m1[9])  s_new_c = 4'd10;
        else if (l_int_m1[8])  s_new_c = 4'd9;
        else if (l_int_m1[7])  s_new_c = 4'd8;
        else if (l_int_m1[6])  s_new_c = 4'd7;
        else if (l_int_m1[5])  s_new_c = 4'd6;
        else if (l_int_m1[4])  s_new_c = 4'd5;
        else if (l_int_m1[3])  s_new_c = 4'd4;
        else if (l_int_m1[2])  s_new_c = 4'd3;
        else if (l_int_m1[1])  s_new_c = 4'd2;
        else if (l_int_m1[0])  s_new_c = 4'd1;
        else                   s_new_c = 4'd0;
    end

    // 3. BFP32 signed exponent delta ds = s_new - s_old & O_ACC fold
    wire signed [4:0]  ds_c    = first_page ? 5'sd0 : ($signed({1'b0, s_new_c}) - $signed({1'b0, s_old}));
    wire signed [40:0] o_mul41 = o_old * $signed({1'b0, gamma_q8});
    wire signed [31:0] o_sc    = 32'(o_mul41 >>> 8);

    logic signed [31:0] o_out_c;
    always_comb begin
        if (first_page) begin
            o_out_c = v_new;
        end else if (ds_c > 5'sd0) begin
            o_out_c = (o_sc >>> ds_c) + v_new;
        end else if (ds_c < 5'sd0) begin
            o_out_c = (o_sc <<< (-ds_c)) + v_new;
        end else begin
            o_out_c = o_sc + v_new;
        end
    end

    // 4. FP8 E4M3 magnitude decode with NaN zeroing
    wire [3:0] f_exp  = fp8_sample[6:3];
    wire [2:0] f_mant = fp8_sample[2:0];
    wire       f_nan  = (f_exp == 4'd15) && (f_mant == 3'd7);

    logic [18:0] fp8_mag_c;
    always_comb begin
        if (f_nan) begin
            fp8_mag_c = 19'd0;
        end else if (f_exp == 4'd0) begin
            fp8_mag_c = {16'd0, f_mant};
        end else begin
            fp8_mag_c = {15'd0, 1'b1, f_mant} << (f_exp - 4'd1);
        end
    end

    // 5. Zero-denominator defensive guard
    logic denom_zero_c;
    always_comb begin
        if (l_new_q8_c == 21'd0) begin
            denom_zero_c = 1'b1; // UNREACHABLE_GUARD: legal page always has l_loc_q8 >= 256
        end else begin
            denom_zero_c = 1'b0;
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            valid_out       <= 1'b0;
            m_new           <= 16'sd0;
            s_new           <= 4'd0;
            ds              <= 5'sd0;
            o_out           <= 32'sd0;
            fp8_mag         <= 19'd0;
            fp8_is_nan      <= 1'b0;
            denom_zero_flag <= 1'b0;
        end else begin
            valid_out <= valid_in;
            if (valid_in) begin
                m_new           <= m_new_c;
                s_new           <= s_new_c;
                ds              <= ds_c;
                o_out           <= o_out_c;
                fp8_mag         <= fp8_mag_c;
                fp8_is_nan      <= f_nan;
                denom_zero_flag <= denom_zero_c;
            end
        end
    end
endmodule

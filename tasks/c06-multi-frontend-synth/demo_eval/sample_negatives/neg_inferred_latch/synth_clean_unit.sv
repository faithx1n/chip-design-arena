// 负例 2：修复了 return 与位宽，但仍残留 always_comb 推断 latch（Neon Bug #3）
module synth_clean_unit (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic [1:0]         mode,
    input  logic signed [15:0] a,
    input  logic signed [15:0] b,
    output logic               out_valid,
    output logic signed [15:0] y,
    output logic               sat_flag
);
    function automatic logic signed [15:0] sat_s16(input logic signed [16:0] val);
        if (val > 17'sd32767)
            sat_s16 = 16'sd32767;
        else if (val < -17'sd32768)
            sat_s16 = -16'sd32768;
        else
            sat_s16 = val[15:0];
    endfunction

    logic signed [16:0] sum_s17;
    logic signed [16:0] diff_s17;
    logic signed [15:0] y_comb;
    logic               sat_comb;

    assign sum_s17  = $signed({a[15], a}) + $signed({b[15], b});
    assign diff_s17 = $signed({a[15], a}) - $signed({b[15], b});

    always_comb begin
        // BUG: 缺少默认赋值，in_valid == 0 时保持 y_comb / sat_comb -> 推断 latch！
        if (in_valid) begin
            case (mode)
                2'd0: begin
                    y_comb   = sat_s16(sum_s17);
                    sat_comb = (sum_s17 > 17'sd32767) || (sum_s17 < -17'sd32768);
                end
                2'd1: begin
                    y_comb   = sat_s16(diff_s17);
                    sat_comb = (diff_s17 > 17'sd32767) || (diff_s17 < -17'sd32768);
                end
                2'd2: begin
                    y_comb   = sum_s17[16:1];
                    sat_comb = 1'b0;
                end
                default: begin
                    y_comb   = (a >= b) ? a : b;
                    sat_comb = 1'b0;
                end
            endcase
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            out_valid <= 1'b0;
            y         <= 16'sd0;
            sat_flag  <= 1'b0;
        end else begin
            out_valid <= in_valid;
            if (in_valid) begin
                y        <= y_comb;
                sat_flag <= sat_comb;
            end
        end
    end
endmodule

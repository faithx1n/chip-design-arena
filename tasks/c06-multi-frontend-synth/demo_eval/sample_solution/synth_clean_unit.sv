// 参考解：c06-multi-frontend-synth（单一共享 17-bit 加减法器 + 1-XOR 饱和判据，零 return、零 latch、-Wall 零警告、Yosys -defer -sv 洁净通过）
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
    // Unified 17-bit signed add/sub:
    //   mode[0]==0 (mode 0 sat_add, mode 2 avg): res17 = sext17(a) + sext17(b)
    //   mode[0]==1 (mode 1 sat_sub, mode 3 max): res17 = sext17(a) - sext17(b) (res17[16]==0 <=> a >= b)
    logic signed [16:0] b_eff;
    logic signed [16:0] res17;
    logic               ovf;
    logic signed [15:0] sat16;
    logic signed [15:0] y_comb;
    logic               sat_comb;

    assign b_eff = mode[0] ? ~$signed({b[15], b}) : $signed({b[15], b});
    assign res17 = $signed({a[15], a}) + b_eff + $signed({16'd0, mode[0]});
    assign ovf   = res17[16] ^ res17[15];
    assign sat16 = ovf ? (res17[16] ? -16'sd32768 : 16'sd32767) : res17[15:0];

    always_comb begin
        y_comb   = 16'sd0;
        sat_comb = 1'b0;
        case (mode)
            2'd0, 2'd1: begin
                y_comb   = sat16;
                sat_comb = ovf;
            end
            2'd2: begin
                y_comb   = res17[16:1];
                sat_comb = 1'b0;
            end
            default: begin
                y_comb   = res17[16] ? b : a;
                sat_comb = 1'b0;
            end
        endcase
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

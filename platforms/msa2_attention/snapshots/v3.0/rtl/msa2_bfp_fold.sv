`timescale 1ns/1ps

// Stage C: FlashAttention-2 块浮点（FA2_BFP32）无冲突折叠引擎（V3 P_H=4 Tile-Major 零比较器版）
//
// V3 核心优化：
//   - 采用 Tile-Major 扫描顺序：word_idx[5:4] = tile (0..2), word_idx[3:2] = h_sub (0..3), word_idx[1:0] = sub (0..3)
//   - beat_in_h = {tile, sub} (0..11) 纯位切片，零比较器/零减法器！
//   - v_buf_t0/t1/t2 在 fold_step 47/95/143 读完，远早于 Stage B 写回（comp_step 114/130/146），
//     以单缓冲实现零覆盖冒险（安全裕度 +67 / +35 / +3 拍）！
module msa2_bfp_fold #(
    parameter int P_H   = 4,
    parameter int GRP_W = 5
) (
    input  wire              clk,
    input  wire              rst_n,

    input  wire              fold_en,
    input  wire [GRP_W-1:0]  fold_grp,
    input  wire [7:0]        fold_step,
    input  wire              fold_first_page,

    input  wire [P_H*17-1:0] fold_gamma_flat,
    input  wire [P_H*5-1:0]  fold_ds_flat,

    output wire [1:0]        vbuf_rd_head,
    output wire [3:0]        vbuf_rd_beat,
    input  wire [511:0]      vbuf_rd_data,

    output logic             oacc_ce,
    output logic             oacc_we,
    output logic [10:0]      oacc_addr,
    output logic [511:0]     oacc_wd,
    input  wire  [511:0]     oacc_rd
);
    localparam [7:0] FOLD_LIMIT = 8'(P_H * 36); // 144 拍 = 48 字 × 3 拍/字
    wire active_fold = fold_en && (fold_step < FOLD_LIMIT);

    logic [5:0] word_idx_q;
    logic [1:0] sub_cyc_q;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            word_idx_q <= 6'd0;
            sub_cyc_q  <= 2'd0;
        end else if (!fold_en || (fold_step == 8'd0)) begin
            word_idx_q <= 6'd0;
            sub_cyc_q  <= fold_en ? 2'd1 : 2'd0;
        end else if (fold_step < FOLD_LIMIT) begin
            if (sub_cyc_q == 2'd2) begin
                sub_cyc_q  <= 2'd0;
                word_idx_q <= word_idx_q + 6'd1;
            end else begin
                sub_cyc_q <= sub_cyc_q + 2'd1;
            end
        end
    end

    wire [5:0] word_idx  = (fold_step == 8'd0) ? 6'd0 : word_idx_q;
    wire [1:0] sub_cyc   = (fold_step == 8'd0) ? 2'd0 : sub_cyc_q;

    // Tile-Major 纯位切片：word_idx = {tile[1:0], h_sub[1:0], sub[1:0]} (0..47)
    wire [1:0] tile_idx  = word_idx[5:4];
    wire [1:0] h_sub     = word_idx[3:2];
    wire [3:0] beat_in_h = {tile_idx, word_idx[1:0]};

    assign vbuf_rd_head = h_sub;
    assign vbuf_rd_beat = beat_in_h;

    // 绝对头号 head_id = fold_grp * 4 + h_sub (0..127)
    // O_ACC 地址 = head_id * 12 + beat_in_h = (head_id << 3) + (head_id << 2) + beat_in_h
    wire [6:0]  head_id  = {fold_grp, h_sub};
    wire [10:0] cur_addr = {1'b0, head_id, 3'd0} + {2'd0, head_id, 2'd0} + {7'd0, beat_in_h};

    wire [16:0]       cur_gamma = fold_gamma_flat[h_sub*17 +: 17];
    wire signed [4:0] cur_ds    = $signed(fold_ds_flat[h_sub*5 +: 5]);

    logic signed [31:0] o_mul_r [0:15];
    logic signed [31:0] v_new_r [0:15];
    logic signed [4:0]  ds_r;

    always_ff @(posedge clk) begin
        if (active_fold && (sub_cyc == 2'd1)) begin
            ds_r <= cur_ds;
            for (int i = 0; i < 16; i = i + 1) begin
                logic signed [31:0] o_old_w;
                logic signed [48:0] prod49;
                o_old_w = $signed(oacc_rd[i*32 +: 32]);
                v_new_r[i] <= $signed(vbuf_rd_data[i*32 +: 32]);
                if (!fold_first_page) begin
                    prod49     = o_old_w * $signed({1'b0, cur_gamma});
                    o_mul_r[i] <= 32'(prod49 >>> 16);
                end else begin
                    o_mul_r[i] <= 32'sd0;
                end
            end
        end
    end

    logic [511:0] folded_word;
    always_comb begin
        logic signed [31:0] o_aln_w, o_sum_w;
        logic [3:0]         sh_pos, sh_neg;
        folded_word = 512'd0;
        for (int i = 0; i < 16; i = i + 1) begin
            sh_pos  = 4'd0;
            sh_neg  = 4'd0;
            o_aln_w = 32'sd0;
            if (!fold_first_page) begin
                if (ds_r >= 5'sd0) begin
                    sh_pos  = ds_r[3:0];
                    o_aln_w = o_mul_r[i] >>> sh_pos;
                end else begin
                    sh_neg  = 4'(-ds_r);
                    o_aln_w = o_mul_r[i] <<< sh_neg;
                end
            end
            o_sum_w = o_aln_w + v_new_r[i];
            folded_word[i*32 +: 32] = o_sum_w;
        end
    end

    always_comb begin
        oacc_ce   = 1'b0;
        oacc_we   = 1'b0;
        oacc_addr = cur_addr;
        oacc_wd   = folded_word;
        if (active_fold) begin
            if (sub_cyc == 2'd0) begin
                oacc_ce = !fold_first_page;
                oacc_we = 1'b0;
            end else if (sub_cyc == 2'd2) begin
                oacc_ce = 1'b1;
                oacc_we = 1'b1;
            end
        end
    end
endmodule

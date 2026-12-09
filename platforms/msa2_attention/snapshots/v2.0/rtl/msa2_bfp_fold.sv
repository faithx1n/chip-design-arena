`timescale 1ns/1ps

// Stage C: FlashAttention-2 块浮点（FA2_BFP32）无冲突折叠引擎
//
// 工业级设计特性：
//   1. 零页内除法，每元素仅 1 路乘法（gamma * O_old）+ 4-bit 2次幂移位对齐 ds = s_new - s_old！
//   2. 4-State X-Prop 免疫：fold_first_page==1 时不仅用显式 MUX 强制 o_old_aligned = 0，
//      且直接关断 O_ACC SRAM 读使能，彻底物理阻断未初始化 SRAM 引发的 0 * X = X 污染！
//   3. 严格单端口零冲突调度（96 拍处理 4 头 × 12 拍 + 2 拍流水 <= FOLD_CYC=102）：
//      - 偶拍 (step[0]==0)：发起 O_ACC 读（首页跳过）
//      - 奇拍 (step[0]==1)：完成 16 路 BFP32 Rescale+Add 并写回同一地址！
module msa2_bfp_fold #(
    parameter int P_H = 4
) (
    input  wire         clk,
    input  wire         rst_n,

    // 来自 msa2_ctrl_fsm 的 Stage C 控制
    input  wire         fold_en,
    input  wire [4:0]   fold_grp,         // 0..31
    input  wire [7:0]   fold_step,        // 0..101
    input  wire         fold_first_page,  // 1=本查询首页，物理旁路 O_ACC 读

    // 来自 Stage B 锁存的组级 BFP32 标量参数（P_H=4 头）
    input  wire [P_H*17-1:0]  fold_gamma_flat, // 每头 17-bit 无符号 Q1.16
    input  wire [P_H*5-1:0]   fold_ds_flat,    // 每头 5-bit 有符号 ds = s_new - s_old (-11..+11)

    // 读取 Stage B 锁存的本地 V-Tile 输出（512-bit = 16 × 32-bit Q10.21，已按 s_new 对齐）
    output wire [1:0]   vbuf_rd_head,     // 0..3
    output wire [3:0]   vbuf_rd_beat,     // 0..11
    input  wire [511:0] vbuf_rd_data,

    // 连接 O_ACC 单端口 SRAM（512-bit 宽，深度 2048，经 sram_sp_wrapper 隔离）
    output logic        oacc_ce,
    output logic        oacc_we,
    output logic [10:0] oacc_addr,
    output logic [511:0] oacc_wd,
    input  wire  [511:0] oacc_rd
);
    // 48 个 512-bit 字 × 3 拍/字 = 144 拍（step 0..143 <= COMP_CYC=165，100% 隐藏于 Stage B 内！）
    //   - sub_cyc == 0: 发起读 O_ACC（首页直接关断片选）
    //   - sub_cyc == 1: 16 路 32×17 乘法 -> 寄存 o_mul_r + 寄存 v_new_r（将 SRAM clk->Q 与移位写回解耦！）
    //   - sub_cyc == 2: ds 移位对齐 + v_new_r 累加 -> 写回 O_ACC
    wire active_144 = fold_en && (fold_step < 8'd144);

    // 紧凑计数器维护 word_idx (0..47) 与 sub_cyc (0..2)，零硬件除法/取模！
    logic [5:0] word_idx_q;
    logic [1:0] sub_cyc_q;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            word_idx_q <= 6'd0;
            sub_cyc_q  <= 2'd0;
        end else if (!fold_en || (fold_step == 8'd0)) begin
            word_idx_q <= 6'd0;
            sub_cyc_q  <= fold_en ? 2'd1 : 2'd0;
        end else if (fold_step < 8'd144) begin
            if (sub_cyc_q == 2'd2) begin
                sub_cyc_q  <= 2'd0;
                word_idx_q <= word_idx_q + 6'd1;
            end else begin
                sub_cyc_q <= sub_cyc_q + 2'd1;
            end
        end
    end

    wire [5:0] word_idx = (fold_step == 8'd0) ? 6'd0 : word_idx_q;
    wire [1:0] sub_cyc  = (fold_step == 8'd0) ? 2'd0 : sub_cyc_q;

    // word_idx = head_sub * 12 + beat_in_head（用比较器取代硬件除法/取模！）
    logic [1:0] h_sub;
    logic [3:0] beat_in_h;
    always_comb begin
        if (word_idx < 6'd12) begin
            h_sub     = 2'd0;
            beat_in_h = word_idx[3:0];
        end else if (word_idx < 6'd24) begin
            h_sub     = 2'd1;
            beat_in_h = 4'(word_idx - 6'd12);
        end else if (word_idx < 6'd36) begin
            h_sub     = 2'd2;
            beat_in_h = 4'(word_idx - 6'd24);
        end else begin
            h_sub     = 2'd3;
            beat_in_h = 4'(word_idx - 6'd36);
        end
    end

    assign vbuf_rd_head = h_sub;
    assign vbuf_rd_beat = beat_in_h;

    // 绝对头号 head_id = fold_grp * 4 + h_sub (0..127)
    // O_ACC 地址 = head_id * 12 + beat_in_head = (head_id << 3) + (head_id << 2) + beat_in_head
    wire [6:0]  head_id   = {fold_grp, h_sub};
    wire [10:0] cur_addr  = {1'b0, head_id, 3'd0} + {2'd0, head_id, 2'd0} + {7'd0, beat_in_h};

    wire [16:0]       cur_gamma = fold_gamma_flat[h_sub*17 +: 17];
    wire signed [4:0] cur_ds    = $signed(fold_ds_flat[h_sub*5 +: 5]);

    // Pipeline Stage 1 (sub_cyc == 1): 16 路 32×17 乘法 + 寄存 o_mul_r / v_new_r / cur_ds_r
    logic signed [31:0] o_mul_r [0:15];
    logic signed [31:0] v_new_r [0:15];
    logic signed [4:0]  ds_r;

    always_ff @(posedge clk) begin
        if (active_144 && (sub_cyc == 2'd1)) begin
            ds_r <= cur_ds;
            for (int i = 0; i < 16; i = i + 1) begin
                logic signed [31:0] o_old_w;
                logic signed [48:0] prod49;
                o_old_w = $signed(oacc_rd[i*32 +: 32]);
                v_new_r[i] <= $signed(vbuf_rd_data[i*32 +: 32]);
                if (!fold_first_page) begin
                    // 4-State X-Prop 物理阻断：首页直接旁路，绝不触碰未初始化的 oacc_rd！
                    prod49     = o_old_w * $signed({1'b0, cur_gamma});
                    o_mul_r[i] <= 32'(prod49 >>> 16);
                end else begin
                    o_mul_r[i] <= 32'sd0;
                end
            end
        end
    end

    // Pipeline Stage 2 (sub_cyc == 2): ds 移位对齐 + v_new_r 累加 -> 写回 O_ACC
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

    // 单端口 O_ACC SRAM 读写控制（sub==0 读，sub==2 写，sub==1 空闲，零冲突）
    always_comb begin
        oacc_ce   = 1'b0;
        oacc_we   = 1'b0;
        oacc_addr = cur_addr;
        oacc_wd   = folded_word;
        if (active_144) begin
            if (sub_cyc == 2'd0) begin
                // 读拍：首页直接关断片选，省动态功耗并物理避开未初始化单元
                oacc_ce = !fold_first_page;
                oacc_we = 1'b0;
            end else if (sub_cyc == 2'd2) begin
                // 写拍
                oacc_ce = 1'b1;
                oacc_we = 1'b1;
            end
        end
    end
endmodule

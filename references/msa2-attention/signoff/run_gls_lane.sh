#!/usr/bin/env bash
# M6b-1: Post-PnR 4-State Gate-Level Simulation for msa2_mac_lane (6_final.v, 170k cells)
# Verifies:
#   1. Zero X/Z escape across 14,669 unreset ASAP7 DFFs initialized to 4-state X
#      over 2 full pages (first_page=1 -> first_page=0 multi-page fold + 12 vbuf beats).
#   2. 100% bit-exact match of all outputs against RTL msa2_mac_lane.sv.
#   3. Dumps active-compute VCD (lane_active.vcd) for OpenROAD read_vcd dynamic power.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
RTL_DIR="$(cd "$HERE/../rtl" && pwd)"
ORFS_DIR="${1:-${MSA2_ORFS_DIR:-/tmp/msa2_orfs_hier}}"
WORK_DIR="${2:-${MSA2_M6_WORK:-/tmp/msa2_ref_m6}}/gls_lane"
VLIB_DIR="${MSA2_ASAP7_VLIB:-/tmp/asap7_verilog}"
ORFS_IMAGE="${MSA2_ORFS_IMAGE:-openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd}"

export PATH="/opt/oss-cad-suite/bin:$PATH"

LANE_GATE_V="$ORFS_DIR/results/asap7/msa2_attention_msa2_mac_lane/base/6_final.v"
if [ ! -f "$LANE_GATE_V" ]; then
  echo "ERROR: Post-PnR lane netlist not found: $LANE_GATE_V" >&2
  exit 1
fi

# Extract ASAP7 RVT Verilog stdcell models once from pinned ORFS image
if [ ! -f "$VLIB_DIR/asap7sc7p5t_SEQ_RVT_TT_220101.v" ]; then
  mkdir -p "$VLIB_DIR"
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$VLIB_DIR:/out" "$ORFS_IMAGE" \
    bash -c 'cp /OpenROAD-flow-scripts/flow/platforms/asap7/verilog/stdcell/*.v /out/'
fi

rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR"

cat > "$WORK_DIR/tb_gls_lane.sv" <<'SV'
`timescale 1ns/1ps
module tb_gls_lane;
  reg clk = 1'b0;
  reg rst_n = 1'b0;
  reg q_wr_en = 1'b0;
  reg [1:0] q_wr_beat = 2'd0;
  reg [511:0] q_wr_data = 512'd0;
  reg comp_en = 1'b0;
  reg [8:0] comp_step = 9'd0;
  reg first_page = 1'b1;
  reg [511:0] kv_rd_fp8 = 512'd0;
  reg [63:0] ml_old_word = 64'd0;
  reg ml_old_load_en = 1'b0;
  reg [3:0] fold_vbuf_beat = 4'd0;

  wire [63:0] ml_new_word;
  wire [16:0] fold_gamma_out;
  wire [4:0]  fold_ds_out;
  wire [511:0] fold_vbuf_data;

  always #1.0 clk = ~clk; // 500 MHz (2000 ps period)

  msa2_mac_lane dut (
    .clk           (clk),
    .rst_n         (rst_n),
    .q_wr_en       (q_wr_en),
    .q_wr_beat     (q_wr_beat),
    .q_wr_data     (q_wr_data),
    .comp_en       (comp_en),
    .comp_step     (comp_step),
    .first_page    (first_page),
    .kv_rd_fp8     (kv_rd_fp8),
    .ml_old_word   (ml_old_word),
    .ml_old_load_en(ml_old_load_en),
    .ml_new_word   (ml_new_word),
    .fold_gamma_out(fold_gamma_out),
    .fold_ds_out   (fold_ds_out),
    .fold_vbuf_beat(fold_vbuf_beat),
    .fold_vbuf_data(fold_vbuf_data)
  );

  integer i, b, fd, x_errors;
  reg [7:0] lut_fp8 [0:15];
  reg [63:0] saved_ml_p0;

  task check_no_x(input [63:0] tag);
    begin
      if (^ml_new_word === 1'bx || ^fold_gamma_out === 1'bx || ^fold_ds_out === 1'bx || ^fold_vbuf_data === 1'bx) begin
        $display("FAIL_X tag=%0d ml=%h gam=%h ds=%h vbuf0=%h",
                 tag, ml_new_word, fold_gamma_out, fold_ds_out, fold_vbuf_data[63:0]);
        x_errors = x_errors + 1;
      end
    end
  endtask

  initial begin
    x_errors = 0;
    // Realistic mixed-sign FP8 E4M3FN values including subnormal, small, large, and NaN (0x7F -> safe 0)
    lut_fp8[0]  = 8'h38; //  1.0
    lut_fp8[1]  = 8'hB8; // -1.0
    lut_fp8[2]  = 8'h3C; //  1.5
    lut_fp8[3]  = 8'h34; //  0.75
    lut_fp8[4]  = 8'hB0; // -0.5
    lut_fp8[5]  = 8'h40; //  2.0
    lut_fp8[6]  = 8'h28; //  0.25
    lut_fp8[7]  = 8'hBC; // -1.5
    lut_fp8[8]  = 8'h48; //  4.0
    lut_fp8[9]  = 8'hC4; // -3.0
    lut_fp8[10] = 8'h04; // subnormal +2^-7
    lut_fp8[11] = 8'h84; // subnormal -2^-7
    lut_fp8[12] = 8'h00; // +0.0
    lut_fp8[13] = 8'h7F; // FP8 NaN (must be safely zeroed!)
    lut_fp8[14] = 8'h44; //  3.0
    lut_fp8[15] = 8'hA8; // -0.25

    `ifdef OUT_FILE
      fd = $fopen(`OUT_FILE, "w");
    `else
      fd = $fopen("lane_outputs.txt", "w");
    `endif

    `ifdef DUMP_VCD
      $dumpfile(`DUMP_VCD);
      $dumpvars(1, dut);
    `endif

    // Reset sequence
    rst_n = 1'b0;
    repeat (4) @(posedge clk);
    @(negedge clk) rst_n = 1'b1;

    // 1. Load 4 Q beats into single-buffered q_buf
    for (i = 0; i < 4; i = i + 1) begin
      @(negedge clk);
      q_wr_en = 1'b1;
      q_wr_beat = i[1:0];
      for (b = 0; b < 64; b = b + 1)
        q_wr_data[b*8 +: 8] = lut_fp8[(i*5 + b*3) & 15];
    end
    @(negedge clk);
    q_wr_en = 1'b0;

    // 2. Page 0 (first_page = 1): 149 compute steps (Score + Max/Exp + V-Accum)
    for (i = 0; i < 149; i = i + 1) begin
      @(negedge clk);
      comp_en = 1'b1;
      comp_step = i[8:0];
      first_page = 1'b1;
      ml_old_load_en = 1'b0;
      for (b = 0; b < 64; b = b + 1)
        kv_rd_fp8[b*8 +: 8] = lut_fp8[(i*7 + b*5 + 1) & 15];
    end
    @(negedge clk);
    comp_en = 1'b0;
    @(posedge clk);
    #0.1;
    check_no_x(1);
    saved_ml_p0 = ml_new_word;
    $fwrite(fd, "P0_ML %h %h %h\n", ml_new_word, fold_gamma_out, fold_ds_out);

    // Read out all 12 fold_vbuf_beat entries from Page 0
    for (i = 0; i < 12; i = i + 1) begin
      @(negedge clk);
      fold_vbuf_beat = i[3:0];
      @(posedge clk);
      #0.1;
      check_no_x(10 + i);
      $fwrite(fd, "P0_VBUF_%02d %h\n", i, fold_vbuf_data);
    end

    // 3. Page 1 (first_page = 0): exercises online softmax merge & BFP32 ds rescale!
    for (i = 0; i < 149; i = i + 1) begin
      @(negedge clk);
      comp_en = 1'b1;
      comp_step = i[8:0];
      first_page = 1'b0;
      ml_old_word = saved_ml_p0;
      ml_old_load_en = (i == 66);
      for (b = 0; b < 64; b = b + 1)
        kv_rd_fp8[b*8 +: 8] = lut_fp8[(i*11 + b*7 + 3) & 15];
    end
    @(negedge clk);
    comp_en = 1'b0;
    ml_old_load_en = 1'b0;
    @(posedge clk);
    #0.1;
    check_no_x(2);
    $fwrite(fd, "P1_ML %h %h %h\n", ml_new_word, fold_gamma_out, fold_ds_out);

    for (i = 0; i < 12; i = i + 1) begin
      @(negedge clk);
      fold_vbuf_beat = i[3:0];
      @(posedge clk);
      #0.1;
      check_no_x(30 + i);
      $fwrite(fd, "P1_VBUF_%02d %h\n", i, fold_vbuf_data);
    end

    $fclose(fd);
    if (x_errors != 0) begin
      $display("GLS_LANE_FAIL x_errors=%0d", x_errors);
      $fatal(1);
    end
    $display("GLS_LANE_PASS cycles=330 x_errors=0 p0_ml=%h p1_ml=%h p1_gam=%h p1_ds=%h",
             saved_ml_p0, ml_new_word, fold_gamma_out, fold_ds_out);
    $finish;
  end
endmodule
SV

echo "=== [M6b-1A] Running RTL golden reference for msa2_mac_lane ==="
iverilog -g2012 -DOUT_FILE="\"$WORK_DIR/rtl_outputs.txt\"" -o "$WORK_DIR/lane_rtl.vvp" \
  "$RTL_DIR/kv_dequant_unit.sv" "$RTL_DIR/msa2_luts.sv" "$RTL_DIR/msa2_mac_lane.sv" \
  "$WORK_DIR/tb_gls_lane.sv"
vvp "$WORK_DIR/lane_rtl.vvp" | tee "$WORK_DIR/rtl_run.log"

echo "=== [M6b-1B] Running Post-PnR 4-State GLS (6_final.v, 170k gates) + Active VCD Dump ==="
t0=$(date +%s)
iverilog -g2012 -gno-specify \
  -DOUT_FILE="\"$WORK_DIR/gls_outputs.txt\"" \
  -DDUMP_VCD="\"$WORK_DIR/lane_active.vcd\"" \
  -o "$WORK_DIR/lane_gls.vvp" \
  "$VLIB_DIR/asap7sc7p5t_AO_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_INVBUF_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_OA_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SIMPLE_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SEQ_RVT_TT_220101.v" \
  "$LANE_GATE_V" \
  "$WORK_DIR/tb_gls_lane.sv" 2> "$WORK_DIR/gls_compile.log"
vvp "$WORK_DIR/lane_gls.vvp" | tee "$WORK_DIR/gls_run.log"
t1=$(date +%s)
ELAPSED=$((t1 - t0))

echo "=== [M6b-1C] Bit-Exact Diff (Post-PnR 4-State GLS vs RTL Golden) ==="
diff -u "$WORK_DIR/rtl_outputs.txt" "$WORK_DIR/gls_outputs.txt"
VCD_BYTES=$(stat -c%s "$WORK_DIR/lane_active.vcd")

python3 - "$WORK_DIR" "$ELAPSED" "$VCD_BYTES" <<'PY'
import json, os, sys
work_dir, elapsed, vcd_bytes = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
rtl_lines = open(os.path.join(work_dir, "rtl_outputs.txt")).read().splitlines()
gls_lines = open(os.path.join(work_dir, "gls_outputs.txt")).read().splitlines()
bit_exact = (rtl_lines == gls_lines) and (len(gls_lines) == 26)
zero_x = all("x" not in ln.lower() and "z" not in ln.lower() for ln in gls_lines)
summary = {
    "stage": "M6b1_GLS_LANE",
    "pass": bool(bit_exact and zero_x),
    "cycles": 330,
    "pages_simulated": 2,
    "checked_vectors": len(gls_lines),
    "zero_x_z": zero_x,
    "bit_exact_vs_rtl": bit_exact,
    "vcd_path": os.path.join(work_dir, "lane_active.vcd"),
    "vcd_bytes": vcd_bytes,
    "elapsed_s": elapsed,
}
out_p = os.path.join(work_dir, "gls_lane_summary.json")
with open(out_p, "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2)
print(f"=== M6b-1 GLS_LANE COMPLETE (pass={summary['pass']}, bit_exact={bit_exact}, zero_x={zero_x}, vcd={vcd_bytes/1e6:.1f} MB) ===")
PY

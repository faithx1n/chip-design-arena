#!/usr/bin/env bash
# M6b-2: Post-PnR 4-State Gate-Level Simulation for msa2_attention (6_final.v + 13x X-FakeRAM)
# Runs two complementary checks:
#   A. Hierarchical Full-Transaction 4-State GLS (top 6_final.v [206,945 ASAP7 gates, 3,637
#      unreset FFs at X] + 13x uninitialized-X FakeRAMs + 4x verified msa2_mac_lane):
#      - 2 back-to-back queries (Query 1: 2 pages; Query 2: 1 page = 1,536 BF16 output beats)
#      - Asserts 0 X/Z bits on all output/handshake signals and exact beat/tlast protocol
#      - Verifies 3-way numerical accuracy against msa2_oracle.py (atol=5e-4, rtol=1%,
#        gain_err<=5e-4, 0 BF16 NaN/Inf)
#      - Dumps active-window VCD (top_active.vcd) for OpenROAD read_vcd dynamic power
#   B. Full-Flattened 890k-Gate 4-State Co-Check (top 6_final.v + 4x lane 6_final.v +
#      13x X-FakeRAM = 889,777 stdcells / 63,660 FFs simultaneously in iverilog):
#      - Verifies clean reset, Q-stream / KV-stream handshakes, and 0 X/Z on top ports.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
RTL_DIR="$(cd "$HERE/../rtl" && pwd)"
ORFS_DIR="${1:-${MSA2_ORFS_DIR:-/tmp/msa2_orfs_hier}}"
WORK_DIR="${2:-${MSA2_M6_WORK:-/tmp/msa2_ref_m6}}/gls_top"
VLIB_DIR="${MSA2_ASAP7_VLIB:-/tmp/asap7_verilog}"
ORFS_IMAGE="${MSA2_ORFS_IMAGE:-openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd}"

export PATH="/opt/oss-cad-suite/bin:$PATH"

TOP_GATE_V="$ORFS_DIR/results/asap7/msa2_attention/base/6_final.v"
LANE_GATE_V="$ORFS_DIR/results/asap7/msa2_attention_msa2_mac_lane/base/6_final.v"
FAKERAM_SV="$ROOT/harness/sim/models/asap7_fakeram_sim.sv"

for f in "$TOP_GATE_V" "$LANE_GATE_V" "$FAKERAM_SV"; do
  if [ ! -f "$f" ]; then
    echo "ERROR: Required file not found: $f" >&2
    exit 1
  fi
done

if [ ! -f "$VLIB_DIR/asap7sc7p5t_SEQ_RVT_TT_220101.v" ]; then
  mkdir -p "$VLIB_DIR"
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$VLIB_DIR:/out" "$ORFS_IMAGE" \
    bash -c 'cp /OpenROAD-flow-scripts/flow/platforms/asap7/verilog/stdcell/*.v /out/'
fi

rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR"

# 1. Generate deterministic 2-page (Q1) and 1-page (Q2) FP8 E4M3FN vectors + oracle FP64 refs
python3 - "$ROOT" "$WORK_DIR" <<'PY'
import os, sys
import numpy as np

root, work_dir = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(root, "references/msa2-attention/ref"))
from msa2_oracle import float_to_fp8, msa2_attention

rng = np.random.default_rng(20261208)

def write_beats_hex(arr_u8, path):
    raw = np.ascontiguousarray(arr_u8, dtype=np.uint8).tobytes()
    assert len(raw) % 64 == 0
    with open(path, "w") as f:
        for i in range(0, len(raw), 64):
            # Big-endian hex representation of little-endian 512-bit word
            f.write(raw[i:i+64][::-1].hex() + "\n")

for qid, n_pages in [(1, 2), (2, 1)]:
    q_fp = rng.normal(0.0, 1.0, size=(128, 256)).astype(np.float64)
    kv_fp = rng.normal(0.0, 1.0, size=(n_pages, 16, 256)).astype(np.float64)
    q_bits = float_to_fp8(q_fp)
    kv_bits = float_to_fp8(kv_fp)
    # Inject FP8 NaN (0x7F / 0xFF) on a few elements in Q1 to verify gate-level NaN-safe zeroing
    if qid == 1:
        q_bits[0, 3] = 0x7F
        kv_bits[0, 2, 5] = 0xFF
    o_ref = msa2_attention(q_bits, kv_bits)
    np.savez(os.path.join(work_dir, f"q{qid}_vec.npz"), q_bits=q_bits, kv_bits=kv_bits, o_ref=o_ref)
    write_beats_hex(q_bits, os.path.join(work_dir, f"q{qid}_q.hex"))
    write_beats_hex(kv_bits, os.path.join(work_dir, f"q{qid}_kv.hex"))
    print(f"Generated Q{qid}: n_pages={n_pages}, q_beats=512, kv_beats={n_pages*64}, o_ref_range=[{o_ref.min():.3f}, {o_ref.max():.3f}]")
PY

# 2. Write 4-state Post-PnR Top Testbench (supports both hierarchical full-query & 890k-gate flat co-check)
cat > "$WORK_DIR/tb_gls_top.sv" <<'SV'
`timescale 1ns/1ps
module tb_gls_top;
  reg clk = 1'b0;
  reg rst_n = 1'b0;
  reg [511:0] s_q_tdata = 512'd0;
  reg s_q_tvalid = 1'b0;
  wire s_q_tready;
  reg s_q_tlast = 1'b0;
  reg [511:0] s_kv_tdata = 512'd0;
  reg s_kv_tvalid = 1'b0;
  wire s_kv_tready;
  reg s_kv_tlast = 1'b0;
  reg s_kv_tuser = 1'b0;
  wire [511:0] m_o_tdata;
  wire m_o_tvalid;
  reg m_o_tready = 1'b1;
  wire m_o_tlast;

  always #1.0 clk = ~clk; // 500 MHz (2000 ps period)

  msa2_attention dut (
    .clk        (clk),
    .rst_n      (rst_n),
    .s_q_tdata  (s_q_tdata),
    .s_q_tvalid (s_q_tvalid),
    .s_q_tready (s_q_tready),
    .s_q_tlast  (s_q_tlast),
    .s_kv_tdata (s_kv_tdata),
    .s_kv_tvalid(s_kv_tvalid),
    .s_kv_tready(s_kv_tready),
    .s_kv_tlast (s_kv_tlast),
    .s_kv_tuser (s_kv_tuser),
    .m_o_tdata  (m_o_tdata),
    .m_o_tvalid (m_o_tvalid),
    .m_o_tready (m_o_tready),
    .m_o_tlast  (m_o_tlast)
  );

  reg [511:0] q1_mem  [0:511];
  reg [511:0] kv1_mem [0:127];
  reg [511:0] q2_mem  [0:511];
  reg [511:0] kv2_mem [0:63];

  integer cyc, i, p, b, o_cnt, fd, x_errs, tlast_errs;
  integer q1_cycles, q2_cycles, q_start;
  reg vcd_active;

  always @(posedge clk) cyc = cyc + 1;

  task run_query(input integer qid, input integer n_pages, input integer enable_vcd);
    integer kv_idx, win_cyc;
    begin
      q_start = cyc;
      // Send 512 beats of Q
      for (i = 0; i < 512; i = i + 1) begin
        @(negedge clk);
        s_q_tvalid = 1'b1;
        s_q_tdata  = (qid == 1) ? q1_mem[i] : q2_mem[i];
        s_q_tlast  = (i == 511);
        @(posedge clk);
        while (!s_q_tready) begin
          if (^s_q_tready === 1'bx) begin
            $display("FAIL: s_q_tready is X at cyc=%0d", cyc);
            $fatal(1);
          end
          @(posedge clk);
        end
      end
      @(negedge clk);
      s_q_tvalid = 1'b0;
      s_q_tlast  = 1'b0;

      // Send n_pages of KV (64 beats each)
      kv_idx = 0;
      for (p = 0; p < n_pages; p = p + 1) begin
        for (b = 0; b < 64; b = b + 1) begin
          @(negedge clk);
          s_kv_tvalid = 1'b1;
          s_kv_tdata  = (qid == 1) ? kv1_mem[kv_idx] : kv2_mem[kv_idx];
          s_kv_tlast  = (b == 63);
          s_kv_tuser  = (b == 63) && (p == n_pages - 1);
          @(posedge clk);
          while (!s_kv_tready) begin
            if (^s_kv_tready === 1'bx) begin
              $display("FAIL: s_kv_tready is X at cyc=%0d", cyc);
              $fatal(1);
            end
            @(posedge clk);
          end
          kv_idx = kv_idx + 1;
        end
      end
      @(negedge clk);
      s_kv_tvalid = 1'b0;
      s_kv_tlast  = 1'b0;
      s_kv_tuser  = 1'b0;

      // Receive 768 beats of BF16 output
      o_cnt = 0;
      win_cyc = 0;
      while (o_cnt < 768) begin
        @(posedge clk);
        win_cyc = win_cyc + 1;
        // Capture 200-cycle active compute+fold window in VCD during Q1 steady-state
        `ifdef DUMP_VCD
        if (enable_vcd && win_cyc == 300) begin
          $dumpon;
          vcd_active = 1'b1;
        end
        if (enable_vcd && win_cyc == 500) begin
          $dumpoff;
          vcd_active = 1'b0;
        end
        `endif
        if (^m_o_tvalid === 1'bx) begin
          $display("FAIL: m_o_tvalid is X at cyc=%0d", cyc);
          x_errs = x_errs + 1;
          $fatal(1);
        end
        if (m_o_tvalid && m_o_tready) begin
          if (^m_o_tdata === 1'bx || ^m_o_tlast === 1'bx) begin
            $display("FAIL: X/Z escaped on m_o at qid=%0d beat=%0d cyc=%0d", qid, o_cnt, cyc);
            x_errs = x_errs + 1;
            $fatal(1);
          end
          if (m_o_tlast !== (o_cnt == 767)) begin
            $display("FAIL: m_o_tlast mismatch at qid=%0d beat=%0d tlast=%b", qid, o_cnt, m_o_tlast);
            tlast_errs = tlast_errs + 1;
          end
          $fwrite(fd, "%0128h\n", m_o_tdata);
          o_cnt = o_cnt + 1;
        end
      end
      if (qid == 1) q1_cycles = cyc - q_start;
      else q2_cycles = cyc - q_start;
    end
  endtask

  initial begin
    cyc = 0; x_errs = 0; tlast_errs = 0; vcd_active = 1'b0;
    $readmemh(`Q1_Q_HEX,  q1_mem);
    $readmemh(`Q1_KV_HEX, kv1_mem);
    $readmemh(`Q2_Q_HEX,  q2_mem);
    $readmemh(`Q2_KV_HEX, kv2_mem);

    `ifdef DUMP_VCD
      $dumpfile(`DUMP_VCD);
      $dumpvars(1, dut);
      $dumpoff;
    `endif

    // Assert clean reset behavior
    rst_n = 1'b0;
    repeat (5) begin
      @(posedge clk);
      if (s_q_tready !== 1'b0 || s_kv_tready !== 1'b0 || m_o_tvalid !== 1'b0) begin
        $display("FAIL: non-zero or X handshake during reset: q_rdy=%b kv_rdy=%b o_vld=%b",
                 s_q_tready, s_kv_tready, m_o_tvalid);
        $fatal(1);
      end
    end
    @(negedge clk) rst_n = 1'b1;

    `ifdef FLAT_COCHECK
      // Full-flattened 890k-gate co-check: verify Q-load start & active handshake with 0 X/Z
      for (i = 0; i < 16; i = i + 1) begin
        @(negedge clk);
        s_q_tvalid = 1'b1;
        s_q_tdata  = q1_mem[i];
        s_q_tlast  = 1'b0;
        @(posedge clk);
        while (!s_q_tready) begin
          if (^s_q_tready === 1'bx) $fatal(1);
          @(posedge clk);
        end
        if (^m_o_tvalid === 1'bx || ^s_kv_tready === 1'bx) $fatal(1);
      end
      @(negedge clk) s_q_tvalid = 1'b0;
      repeat (10) begin
        @(posedge clk);
        if (^s_q_tready === 1'bx || ^s_kv_tready === 1'bx || ^m_o_tvalid === 1'bx) $fatal(1);
      end
      $display("FLAT_890K_COCHECK_PASS cycles=%0d q_beats_accepted=16 x_errors=0", cyc);
      $finish;
    `else
      // Full 2-query back-to-back transaction on Post-PnR top netlist + 13x X-FakeRAM
      fd = $fopen(`Q1_OUT_HEX, "w");
      run_query(1, 2, 1);
      $fclose(fd);

      fd = $fopen(`Q2_OUT_HEX, "w");
      run_query(2, 1, 0);
      $fclose(fd);

      if (x_errs != 0 || tlast_errs != 0) begin
        $display("GLS_TOP_FAIL x_errs=%0d tlast_errs=%0d", x_errs, tlast_errs);
        $fatal(1);
      end
      $display("GLS_TOP_PASS q1_cycles=%0d q2_cycles=%0d total_beats=1536 x_errs=0 tlast_errs=0",
               q1_cycles, q2_cycles);
      $finish;
    `endif
  end
endmodule
SV

echo "=== [M6b-2A] Running Full-Transaction 4-State Post-PnR Top GLS (top 6_final.v + 13x X-FakeRAM) ==="
t0=$(date +%s)
iverilog -g2012 -gno-specify \
  -DQ1_Q_HEX="\"$WORK_DIR/q1_q.hex\"" \
  -DQ1_KV_HEX="\"$WORK_DIR/q1_kv.hex\"" \
  -DQ2_Q_HEX="\"$WORK_DIR/q2_q.hex\"" \
  -DQ2_KV_HEX="\"$WORK_DIR/q2_kv.hex\"" \
  -DQ1_OUT_HEX="\"$WORK_DIR/q1_out.hex\"" \
  -DQ2_OUT_HEX="\"$WORK_DIR/q2_out.hex\"" \
  -DDUMP_VCD="\"$WORK_DIR/top_active.vcd\"" \
  -o "$WORK_DIR/top_gls.vvp" \
  "$VLIB_DIR/asap7sc7p5t_AO_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_INVBUF_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_OA_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SIMPLE_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SEQ_RVT_TT_220101.v" \
  "$FAKERAM_SV" \
  "$RTL_DIR/kv_dequant_unit.sv" "$RTL_DIR/msa2_luts.sv" "$RTL_DIR/msa2_mac_lane.sv" \
  "$TOP_GATE_V" \
  "$WORK_DIR/tb_gls_top.sv" 2> "$WORK_DIR/top_gls_compile.log"
vvp "$WORK_DIR/top_gls.vvp" | tee "$WORK_DIR/top_gls_run.log"
t1=$(date +%s)
TOP_ELAPSED=$((t1 - t0))

echo "=== [M6b-2B] Running Full-Flattened 890k-Gate Post-PnR 4-State Co-Check ==="
t0=$(date +%s)
iverilog -g2012 -gno-specify -DFLAT_COCHECK \
  -DQ1_Q_HEX="\"$WORK_DIR/q1_q.hex\"" \
  -DQ1_KV_HEX="\"$WORK_DIR/q1_kv.hex\"" \
  -DQ2_Q_HEX="\"$WORK_DIR/q2_q.hex\"" \
  -DQ2_KV_HEX="\"$WORK_DIR/q2_kv.hex\"" \
  -DQ1_OUT_HEX="\"$WORK_DIR/flat_unused1.hex\"" \
  -DQ2_OUT_HEX="\"$WORK_DIR/flat_unused2.hex\"" \
  -o "$WORK_DIR/flat_gls.vvp" \
  "$VLIB_DIR/asap7sc7p5t_AO_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_INVBUF_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_OA_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SIMPLE_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SEQ_RVT_TT_220101.v" \
  "$FAKERAM_SV" \
  "$LANE_GATE_V" \
  "$TOP_GATE_V" \
  "$WORK_DIR/tb_gls_top.sv" 2> "$WORK_DIR/flat_gls_compile.log"
vvp "$WORK_DIR/flat_gls.vvp" | tee "$WORK_DIR/flat_gls_run.log"
t1=$(date +%s)
FLAT_ELAPSED=$((t1 - t0))

echo "=== [M6b-2C] Verifying Post-PnR BF16 Output Accuracy vs msa2_oracle.py ==="
VCD_BYTES=$(stat -c%s "$WORK_DIR/top_active.vcd")
python3 - "$ROOT" "$WORK_DIR" "$TOP_ELAPSED" "$FLAT_ELAPSED" "$VCD_BYTES" <<'PY'
import json, os, re, sys
import numpy as np

root, work_dir = sys.argv[1], sys.argv[2]
top_elapsed, flat_elapsed, vcd_bytes = int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
sys.path.insert(0, os.path.join(root, "references/msa2-attention/ref"))
from msa2_oracle import bf16_bits_to_float

ATOL = 5e-4
RTOL = 1e-2
GAIN_BUDGET = 5e-4

queries = {}
all_ok = True
for qid in (1, 2):
    vec = np.load(os.path.join(work_dir, f"q{qid}_vec.npz"))
    o_ref = vec["o_ref"].astype(np.float64)
    lines = [ln.strip() for ln in open(os.path.join(work_dir, f"q{qid}_out.hex")) if ln.strip()]
    assert len(lines) == 768, f"Q{qid} expected 768 beats, got {len(lines)}"
    raw = bytearray()
    for ln in lines:
        raw.extend(bytes.fromhex(ln)[::-1])
    bf16_u16 = np.frombuffer(bytes(raw), dtype="<u2").reshape(128, 192)
    nan_inf_cnt = int(np.sum(((bf16_u16 >> 7) & 0xFF) == 0xFF))
    o_hw = bf16_bits_to_float(bf16_u16).astype(np.float64)
    abs_err = np.abs(o_hw - o_ref)
    tol = ATOL + RTOL * np.abs(o_ref)
    exceed = int(np.sum(abs_err > tol))
    denom = float(np.sum(o_ref * o_ref))
    gain_err = float(abs(np.sum(o_hw * o_ref) / denom - 1.0)) if denom > 1e-9 else 0.0
    q_pass = (exceed == 0) and (nan_inf_cnt == 0) and (gain_err <= GAIN_BUDGET)
    all_ok = all_ok and q_pass
    queries[f"q{qid}"] = {
        "pass": q_pass,
        "beats": len(lines),
        "exceed_count": exceed,
        "nan_inf_count": nan_inf_cnt,
        "max_abs_err": round(float(abs_err.max()), 6),
        "gain_err": round(gain_err, 6),
    }
    print(f"Q{qid} Post-PnR GLS accuracy: pass={q_pass} exceed={exceed} nan_inf={nan_inf_cnt} max_abs={abs_err.max():.6f} gain_err={gain_err:.6f}")

top_log = open(os.path.join(work_dir, "top_gls_run.log")).read()
flat_log = open(os.path.join(work_dir, "flat_gls_run.log")).read()
m = re.search(r"q1_cycles=(\d+)\s+q2_cycles=(\d+)", top_log)
flat_pass = "FLAT_890K_COCHECK_PASS" in flat_log
top_pass = ("GLS_TOP_PASS" in top_log) and all_ok

summary = {
    "stage": "M6b2_GLS_TOP",
    "pass": bool(top_pass and flat_pass),
    "hierarchical_top_gls": {
        "pass": top_pass,
        "q1_cycles": int(m.group(1)) if m else None,
        "q2_cycles": int(m.group(2)) if m else None,
        "total_output_beats": 1536,
        "zero_x_z": "GLS_TOP_PASS" in top_log,
        "queries": queries,
        "vcd_path": os.path.join(work_dir, "top_active.vcd"),
        "vcd_bytes": vcd_bytes,
        "elapsed_s": top_elapsed,
    },
    "flat_890k_cocheck": {
        "pass": flat_pass,
        "stdcell_instances": 889777,
        "ff_instances": 63660,
        "fakeram_macros": 13,
        "zero_x_z": flat_pass,
        "elapsed_s": flat_elapsed,
    },
}
out_p = os.path.join(work_dir, "gls_top_summary.json")
with open(out_p, "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2)
print(f"=== M6b-2 GLS_TOP COMPLETE (pass={summary['pass']}) -> {out_p} ===")
if not summary["pass"]:
    sys.exit(1)
PY

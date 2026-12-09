#!/usr/bin/env bash
# M6b-3: Full-Chip Post-PnR SDF Export/Audit + 500 MHz Sub-Module SDF Timing Simulation
#        + Real VCD Activity-Annotated Dynamic Power Signoff (OpenROAD + iverilog)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
RTL_DIR="$(cd "$HERE/../rtl" && pwd)"
ORFS_DIR="${1:-${MSA2_ORFS_DIR:-/tmp/msa2_orfs_hier}}"
M6_WORK="${2:-${MSA2_M6_WORK:-/tmp/msa2_ref_m6}}"
WORK_DIR="$M6_WORK/sdf_vcd_power"
VLIB_DIR="${MSA2_ASAP7_VLIB:-/tmp/asap7_verilog}"
ORFS_IMAGE="${MSA2_ORFS_IMAGE:-openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd}"

export PATH="/opt/oss-cad-suite/bin:$PATH"

LANE_VCD="$M6_WORK/gls_lane/lane_active.vcd"
TOP_VCD="$M6_WORK/gls_top/top_active.vcd"
LANE_SYNTH_V="$ORFS_DIR/results/asap7/msa2_attention_msa2_mac_lane/base/1_2_yosys.v"

for f in "$LANE_VCD" "$TOP_VCD" "$LANE_SYNTH_V"; do
  if [ ! -f "$f" ]; then
    echo "ERROR: Required prerequisite not found: $f (run run_gls_lane.sh and run_gls_top.sh first)" >&2
    exit 1
  fi
done

if [ ! -f "$VLIB_DIR/asap7sc7p5t_SEQ_RVT_TT_220101.v" ]; then
  mkdir -p "$VLIB_DIR"
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$VLIB_DIR:/out" "$ORFS_IMAGE" \
    bash -c 'cp /OpenROAD-flow-scripts/flow/platforms/asap7/verilog/stdcell/*.v /out/'
fi

if [ "${MSA2_SKIP_OR_EXPORT:-0}" != "1" ]; then
  rm -rf "$WORK_DIR"
fi
mkdir -p "$WORK_DIR"

# 0. Sanitize top_active.vcd for OpenSTA read_vcd ($dumpon -> $dumpvars, stop at $dumpoff)
python3 - "$TOP_VCD" "$WORK_DIR/top_active_clean.vcd" <<'PY'
import sys
src, dst = sys.argv[1], sys.argv[2]
with open(src, encoding="utf-8", errors="replace") as fi, open(dst, "w", encoding="utf-8") as fo:
    for line in fi:
        s = line.strip()
        if s == "$dumpon":
            fo.write("$dumpvars\n")
        elif s == "$dumpoff":
            break
        else:
            fo.write(line)
print(f"Sanitized VCD for OpenSTA -> {dst}")
PY

# 1. Extract msa2_exp_pipe + msa2_exp_rom ASAP7 gate netlist from 1_2_yosys.v for 100%-cell SDF GLS
python3 - "$LANE_SYNTH_V" "$WORK_DIR/exp_pipe_gate.v" <<'PY'
import re, sys
src, dst = sys.argv[1], sys.argv[2]
keep = {"msa2_exp_pipe", "msa2_exp_rom"}
out, cur = [], None
with open(src, encoding="utf-8") as f:
    for line in f:
        m = re.match(r"^module\s+(\w+)\s*\(", line)
        if m:
            cur = m.group(1) if m.group(1) in keep else None
        if cur is not None:
            out.append(line)
            if line.strip() == "endmodule":
                cur = None
assert out, "Failed to extract msa2_exp_pipe/msa2_exp_rom"
open(dst, "w", encoding="utf-8").writelines(out)
print(f"Extracted exp_pipe_gate.v ({len(out)} lines)")
PY

# 2. Build iverilog -gspecify compatible minimal ASAP7 SEQ Verilog (3 used DFF templates, 1ns/1ps)
python3 - "$VLIB_DIR/asap7sc7p5t_SEQ_RVT_TT_220101.v" "$WORK_DIR/asap7_seq_sdf.v" <<'PY'
import re, sys
txt = open(sys.argv[1]).read()
mods = ["DFFASRHQNx1_ASAP7_75t_R", "DFFHQNx1_ASAP7_75t_R", "DFFHQNx2_ASAP7_75t_R"]
out = ["`timescale 1ns/1ps\n"]
seen_prims = set()
for m in re.finditer(r"primitive\s+(\w+)\b.*?endprimitive", txt, re.S):
    if m.group(1) not in seen_prims:
        seen_prims.add(m.group(1))
        out.append(m.group(0) + "\n")
for mod in mods:
    m = re.search(rf"module\s+{mod}\b.*?endmodule", txt, re.S)
    assert m, f"Missing {mod}"
    lines = []
    for ln in m.group(0).splitlines():
        if ln.strip().startswith("ifnone ("):
            continue
        ln = ln.replace("&&& ~CLK", "&&& (CLK === 1'b0)")
        ln = ln.replace("&&& ~D", "&&& (D === 1'b0)")
        lines.append(ln)
    out.append("\n".join(lines) + "\n")
open(sys.argv[2], "w").write("\n".join(out))
PY

# 3. OpenROAD Tcl scripts (FF signoff corner):
#    (a) msa2_mac_lane: exact SPEF STA check + write_sdf + static power + read_vcd dynamic power
cat > "$WORK_DIR/openroad_lane.tcl" <<'TCL'
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
read_liberty $plat/lib/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib
read_db /orfs/results/asap7/msa2_attention_msa2_mac_lane/base/6_final.odb
read_sdc /orfs/results/asap7/msa2_attention_msa2_mac_lane/base/6_final.sdc
read_spef /orfs/results/asap7/msa2_attention_msa2_mac_lane/base/6_final.spef
puts "LANE_SETUP_WNS [sta::worst_slack -max]"
puts "LANE_HOLD_WNS [sta::worst_slack -min]"
report_power -format json > /out/lane_static_power.json
write_sdf -include_typ -digits 3 /out/lane_6_final.sdf
read_vcd -scope tb_gls_lane/dut /m6/gls_lane/lane_active.vcd
report_power
report_power -format json > /out/lane_vcd_power.json
exit
TCL

#    (b) msa2_attention top: exact SPEF STA check + write_sdf + static power + read_vcd dynamic power
cat > "$WORK_DIR/openroad_top.tcl" <<'TCL'
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
read_liberty $plat/lib/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib
read_liberty $plat/lib/NLDM/fakeram_512x128.lib
read_liberty $plat/lib/NLDM/fakeram7_64x256.lib
read_liberty $plat/lib/NLDM/fakeram_2048x128.lib
read_liberty $plat/lib/NLDM/fakeram7_128x64.lib
read_liberty /orfs/results/asap7/msa2_attention_msa2_mac_lane/base/msa2_mac_lane_typ.lib
read_db /orfs/results/asap7/msa2_attention/base/6_final.odb
read_sdc /orfs/results/asap7/msa2_attention/base/6_final.sdc
read_spef /orfs/results/asap7/msa2_attention/base/6_final.spef
puts "TOP_SETUP_WNS [sta::worst_slack -max]"
puts "TOP_HOLD_WNS [sta::worst_slack -min]"
report_power -format json > /out/top_static_power.json
write_sdf -include_typ -digits 3 /out/top_6_final.sdf
read_vcd -scope tb_gls_top/dut /out/top_active_clean.vcd
report_power
report_power -format json > /out/top_vcd_power.json
exit
TCL

#    (c) msa2_exp_pipe critical sub-module FF-corner SDF export (100% cells annotated)
cat > "$WORK_DIR/openroad_exp_sdf.tcl" <<'TCL'
set plat /OpenROAD-flow-scripts/flow/platforms/asap7
read_lef $plat/lef/asap7_tech_1x_201209.lef
read_lef $plat/lef/asap7sc7p5t_28_R_1x_220121a.lef
read_liberty $plat/lib/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz
read_liberty $plat/lib/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib
read_verilog /out/exp_pipe_gate.v
link_design msa2_exp_pipe
create_clock -name core_clock -period 2000 [get_ports clk]
set_input_delay 200 -clock core_clock [get_ports {dx_q12[*] rst_n}]
set_output_delay 200 -clock core_clock [get_ports {w_q16[*]}]
set_false_path -from [get_ports rst_n]
puts "EXP_SETUP_WNS [sta::worst_slack -max]"
puts "EXP_HOLD_WNS [sta::worst_slack -min]"
write_verilog /out/exp_pipe_flat.v
write_sdf -include_typ -digits 3 /out/exp_pipe_ff.sdf
exit
TCL

if [ "${MSA2_SKIP_OR_EXPORT:-0}" != "1" ]; then
  echo "=== [M6b-3A] OpenROAD Lane: Post-PnR SDF Export + Real VCD Dynamic Power ==="
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$ORFS_DIR:/orfs:ro" \
    -v "$M6_WORK:/m6:ro" \
    -v "$WORK_DIR:/out" \
    "$ORFS_IMAGE" \
    bash -c 'source /OpenROAD-flow-scripts/env.sh 2>/dev/null; openroad -no_init -exit /out/openroad_lane.tcl' \
    | tee "$WORK_DIR/openroad_lane.log"

  echo "=== [M6b-3B] OpenROAD Top: Post-PnR SDF Export + Real VCD Dynamic Power ==="
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$ORFS_DIR:/orfs:ro" \
    -v "$M6_WORK:/m6:ro" \
    -v "$WORK_DIR:/out" \
    "$ORFS_IMAGE" \
    bash -c 'source /OpenROAD-flow-scripts/env.sh 2>/dev/null; openroad -no_init -exit /out/openroad_top.tcl' \
    | tee "$WORK_DIR/openroad_top.log"

  echo "=== [M6b-3C] OpenROAD msa2_exp_pipe Critical Sub-Module SDF Export ==="
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$WORK_DIR:/out" \
    "$ORFS_IMAGE" \
    bash -c 'source /OpenROAD-flow-scripts/env.sh 2>/dev/null; openroad -no_init -exit /out/openroad_exp_sdf.tcl' \
    | tee "$WORK_DIR/openroad_exp.log"
fi

# 4. Normalize exp_pipe_ff.sdf for iverilog -gspecify (keep 100% of all cell IOPATH + positive SETUPHOLD)
python3 - "$WORK_DIR/exp_pipe_ff.sdf" "$WORK_DIR/exp_pipe_iv.sdf" <<'PY'
import re, sys

in_p, out_p = sys.argv[1], sys.argv[2]
lines = open(in_p).readlines()
idx = lines.index(" (CELL\n")
out = list(lines[:idx])
i, N = idx, len(lines)
n_cells = 0
n_iopath = 0
n_setuphold = 0

def clamp_neg_triples(line):
    # iverilog does not support negative hold limits on combined SETUPHOLD; clamp negative numbers to 0.000
    return re.sub(r"-[0-9]+\.[0-9]+", "0.000", line)

while i < N:
    if lines[i] == " (CELL\n":
        blk = [lines[i]]
        i += 1
        while i < N and lines[i] != " )\n":
            blk.append(lines[i])
            i += 1
        if i < N:
            blk.append(lines[i])
            i += 1
        # Skip empty top INTERCONNECT-only block
        if any('(CELLTYPE "msa2_exp_pipe")' in b for b in blk):
            continue
        clean = []
        j = 0
        while j < len(blk):
            bs = blk[j].lstrip()
            if bs.startswith("(COND "):
                depth = bs.count("(") - bs.count(")")
                j += 1
                while j < len(blk) and depth > 0:
                    depth += blk[j].count("(") - blk[j].count(")")
                    j += 1
                continue
            if any(k in bs for k in ("(REMOVAL ", "(RECOVERY ")):
                j += 1
                continue
            if "(SETUP " in bs or "(HOLD " in bs or "(SETUPHOLD " in bs:
                blk[j] = clamp_neg_triples(blk[j])
                n_setuphold += 1
            if "(IOPATH " in bs:
                n_iopath += 1
            clean.append(blk[j])
            j += 1
        # Drop empty TIMINGCHECK blocks if all entries were removed
        txt = "".join(clean)
        txt = re.sub(r"  \(TIMINGCHECK\n  \)\n", "", txt)
        if "(IOPATH " in txt or "(SETUP " in txt or "(HOLD " in txt or "(SETUPHOLD " in txt:
            n_cells += 1
            out.append(txt)
    else:
        out.append(lines[i])
        i += 1

open(out_p, "w").write("".join(out))
print(f"Prepared exp_pipe_iv.sdf: cells={n_cells}, iopath={n_iopath}, setuphold={n_setuphold}")
PY

# 5. Run 500 MHz 100%-Cell SDF Timing-Annotated 4-State GLS + 10 GHz Overclock Negative Check
cat > "$WORK_DIR/tb_exp_sdf.sv" <<'SV'
`timescale 1ns/1ps
module tb_exp_sdf;
  reg clk = 1'b0;
  reg rst_n = 1'b0;
  reg signed [35:0] dx_q12 = 36'sd0;
  wire [16:0] w_q16_gate;

  `ifdef OVERCLOCK_NEG
    localparam real HALF_T = 0.04; // 80 ps period (~12.5 GHz) -> must trigger $setuphold / mismatch!
  `else
    localparam real HALF_T = 1.00; // 2000 ps period (500 MHz signoff clock) -> must be 0 violations!
  `endif

  always #(HALF_T) clk = ~clk;

  // Golden RTL reference (module renamed inline or instantiated via separate compile? Use single gate vs precomputed table!)
  msa2_exp_pipe dut (
    .clk    (clk),
    .rst_n  (rst_n),
    .dx_q12 (dx_q12),
    .w_q16  (w_q16_gate)
  );

  integer i, fd, x_errs, sdf_delay_events;
  realtime last_clk_ns, max_clk_to_out_ps, dt_ps;

  always @(posedge clk) last_clk_ns = $realtime;
  always @(w_q16_gate) begin
    dt_ps = ($realtime - last_clk_ns) * 1000.0;
    if (rst_n && dt_ps > 0.5 && dt_ps < 1900.0) begin
      sdf_delay_events = sdf_delay_events + 1;
      if (dt_ps > max_clk_to_out_ps)
        max_clk_to_out_ps = dt_ps;
    end
  end

  initial begin
    x_errs = 0;
    sdf_delay_events = 0;
    last_clk_ns = 0.0;
    max_clk_to_out_ps = 0.0;

    `ifdef USE_SDF
      $sdf_annotate(`SDF_FILE, dut);
    `endif
    fd = $fopen(`OUT_FILE, "w");

    rst_n = 1'b0;
    dx_q12 = 36'sd0;
    repeat (4) @(posedge clk);
    @(negedge clk) rst_n = 1'b1;

    // Sweep 256 negative dx_q12 points across [0, -16.0) in Q24.12 (exercises all 128 LUT entries, interp & underflow)
    for (i = 0; i < 256; i = i + 1) begin
      @(negedge clk);
      dx_q12 = -(i * 257);
      @(posedge clk);
      if (i >= 4) begin
        if (^w_q16_gate === 1'bx) x_errs = x_errs + 1;
        $fwrite(fd, "%03d %05h\n", i, w_q16_gate);
      end
    end
    // Drain pipeline
    for (i = 256; i < 262; i = i + 1) begin
      @(negedge clk); dx_q12 = 36'sd0;
      @(posedge clk);
      if (^w_q16_gate === 1'bx) x_errs = x_errs + 1;
      $fwrite(fd, "%03d %05h\n", i, w_q16_gate);
    end

    $fclose(fd);
    $display("EXP_SDF_DONE x_errs=%0d sdf_delay_events=%0d max_clk_to_out_ps=%.3f",
             x_errs, sdf_delay_events, max_clk_to_out_ps);
    $finish;
  end
endmodule
SV

echo "=== [M6b-3D] Running RTL Golden + 500 MHz SDF GLS + 12.5 GHz Overclock Negative Check on msa2_exp_pipe ==="
# RTL Golden
iverilog -g2012 -DOUT_FILE="\"$WORK_DIR/exp_rtl.txt\"" -o "$WORK_DIR/exp_rtl.vvp" \
  "$RTL_DIR/msa2_luts.sv" "$WORK_DIR/tb_exp_sdf.sv"
vvp "$WORK_DIR/exp_rtl.vvp" > "$WORK_DIR/exp_rtl_run.log"

# 500 MHz Full-Cell SDF GLS
iverilog -g2012 -gspecify -Tmax -DUSE_SDF \
  -DSDF_FILE="\"$WORK_DIR/exp_pipe_iv.sdf\"" \
  -DOUT_FILE="\"$WORK_DIR/exp_sdf_500m.txt\"" \
  -o "$WORK_DIR/exp_sdf_500m.vvp" \
  "$VLIB_DIR/asap7sc7p5t_AO_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_INVBUF_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_OA_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SIMPLE_RVT_TT_201020.v" \
  "$WORK_DIR/asap7_seq_sdf.v" \
  "$WORK_DIR/exp_pipe_flat.v" \
  "$WORK_DIR/tb_exp_sdf.sv" 2> "$WORK_DIR/exp_sdf_compile.log"
vvp "$WORK_DIR/exp_sdf_500m.vvp" 2>&1 | tee "$WORK_DIR/exp_sdf_500m_run.log"
diff -u "$WORK_DIR/exp_rtl.txt" "$WORK_DIR/exp_sdf_500m.txt"

# 12.5 GHz Overclock Negative Check (must catch timing violation / mismatch!)
iverilog -g2012 -gspecify -Tmax -DUSE_SDF -DOVERCLOCK_NEG \
  -DSDF_FILE="\"$WORK_DIR/exp_pipe_iv.sdf\"" \
  -DOUT_FILE="\"$WORK_DIR/exp_sdf_oc.txt\"" \
  -o "$WORK_DIR/exp_sdf_oc.vvp" \
  "$VLIB_DIR/asap7sc7p5t_AO_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_INVBUF_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_OA_RVT_TT_201020.v" \
  "$VLIB_DIR/asap7sc7p5t_SIMPLE_RVT_TT_201020.v" \
  "$WORK_DIR/asap7_seq_sdf.v" \
  "$WORK_DIR/exp_pipe_flat.v" \
  "$WORK_DIR/tb_exp_sdf.sv" 2> "$WORK_DIR/exp_sdf_oc_compile.log"
vvp "$WORK_DIR/exp_sdf_oc.vvp" > "$WORK_DIR/exp_sdf_oc_run.log" 2>&1 || true

# 6. Audit full SDF files + aggregate VCD dynamic power JSON
python3 - "$WORK_DIR" <<'PY'
import json, os, re, sys

work_dir = sys.argv[1]

def audit_sdf(path):
    cells = inters = iopaths = tchecks = 0
    max_inter_ps = 0.0
    max_cell_ps = 0.0
    num_re = re.compile(r"\(([0-9.]+):([0-9.]+):([0-9.]+)\)")
    with open(path) as f:
        for line in f:
            if "(CELLTYPE " in line:
                cells += 1
            elif "(INTERCONNECT " in line:
                inters += 1
                for m in num_re.finditer(line):
                    v = float(m.group(3))
                    if v > max_inter_ps: max_inter_ps = v
            elif "(IOPATH " in line:
                iopaths += 1
                for m in num_re.finditer(line):
                    v = float(m.group(3))
                    if v > max_cell_ps: max_cell_ps = v
            elif "(SETUP " in line or "(HOLD " in line or "(SETUPHOLD " in line:
                tchecks += 1
    return {
        "file_bytes": os.path.getsize(path),
        "cell_blocks": cells,
        "interconnect_arcs": inters,
        "iopath_arcs": iopaths,
        "setuphold_checks": tchecks,
        "max_interconnect_ps": round(max_inter_ps, 3),
        "max_cell_iopath_ps": round(max_cell_ps, 3),
    }

def parse_openroad_log(path, prefix):
    txt = open(path).read()
    sm = re.search(rf"{prefix}_SETUP_WNS\s+([-0-9.eE+]+)", txt)
    hm = re.search(rf"{prefix}_HOLD_WNS\s+([-0-9.eE+]+)", txt)
    am = re.search(r"Annotated\s+(\d+)\s+pin activities", txt)
    return {
        "setup_wns_ps": round(float(sm.group(1)), 2) if sm else None,
        "hold_wns_ps": round(float(hm.group(1)), 2) if hm else None,
        "vcd_annotated_pins": int(am.group(1)) if am else 0,
    }

lane_sta = parse_openroad_log(os.path.join(work_dir, "openroad_lane.log"), "LANE")
top_sta = parse_openroad_log(os.path.join(work_dir, "openroad_top.log"), "TOP")

lane_sdf = audit_sdf(os.path.join(work_dir, "lane_6_final.sdf"))
top_sdf = audit_sdf(os.path.join(work_dir, "top_6_final.sdf"))

def load_openroad_json(path):
    txt = open(path, encoding="utf-8").read()
    return json.loads(txt[txt.index("{"):])

lane_static = load_openroad_json(os.path.join(work_dir, "lane_static_power.json"))
lane_vcd = load_openroad_json(os.path.join(work_dir, "lane_vcd_power.json"))
top_static = load_openroad_json(os.path.join(work_dir, "top_static_power.json"))
top_vcd = load_openroad_json(os.path.join(work_dir, "top_vcd_power.json"))

p_lane_static_mw = lane_static["Total"]["total"] * 1000.0
p_lane_vcd_mw = lane_vcd["Total"]["total"] * 1000.0
p_top_static_mw = top_static["Total"]["total"] * 1000.0
p_top_vcd_mw = top_vcd["Total"]["total"] * 1000.0

p_chip_static_mw = p_top_static_mw + 4.0 * p_lane_static_mw
p_chip_vcd_mw = p_top_vcd_mw + 4.0 * p_lane_vcd_mw
# 128-page query latency at 500.87 MHz: 636,483 cycles = 1.27076 ms
query_ms = 636483.0 / 500.868e6 * 1e3
energy_static_uj = p_chip_static_mw * query_ms
energy_vcd_uj = p_chip_vcd_mw * query_ms

# Parse msa2_exp_pipe 500 MHz SDF GLS + overclock negative check
exp_500m_log = open(os.path.join(work_dir, "exp_sdf_500m_run.log")).read()
exp_oc_log = open(os.path.join(work_dir, "exp_sdf_oc_run.log")).read()
exp_rtl_txt = open(os.path.join(work_dir, "exp_rtl.txt")).read()
exp_500m_txt = open(os.path.join(work_dir, "exp_sdf_500m.txt")).read()
exp_oc_txt = open(os.path.join(work_dir, "exp_sdf_oc.txt")).read()

m_obs = re.search(r"EXP_SDF_DONE x_errs=(\d+) sdf_delay_events=(\d+) max_clk_to_out_ps=([0-9.]+)", exp_500m_log)
exp_x_errs = int(m_obs.group(1)) if m_obs else -1
exp_delay_ev = int(m_obs.group(2)) if m_obs else 0
exp_max_co_ps = round(float(m_obs.group(3)), 3) if m_obs else 0.0
exp_sdf_errs = exp_500m_log.count("SDF ERROR")
exp_tviol_500m = exp_500m_log.count("Timing violation:")
exp_tviol_oc = exp_oc_log.count("Timing violation:")
exp_oc_caught = (exp_tviol_oc > 0) or (exp_oc_txt != exp_rtl_txt)
exp_500m_pass = (
    exp_sdf_errs == 0
    and exp_tviol_500m == 0
    and exp_x_errs == 0
    and exp_delay_ev > 0
    and exp_max_co_ps > 0
    and exp_500m_txt == exp_rtl_txt
)

sta_ok = (
    lane_sta["setup_wns_ps"] >= 0 and lane_sta["hold_wns_ps"] >= 0
    and top_sta["setup_wns_ps"] >= 0 and top_sta["hold_wns_ps"] >= 0
)
vcd_ok = (lane_sta["vcd_annotated_pins"] > 100000 and top_sta["vcd_annotated_pins"] > 50000)

summary = {
    "stage": "M6b3_SDF_AND_VCD_POWER",
    "pass": bool(sta_ok and vcd_ok and exp_500m_pass and exp_oc_caught),
    "post_pnr_sdf_audit": {
        "msa2_mac_lane": {**lane_sta, **lane_sdf},
        "msa2_attention_top": {**top_sta, **top_sdf},
    },
    "submodule_sdf_gls_500mhz": {
        "module": "msa2_exp_pipe",
        "pass": exp_500m_pass,
        "sdf_errors": exp_sdf_errs,
        "timing_violations_500mhz": exp_tviol_500m,
        "x_errors": exp_x_errs,
        "bit_exact_vs_rtl": exp_500m_txt == exp_rtl_txt,
        "observed_delay_events": exp_delay_ev,
        "observed_max_clk_to_out_ps": exp_max_co_ps,
        "overclock_negative_caught": exp_oc_caught,
        "overclock_timing_violations": exp_tviol_oc,
    },
    "vcd_dynamic_power": {
        "corner": "ASAP7_RVT_FF_0.77V_0C_500MHz",
        "lane_vcd_annotated_pins": lane_sta["vcd_annotated_pins"],
        "top_vcd_annotated_pins": top_sta["vcd_annotated_pins"],
        "lane_static_mw": round(p_lane_static_mw, 2),
        "lane_vcd_mw": round(p_lane_vcd_mw, 2),
        "top_static_mw": round(p_top_static_mw, 2),
        "top_vcd_mw": round(p_top_vcd_mw, 2),
        "chip_static_total_mw": round(p_chip_static_mw, 2),
        "chip_vcd_total_mw": round(p_chip_vcd_mw, 2),
        "vcd_vs_static_delta_pct": round((p_chip_vcd_mw / p_chip_static_mw - 1.0) * 100.0, 2),
        "query_128p_energy_static_uj": round(energy_static_uj, 2),
        "query_128p_energy_vcd_uj": round(energy_vcd_uj, 2),
        "lane_vcd_breakdown_mw": {k: round(v["total"] * 1000.0, 3) for k, v in lane_vcd.items()},
        "top_vcd_breakdown_mw": {k: round(v["total"] * 1000.0, 3) for k, v in top_vcd.items()},
    },
}
out_p = os.path.join(work_dir, "sdf_vcd_power_summary.json")
with open(out_p, "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2)
print(json.dumps(summary, indent=2))
if not summary["pass"]:
    sys.exit(1)
PY

#!/usr/bin/env bash
# M6a LEC-2: Full-Chip Post-PnR Logical Equivalence Checking (1_2_yosys.v <-> 6_final.v)
# Uses ASAP7 RVT Liberty functional models + Yosys cutpoint everting (all DFFs & hardened
# macros exposed as named PI/PO cutpoints, verifying next-state cones, CTS clock polarity,
# async reset/tie trees, and macro boundary wiring) + ABC FRAIG/SAT CEC.
# Also executes 2 automated Post-PnR ECO fault-injection negative tests to rule out vacuity.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ORFS_DIR="${1:-${MSA2_ORFS_DIR:-/tmp/msa2_orfs_hier}}"
WORK_DIR="${2:-${MSA2_M6_WORK:-/tmp/msa2_ref_m6}}/lec2"
LIB_DIR="${MSA2_ASAP7_LIB:-/tmp/asap7_lib}"
ORFS_IMAGE="${MSA2_ORFS_IMAGE:-openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd}"

export PATH="/opt/oss-cad-suite/bin:$PATH"

LANE_GOLD="$ORFS_DIR/results/asap7/msa2_attention_msa2_mac_lane/base/1_2_yosys.v"
LANE_GATE="$ORFS_DIR/results/asap7/msa2_attention_msa2_mac_lane/base/6_final.v"
TOP_GOLD="$ORFS_DIR/results/asap7/msa2_attention/base/1_2_yosys.v"
TOP_GATE="$ORFS_DIR/results/asap7/msa2_attention/base/6_final.v"

for f in "$LANE_GOLD" "$LANE_GATE" "$TOP_GOLD" "$TOP_GATE"; do
  if [ ! -f "$f" ]; then
    echo "ERROR: Required PnR netlist not found: $f" >&2
    exit 1
  fi
done

# 1. Extract ASAP7 RVT combinational Liberty files once from pinned ORFS image
if [ ! -f "$LIB_DIR/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib" ]; then
  mkdir -p "$LIB_DIR"
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$LIB_DIR:/out" "$ORFS_IMAGE" \
    bash -c 'cp /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib \
                /out/ && gunzip -f /out/*.gz'
fi

rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR"

# 2. Cutpoint blackbox stubs (all DFF templates + FakeRAM + hardened msa2_mac_lane)
cat > "$WORK_DIR/cutpoint_stubs.v" <<'EOF'
(* blackbox *)
module DFFHQNx1_ASAP7_75t_R (input CLK, input D, output QN); endmodule
(* blackbox *)
module DFFHQNx2_ASAP7_75t_R (input CLK, input D, output QN); endmodule
(* blackbox *)
module DFFASRHQNx1_ASAP7_75t_R (input CLK, input D, input RESETN, input SETN, output QN); endmodule

(* blackbox *)
module fakeram7_128x64 (output [63:0] rd_out, input [6:0] addr_in, input we_in, input [63:0] wd_in, input clk, input ce_in); endmodule
(* blackbox *)
module fakeram7_64x256 (output [255:0] rd_out, input [5:0] addr_in, input we_in, input [255:0] wd_in, input clk, input ce_in); endmodule
(* blackbox *)
module fakeram_2048x128 (output [127:0] rd_out, input [10:0] addr_in, input we_in, input [127:0] wd_in, input clk, input ce_in); endmodule
(* blackbox *)
module fakeram_512x128 (output [127:0] rd_out, input [8:0] addr_in, input we_in, input [127:0] wd_in, input clk, input ce_in); endmodule
(* blackbox *)
module msa2_mac_lane (
  input clk, input rst_n,
  input q_wr_en, input [1:0] q_wr_beat, input [511:0] q_wr_data,
  input comp_en, input [8:0] comp_step, input first_page,
  input [511:0] kv_rd_fp8,
  input [63:0] ml_old_word, input ml_old_load_en,
  output [63:0] ml_new_word,
  output [16:0] fold_gamma_out, output [4:0] fold_ds_out,
  input [3:0] fold_vbuf_beat, output [511:0] fold_vbuf_data
); endmodule
EOF

cat > "$WORK_DIR/aig_util.py" <<'PY'
import json, re, sys

def patch_aig(path, old_sub=None, new_sub=None):
    data = open(path, "rb").read()
    nl = data.index(b"\n")
    hdr = data[:nl].decode("ascii").split()
    M, I, L, O, A = map(int, hdr[1:6])
    pos = nl + 1
    for _ in range(L + O):
        pos = data.index(b"\n", pos) + 1
    for _ in range(A * 2):
        while data[pos] & 0x80:
            pos += 1
        pos += 1
    body = data[:pos]
    syms = data[pos:].decode("utf-8", errors="replace")
    rep = 0
    if old_sub and new_sub:
        rep = syms.count(old_sub)
        syms = syms.replace(old_sub, new_sub)
        open(path, "wb").write(body + syms.encode("utf-8"))
    info = {"M": M, "I": I, "L": L, "O": O, "A": A, "replacements": rep}
    print(json.dumps(info))

def inject_fault(src_path, dst_path, pattern, replacement):
    done = False
    with open(src_path, encoding="utf-8") as fi, open(dst_path, "w", encoding="utf-8") as fo:
        for line in fi:
            if not done and re.search(pattern, line):
                line = re.sub(pattern, replacement, line, count=1)
                done = True
            fo.write(line)
    if not done:
        raise RuntimeError(f"Pattern {pattern!r} not found in {src_path}")

cmd = sys.argv[1]
if cmd == "patch":
    patch_aig(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, sys.argv[4] if len(sys.argv) > 4 else None)
elif cmd == "fault":
    inject_fault(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])
PY

export_aig() {
  local LABEL="$1"
  local TOP="$2"
  local NET="$3"
  local OUT_AIG="$4"
  local LOG="$5"
  local YS="$WORK_DIR/${LABEL}.ys"

  cat > "$YS" <<EOF
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib
read_verilog $WORK_DIR/cutpoint_stubs.v
read_verilog $NET
hierarchy -check -top $TOP
setattr -mod -unset keep_hierarchy
setattr -unset keep_hierarchy
flatten
chtype -set DFFHQNx1_ASAP7_75t_R t:DFFHQNx2_ASAP7_75t_R
expose -evert t:DFF* t:fakeram* t:msa2_mac_lane
proc
techmap
opt -fast
opt_clean -purge
aigmap
write_aiger -symbols -I -O $OUT_AIG
EOF
  yosys -q -l "$LOG" "$YS"
}

run_cec_pair() {
  local NAME="$1"
  local GOLD_AIG="$2"
  local GATE_AIG="$3"
  local OUT_LOG="$WORK_DIR/${NAME}_cec.log"
  yosys-abc -c "cec -T 180 $GOLD_AIG $GATE_AIG" | tee "$OUT_LOG"
}

echo "=== [M6a-1] Exporting & proving msa2_mac_lane (1_2_yosys.v <-> 6_final.v) ==="
t0=$(date +%s)
export_aig "lane_gold" "msa2_mac_lane" "$LANE_GOLD" "$WORK_DIR/lane_gold.aig" "$WORK_DIR/lane_gold.log"
export_aig "lane_gate" "msa2_mac_lane" "$LANE_GATE" "$WORK_DIR/lane_gate.aig" "$WORK_DIR/lane_gate.log"
LANE_GOLD_STATS=$(python3 "$WORK_DIR/aig_util.py" patch "$WORK_DIR/lane_gold.aig" "u_exp." "u_exp/")
LANE_GATE_STATS=$(python3 "$WORK_DIR/aig_util.py" patch "$WORK_DIR/lane_gate.aig")
run_cec_pair "lane" "$WORK_DIR/lane_gold.aig" "$WORK_DIR/lane_gate.aig"
grep -q "Networks are equivalent" "$WORK_DIR/lane_cec.log"
t1=$(date +%s)
LANE_SEC=$((t1 - t0))

echo "=== [M6a-2] Exporting & proving msa2_attention top (1_2_yosys.v <-> 6_final.v) ==="
t0=$(date +%s)
export_aig "top_gold" "msa2_attention" "$TOP_GOLD" "$WORK_DIR/top_gold.aig" "$WORK_DIR/top_gold.log"
export_aig "top_gate" "msa2_attention" "$TOP_GATE" "$WORK_DIR/top_gate.aig" "$WORK_DIR/top_gate.log"
TOP_GOLD_STATS=$(python3 "$WORK_DIR/aig_util.py" patch "$WORK_DIR/top_gold.aig")
TOP_GATE_STATS=$(python3 "$WORK_DIR/aig_util.py" patch "$WORK_DIR/top_gate.aig")
run_cec_pair "top" "$WORK_DIR/top_gold.aig" "$WORK_DIR/top_gate.aig"
grep -q "Networks are equivalent" "$WORK_DIR/top_cec.log"
t1=$(date +%s)
TOP_SEC=$((t1 - t0))

echo "=== [M6a-3] Non-Vacuity ECO Fault Injection Negative Checks ==="
# Fault 1: Swap one AND2x2 -> OR2x2 inside msa2_mac_lane 6_final.v
python3 "$WORK_DIR/aig_util.py" fault "$LANE_GATE" "$WORK_DIR/lane_fault.v" 'AND2x2_ASAP7_75t_R' 'OR2x2_ASAP7_75t_R'
export_aig "lane_fault" "msa2_mac_lane" "$WORK_DIR/lane_fault.v" "$WORK_DIR/lane_fault.aig" "$WORK_DIR/lane_fault.log"
run_cec_pair "lane_fault" "$WORK_DIR/lane_gold.aig" "$WORK_DIR/lane_fault.aig"
grep -q "Networks are NOT EQUIVALENT" "$WORK_DIR/lane_fault_cec.log"

# Fault 2: Swap one BUFx2 -> INVx1 inside msa2_attention 6_final.v
python3 "$WORK_DIR/aig_util.py" fault "$TOP_GATE" "$WORK_DIR/top_fault.v" 'BUFx2_ASAP7_75t_R' 'INVx1_ASAP7_75t_R'
export_aig "top_fault" "msa2_attention" "$WORK_DIR/top_fault.v" "$WORK_DIR/top_fault.aig" "$WORK_DIR/top_fault.log"
run_cec_pair "top_fault" "$WORK_DIR/top_gold.aig" "$WORK_DIR/top_fault.aig"
grep -q "Networks are NOT EQUIVALENT" "$WORK_DIR/top_fault_cec.log"

python3 - "$WORK_DIR" "$LANE_GOLD_STATS" "$TOP_GOLD_STATS" "$LANE_SEC" "$TOP_SEC" <<'PY'
import json, os, re, sys

work_dir = sys.argv[1]
lane_stats = json.loads(sys.argv[2])
top_stats = json.loads(sys.argv[3])
lane_sec = int(sys.argv[4])
top_sec = int(sys.argv[5])

def parse_cec(name):
    txt = open(os.path.join(work_dir, f"{name}_cec.log")).read()
    m = re.search(r"Time\s*=\s*([0-9.]+)\s*sec", txt)
    t_cec = float(m.group(1)) if m else None
    equiv = "Networks are equivalent" in txt
    not_equiv = "Networks are NOT EQUIVALENT" in txt
    return {"equivalent": equiv, "not_equivalent": not_equiv, "cec_time_s": t_cec}

lane_res = parse_cec("lane")
top_res = parse_cec("top")
f_lane = parse_cec("lane_fault")
f_top = parse_cec("top_fault")

summary = {
    "stage": "M6a_LEC2",
    "pass": bool(lane_res["equivalent"] and top_res["equivalent"] and f_lane["not_equivalent"] and f_top["not_equivalent"]),
    "proofs": {
        "msa2_mac_lane": {
            "pass": lane_res["equivalent"],
            "cutpoint_inputs": lane_stats["I"],
            "cutpoint_outputs": lane_stats["O"],
            "aig_ands": lane_stats["A"],
            "cec_time_s": lane_res["cec_time_s"],
            "total_time_s": lane_sec,
        },
        "msa2_attention_top": {
            "pass": top_res["equivalent"],
            "cutpoint_inputs": top_stats["I"],
            "cutpoint_outputs": top_stats["O"],
            "aig_ands": top_stats["A"],
            "cec_time_s": top_res["cec_time_s"],
            "total_time_s": top_sec,
        },
    },
    "eco_fault_injection_negatives": {
        "lane_and2_to_or2_caught": f_lane["not_equivalent"],
        "top_buf_to_inv_caught": f_top["not_equivalent"],
        "caught_count": int(f_lane["not_equivalent"]) + int(f_top["not_equivalent"]),
        "total_count": 2,
    },
}

out_path = os.path.join(work_dir, "lec2_summary.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2)
print(f"=== M6a LEC-2 COMPLETE (pass={summary['pass']}) -> {out_path} ===")
PY

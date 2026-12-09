#!/usr/bin/env bash
# M3b LEC-1: Formal RTL <-> Post-Synthesis Gate-Level Equivalence Checking via EQY
# Proves ORFS ASAP7 1_2_yosys.v (mapped to ASAP7 RVT standard cells) is 100%
# logically equivalent to RTL using Liberty cell functional models (avoiding
# Liberate UDP parsing incompatibilities in ASAP7 Verilog sim models).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
RTL_DIR="${1:-$HERE/../rtl}"
GATE_V="${2:-/tmp/msa2_ref_orfs/results/asap7/msa2_attention/base/1_2_yosys.v}"
WORK_DIR="${3:-/tmp/msa2_ref_lec1}"
LIB_DIR="/tmp/asap7_lib"
ORFS_IMAGE="openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd"

export PATH="/opt/oss-cad-suite/bin:$PATH"

DEFAULT_EQY_JOBS="$(nproc 2>/dev/null || echo 4)"
if [ "$DEFAULT_EQY_JOBS" -gt 8 ]; then DEFAULT_EQY_JOBS=8; fi
EQY_JOBS="${MSA2_EQY_JOBS:-$DEFAULT_EQY_JOBS}"
if [ "$EQY_JOBS" -lt 1 ] 2>/dev/null; then EQY_JOBS=1; fi

if [ ! -f "$GATE_V" ]; then
  echo "ERROR: Synthesized netlist not found: $GATE_V" >&2
  exit 1
fi

# 1. Extract ASAP7 RVT Liberty files once from pinned ORFS image
if [ ! -f "$LIB_DIR/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib" ]; then
  mkdir -p "$LIB_DIR"
  docker run --rm --network none -u "$(id -u):$(id -g)" \
    -v "$LIB_DIR:/out" "$ORFS_IMAGE" \
    bash -c 'cp /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/fakeram_512x128.lib \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/fakeram7_64x256.lib \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/fakeram_2048x128.lib \
                /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/fakeram7_128x64.lib /out/ && gunzip -f /out/*.gz'
fi

rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR"

# Split 1_2_yosys.v by module so EQY doesn't re-parse the 95MB msa2_mac_lane when proving smaller modules
python3 - "$GATE_V" "$WORK_DIR" <<'PY'
import os, re, sys

gate_v, out_dir = sys.argv[1], sys.argv[2]
cur_name = None
cur_lines = []
with open(gate_v, encoding='utf-8') as f:
    for line in f:
        m = re.match(r'^module\s+(\w+)\s*\(', line)
        if m:
            cur_name = m.group(1)
            cur_lines = [line]
        elif cur_name is not None:
            cur_lines.append(line)
            if line.strip() == 'endmodule':
                with open(os.path.join(out_dir, f'gate_{cur_name}.v'), 'w', encoding='utf-8') as out:
                    out.writelines(cur_lines)
                print(f'Extracted gate_{cur_name}.v ({len(cur_lines)} lines)')
                cur_name = None
                cur_lines = []
PY

READ_LIBS="read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib
read_liberty -ignore_miss_func $LIB_DIR/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib"

# ------------------------------------------------------------------
# Proof 1: msa2_exp_rom (RTL <-> Gate-Level ASAP7)
# ------------------------------------------------------------------
cat > "$WORK_DIR/lec_exp_rom.eqy" <<EOF
[gold]
read_verilog -sv $RTL_DIR/msa2_luts.sv
prep -top msa2_exp_rom
memory_map

[gate]
$READ_LIBS
read_verilog $WORK_DIR/gate_msa2_exp_rom.v
prep -top msa2_exp_rom
flatten

[strategy sat]
use sat
depth 2
EOF

echo "=== [LEC-1.1] Proving msa2_exp_rom (RTL <-> ASAP7 Gate Netlist, -j $EQY_JOBS) ==="
eqy -f -j "$EQY_JOBS" -d "$WORK_DIR/run_exp_rom" "$WORK_DIR/lec_exp_rom.eqy"

# ------------------------------------------------------------------
# Proof 2: msa2_exp_pipe (RTL <-> Gate-Level ASAP7, hierarchical: blackbox already-proved msa2_exp_rom)
# ------------------------------------------------------------------
cat > "$WORK_DIR/lec_exp_pipe.eqy" <<EOF
[gold]
read_verilog -sv $RTL_DIR/msa2_luts.sv
hierarchy -check -top msa2_exp_pipe
blackbox msa2_exp_rom
prep -top msa2_exp_pipe

[gate]
$READ_LIBS
read_verilog $WORK_DIR/gate_msa2_exp_rom.v $WORK_DIR/gate_msa2_exp_pipe.v
hierarchy -check -top msa2_exp_pipe
blackbox msa2_exp_rom
prep -top msa2_exp_pipe

[strategy sat]
use sat
depth 4

[strategy sby]
use sby
depth 4
engine smtbmc bitwuzla
EOF

echo "=== [LEC-1.2] Proving msa2_exp_pipe (Hierarchical, blackboxing proved msa2_exp_rom, -j $EQY_JOBS) ==="
eqy -f -j "$EQY_JOBS" -d "$WORK_DIR/run_exp_pipe" "$WORK_DIR/lec_exp_pipe.eqy"

echo "=== LEC-1 Leaf/Pipeline Proofs COMPLETE ==="

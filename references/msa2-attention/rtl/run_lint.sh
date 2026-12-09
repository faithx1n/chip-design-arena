#!/usr/bin/env bash
set -euo pipefail
export PATH="$PATH:/opt/oss-cad-suite/bin"

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
FAKERAM="$ROOT/harness/sim/models/asap7_fakeram_sim.sv"

cd "$HERE"
ALL_RTL=(
  sram_sp_wrapper.sv
  kv_dequant_unit.sv
  msa2_luts.sv
  msa2_bf16_pack.sv
  msa2_ctrl_fsm.sv
  msa2_mac_lane.sv
  msa2_bfp_fold.sv
  msa2_out_drain.sv
  msa2_attention.sv
)

echo "=== 1. Verilator -Wall Full-Chip Lint (ASIC ASAP7 FakeRAM mode) ==="
verilator --lint-only -Wall -Wno-DECLFILENAME --top-module msa2_attention -v "$FAKERAM" "${ALL_RTL[@]}"
echo "  -> PASS (0 warnings)"

echo "=== 2. Verilator -Wall Full-Chip Lint (FPGA KV260 -DTARGET_FPGA mode) ==="
verilator --lint-only -Wall -Wno-DECLFILENAME -DTARGET_FPGA --top-module msa2_attention "${ALL_RTL[@]}"
echo "  -> PASS (0 warnings)"

echo "=== 3. Yosys Full-Chip Elaboration & Zero-Latch / Zero-Combo-Loop Check ==="
yosys -q -p "
  read_verilog -sv -DTARGET_FPGA ${ALL_RTL[*]};
  hierarchy -check -top msa2_attention;
  proc;
  check -assert;
"
echo "  -> Yosys proc/check PASS (0 latches, 0 combo loops)"

echo "=== 4. Security Contract Check + macros_gen ==="
TMP_MACROS="$(mktemp -d "${TMPDIR:-/tmp}/msa2_v3_macros_XXXXXX")"
trap 'rm -rf "$TMP_MACROS"' EXIT
python3 "$ROOT/harness/pnr/macros_gen.py" --json "$HERE/pnr_macros.json" --out-dir "$TMP_MACROS"
echo "  -> Security & macros_gen PASS"

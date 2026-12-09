#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
RTL_DIR="${1:-$HERE/../rtl}"
OUT_DIR="${2:-/tmp/msa2_v3_tb}"
FAKERAM_LIB="$ROOT/harness/sim/models/asap7_fakeram_sim.sv"

mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
rm -f "$OUT_DIR/results.xml"
export PATH="$PATH:/opt/oss-cad-suite/bin"
export PYTHONPATH="$HERE:$HERE/../ref:${PYTHONPATH:-}"

BUILD_JOBS="${MSA2_TB_BUILD_JOBS:-4}"
RTL_FILES=""
for f in "$RTL_DIR"/*.sv "$RTL_DIR"/*.v; do
  if [ -f "$f" ]; then
    RTL_FILES="$RTL_FILES $f"
  fi
done

make -C "$HERE" -f Makefile \
  SIM=verilator TOPLEVEL=msa2_attention MODULE=tb_msa2 \
  VERILOG_SOURCES="$RTL_FILES" \
  EXTRA_ARGS="-Wno-fatal -v $FAKERAM_LIB" \
  BUILD_ARGS="-j$BUILD_JOBS" \
  SIM_BUILD="$OUT_DIR/sim_build" \
  COCOTB_RESULTS_FILE="$OUT_DIR/results.xml"

#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
RTL_DIR="${1:-$HERE/../rtl}"
OUT_DIR="${2:-${MSA2_COV_WORK:-/tmp/msa2_v3_cov}}"
FAKERAM_LIB="$ROOT/harness/sim/models/asap7_fakeram_sim.sv"

mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
rm -f "$OUT_DIR/coverage.dat" "$OUT_DIR/func_cov.json" "$OUT_DIR/results.xml" "$OUT_DIR/coverage_report.md" "$OUT_DIR/coverage_summary.json"
rm -rf "$OUT_DIR/annotated"
export PATH="$PATH:/opt/oss-cad-suite/bin"
export PYTHONPATH="$HERE:$HERE/../ref:${PYTHONPATH:-}"

BUILD_JOBS="${MSA2_TB_BUILD_JOBS:-4}"
RTL_FILES=""
for f in "$RTL_DIR"/*.sv "$RTL_DIR"/*.v; do
  if [ -f "$f" ]; then
    RTL_FILES="$RTL_FILES $f"
  fi
done

echo "=== [M2-V3] Running Full 10-Test CDV Regression (Directed + CRV + 2x Full 128-Page) with 3-in-1 Coverage ==="
MSA2_TB_COV=1 \
MSA2_TB_WHITEBOX=1 \
MSA2_TB_FULL128=1 \
MSA2_TB_COV_JSON="$OUT_DIR/func_cov.json" \
make -C "$HERE" -f Makefile \
  SIM=verilator TOPLEVEL=msa2_attention MODULE=tb_msa2 \
  VERILOG_SOURCES="$RTL_FILES" \
  EXTRA_ARGS="-Wno-fatal -v $FAKERAM_LIB" \
  PLUSARGS="+verilator+coverage+file+$OUT_DIR/coverage.dat" \
  BUILD_ARGS="-j$BUILD_JOBS" \
  SIM_BUILD="$OUT_DIR/sim_build" \
  COCOTB_RESULTS_FILE="$OUT_DIR/results.xml"

echo "=== [M2-V3] Parsing 3-in-1 Coverage Report ==="
python3 "$HERE/parse_coverage.py" \
  --dat "$OUT_DIR/coverage.dat" \
  --func-json "$OUT_DIR/func_cov.json" \
  --rtl-dir "$RTL_DIR" \
  --annotate-dir "$OUT_DIR/annotated" \
  --out-md "$OUT_DIR/coverage_report.md" \
  --out-json "$OUT_DIR/coverage_summary.json"

cp "$OUT_DIR/coverage_report.md" "$HERE/COVERAGE_REPORT.md"
cp "$OUT_DIR/coverage_summary.json" "$HERE/coverage_summary.json"
echo "=== [M2-V3] Signoff coverage reports saved to $HERE/COVERAGE_REPORT.md & $HERE/coverage_summary.json ==="

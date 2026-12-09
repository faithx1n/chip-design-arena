#!/usr/bin/env bash
# Unified M6 Post-PnR Signoff Runner (M6a LEC-2 + M6b 4-State GLS + SDF + VCD Dynamic Power)
# Usage: bash references/msa2-attention/signoff/run_m6_all.sh [orfs_work_dir] [m6_tmp_dir]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ORFS_DIR="${1:-${MSA2_ORFS_DIR:-/tmp/msa2_orfs_hier}}"
M6_WORK="${2:-${MSA2_M6_WORK:-/tmp/msa2_ref_m6}}"

mkdir -p "$M6_WORK"

echo "================================================================"
echo "  M6 Post-PnR Signoff Suite (msa2_attention, ASAP7 7nm)"
echo "  ORFS_DIR = $ORFS_DIR"
echo "  M6_WORK  = $M6_WORK"
echo "================================================================"

bash "$HERE/run_lec2.sh"          "$ORFS_DIR" "$M6_WORK"
bash "$HERE/run_gls_lane.sh"      "$ORFS_DIR" "$M6_WORK"
bash "$HERE/run_gls_top.sh"       "$ORFS_DIR" "$M6_WORK"
bash "$HERE/run_sdf_vcd_power.sh" "$ORFS_DIR" "$M6_WORK"

python3 "$HERE/parse_m6_signoff.py" "$M6_WORK" "$HERE"

echo "================================================================"
echo "  M6 Post-PnR Signoff ALL PASS!"
echo "  Report : $HERE/SIGNOFF_REPORT.md"
echo "  Summary: $HERE/signoff_summary.json"
echo "================================================================"

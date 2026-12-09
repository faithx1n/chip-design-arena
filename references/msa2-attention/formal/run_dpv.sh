#!/usr/bin/env bash
# G3a 算术叶单元穷尽形式化证明（DPV-01 ~ DPV-05，含 prove + cover 防虚假通过，多核并发）
# 用法：bash run_dpv.sh [work_dir]
#   中间产物默认输出至 /tmp/msa2_ref_dpv（不污染源码目录），精简签核报告自动写回 formal_summary.json / FORMAL_REPORT.md
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"
if [ -d /opt/oss-cad-suite/bin ]; then
  export PATH="/opt/oss-cad-suite/bin:$PATH"
fi

WORK_DIR="${1:-${MSA2_FORMAL_WORK:-/tmp/msa2_ref_dpv}}"
mkdir -p "$WORK_DIR"
WORK_DIR="$(cd "$WORK_DIR" && pwd)"

SBY_JOBS="${MSA2_SBY_JOBS:-2}"
shopt -s nullglob
SBY_FILES=(dpv*.sby)
shopt -u nullglob
if [ "${#SBY_FILES[@]}" -eq 0 ]; then
  echo "ERROR: No dpv*.sby files found in $HERE" >&2
  exit 1
fi
LOG_DIR="$(mktemp -d "${TMPDIR:-/tmp}/msa2_dpv_XXXXXX")"
trap 'rm -rf "$LOG_DIR"' EXIT

PIDS=()
for sby_file in "${SBY_FILES[@]}"; do
  job="${sby_file%.sby}"
  echo "[LAUNCH] SymbiYosys + Bitwuzla (-j $SBY_JOBS, work=$WORK_DIR/$job): $sby_file"
  sby -f -j "$SBY_JOBS" --prefix "$WORK_DIR/$job" "$sby_file" > "$LOG_DIR/${sby_file}.log" 2>&1 &
  PIDS+=($!)
done

ANY_FAIL=0
for i in "${!SBY_FILES[@]}"; do
  sby_file="${SBY_FILES[$i]}"
  pid="${PIDS[$i]}"
  rc=0
  wait "$pid" || rc=$?
  echo "================================================================"
  echo "SymbiYosys + Bitwuzla: $sby_file (rc=$rc)"
  echo "================================================================"
  cat "$LOG_DIR/${sby_file}.log"
  if [ "$rc" -ne 0 ]; then
    ANY_FAIL=1
  fi
done

python3 "$HERE/parse_formal.py" \
  --sby-dir "$HERE" \
  --work-dir "$WORK_DIR" \
  --sby-files "${SBY_FILES[@]}" \
  --merge \
  --out-json "$HERE/formal_summary.json" \
  --out-md "$HERE/FORMAL_REPORT.md" || true

if [ "$ANY_FAIL" -ne 0 ]; then
  echo "ERROR: One or more DPV proofs FAILED!" >&2
  exit 1
fi

echo "================================================================"
echo "ALL DPV PROOFS (${#SBY_FILES[@]} jobs, PROVE + COVER) PASSED! (work=$WORK_DIR)"
echo "================================================================"

#!/usr/bin/env bash
# 通用 G1 仿真 runner：把提交的 RTL 跑在任务指定的参考 VIP 上，逐个向量检查输出。
#
# 用法（推荐通用形式，适用于任意端到端芯片设计）：
#   bash harness/sim/run_sim.sh \
#     --top <top_module> \
#     --vip-dir <task_sim_dir> \
#     --vip-module <vip_py_module> \
#     --ref-dir <task_ref_dir> \
#     --rtl <rtl_dir> \
#     --vectors <vector_dir> \
#     --out <out_dir>
#
# 兼容简写（未显式指定 --top/--vip-module 时默认使用 references/msa2-attention）：
#   bash harness/sim/run_sim.sh <rtl_dir> <vector_dir> <out_dir>
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

TOP_MODULE="${SIM_TOP:-}"
VIP_DIR="${SIM_VIP_DIR:-}"
VIP_MODULE="${SIM_VIP_MODULE:-}"
REF_DIR="${SIM_REF_DIR:-}"
RTL_DIR=""
VEC_DIR=""
OUT_DIR=""

POSITIONAL=()
while [ $# -gt 0 ]; do
  case "$1" in
    --top)        TOP_MODULE="$2"; shift 2 ;;
    --vip-dir)    VIP_DIR="$2"; shift 2 ;;
    --vip-module) VIP_MODULE="$2"; shift 2 ;;
    --ref-dir)    REF_DIR="$2"; shift 2 ;;
    --rtl)        RTL_DIR="$2"; shift 2 ;;
    --vectors)    VEC_DIR="$2"; shift 2 ;;
    --out)        OUT_DIR="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,15p' "$0"
      exit 0
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done

if [ -z "$RTL_DIR" ] && [ "${#POSITIONAL[@]}" -ge 1 ]; then RTL_DIR="${POSITIONAL[0]}"; fi
if [ -z "$VEC_DIR" ] && [ "${#POSITIONAL[@]}" -ge 2 ]; then VEC_DIR="${POSITIONAL[1]}"; fi
if [ -z "$OUT_DIR" ] && [ "${#POSITIONAL[@]}" -ge 3 ]; then OUT_DIR="${POSITIONAL[2]}"; fi

if [ -z "$RTL_DIR" ] || [ -z "$VEC_DIR" ] || [ -z "$OUT_DIR" ]; then
  echo "用法: run_sim.sh [--top <top> --vip-dir <dir> --vip-module <mod> --ref-dir <dir>] <rtl_dir> <vector_dir> <out_dir>" >&2
  exit 1
fi

TOP_MODULE="${TOP_MODULE:-msa2_attention}"
VIP_DIR="${VIP_DIR:-$ROOT/references/msa2-attention/sim}"
VIP_MODULE="${VIP_MODULE:-vip_msa2}"
REF_DIR="${REF_DIR:-$ROOT/references/msa2-attention/ref}"

RTL_DIR="$(cd "$RTL_DIR" && pwd)"
VEC_DIR="$(cd "$VEC_DIR" && pwd)"
VIP_DIR="$(cd "$VIP_DIR" && pwd)"
REF_DIR="$(cd "$REF_DIR" && pwd)"

mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
export PYTHONPATH="$REF_DIR:$VIP_DIR:$HERE:${PYTHONPATH:-}"

# 安全策略检查（递归扫描 .sv/.v/.svh/.vh，去注释拦截 FakeRAM 重定义与越界 include）
python3 "$HERE/check_rtl_policy.py" "$RTL_DIR"

RTL_FILES=""
for f in "$RTL_DIR"/*.sv "$RTL_DIR"/*.v; do
  if [ -f "$f" ]; then
    RTL_FILES="$RTL_FILES $f"
  fi
done
if [ -z "$RTL_FILES" ]; then echo "在 $RTL_DIR 里找不到 .sv / .v" >&2; exit 1; fi

FAKERAM_LIB="$HERE/models/asap7_fakeram_sim.sv"
SIM_TIMEOUT="${SIM_TIMEOUT:-${MSA2_SIM_TIMEOUT:-300}}"
DEFAULT_CPUS="$(nproc 2>/dev/null || echo 4)"
if [ "$DEFAULT_CPUS" -gt 8 ]; then DEFAULT_CPUS=8; fi
SIM_JOBS="${SIM_JOBS:-${MSA2_SIM_JOBS:-$DEFAULT_CPUS}}"
BUILD_JOBS="${SIM_BUILD_JOBS:-${MSA2_SIM_BUILD_JOBS:-$DEFAULT_CPUS}}"
if [ "$SIM_JOBS" -lt 1 ] 2>/dev/null; then SIM_JOBS=1; fi
if [ "$BUILD_JOBS" -lt 1 ] 2>/dev/null; then BUILD_JOBS=1; fi
ANY_FAIL=0

run_sim_cmd() {
  if [ "$SIM_TIMEOUT" -gt 0 ] 2>/dev/null; then
    timeout -k 10 "$SIM_TIMEOUT" "$@"
  else
    "$@"
  fi
}

SUMMARY="$OUT_DIR/summary.txt"
JSONL_TMP="$OUT_DIR/_sim_cases.jsonl"
: > "$SUMMARY"
: > "$JSONL_TMP"

record_case() {
  local name="$1" rc="$2" work="$3"
  local status="PASS" detail=""
  if [ "$rc" -eq 0 ]; then
    echo "$name PASS" >> "$SUMMARY"
  elif [ "$rc" -eq 124 ]; then
    status="TIMEOUT"
    detail="TIMEOUT ${SIM_TIMEOUT}s"
    ANY_FAIL=1
    echo "TIMEOUT after ${SIM_TIMEOUT}s" >> "$work/sim.log"
    echo "$name FAIL (TIMEOUT ${SIM_TIMEOUT}s)" >> "$SUMMARY"
  else
    status="FAIL"
    detail="exit $rc"
    ANY_FAIL=1
    echo "$name FAIL" >> "$SUMMARY"
  fi
  tail -n 4 "$work/sim.log" >> "$SUMMARY" || true
  python3 - "$name" "$status" "$rc" "$detail" <<'PY' >> "$JSONL_TMP"
import json, sys
print(json.dumps({
    'name': sys.argv[1],
    'status': sys.argv[2],
    'rc': int(sys.argv[3]),
    'detail': sys.argv[4],
}, ensure_ascii=False))
PY
}

# 单次并行编译 Verilator 可执行体 Vtop，避免后续多用例并发竞争 SIM_BUILD
SIM_BUILD_DIR="$OUT_DIR/sim_build"
set +e
run_sim_cmd make -C "$HERE" -f Makefile \
     SIM=verilator TOPLEVEL="$TOP_MODULE" MODULE="$VIP_MODULE" \
     VERILOG_SOURCES="$RTL_FILES" \
     EXTRA_ARGS="-Wno-fatal -v $FAKERAM_LIB" \
     BUILD_ARGS="-j$BUILD_JOBS" \
     SIM_BUILD="$SIM_BUILD_DIR" \
     "$SIM_BUILD_DIR/Vtop" \
     > "$OUT_DIR/build.log" 2>&1
BUILD_RC=$?
set -e
if [ "$BUILD_RC" -ne 0 ]; then
  echo "Verilator 编译失败 (rc=$BUILD_RC)，日志尾部如下 ($OUT_DIR/build.log):" >&2
  tail -n 40 "$OUT_DIR/build.log" >&2 || true
  exit "$BUILD_RC"
fi

launch_one_case() {
  local name="$1" vec="$2"
  shift 2
  local work="$OUT_DIR/$name"
  mkdir -p "$work"
  rm -f "$work/results.xml" "$work/rc"
  set +e
  run_sim_cmd env MSA2_VECTOR="$vec" SIM_VECTOR="$vec" "$@" make -C "$HERE" -f Makefile \
       SIM=verilator TOPLEVEL="$TOP_MODULE" MODULE="$VIP_MODULE" \
       VERILOG_SOURCES="$RTL_FILES" \
       EXTRA_ARGS="-Wno-fatal -v $FAKERAM_LIB" \
       SIM_BUILD="$SIM_BUILD_DIR" COCOTB_RESULTS_FILE="$work/results.xml" \
       > "$work/sim.log" 2>&1
  local rc=$?
  set -e
  echo "$rc" > "$work/rc"
}

CASE_NAMES=()
enqueue_case() {
  local name="$1"
  CASE_NAMES+=("$name")
  if [ "$SIM_JOBS" -le 1 ]; then
    launch_one_case "$@"
    return
  fi
  while [ "$(jobs -rp | wc -l)" -ge "$SIM_JOBS" ]; do
    wait -n 2>/dev/null || true
  done
  launch_one_case "$@" &
}

shopt -s nullglob
NPZ_FILES=("$VEC_DIR"/*.npz)
shopt -u nullglob
if [ "${#NPZ_FILES[@]}" -eq 0 ]; then
  echo "在 $VEC_DIR 中未找到任何 .npz 测试向量" >&2
  exit 1
fi

for npz in "${NPZ_FILES[@]}"; do
  name="$(basename "$npz" .npz)"
  enqueue_case "$name" "$npz"
done

# 仅当运行 MSA2 VIP 时追加协议压力与 FP8 NaN 安全归零防作弊用例
if [ "$VIP_MODULE" = "vip_msa2" ]; then
  STRESS_VEC="$VEC_DIR/varlen_short.npz"
  if [ ! -f "$STRESS_VEC" ]; then
    STRESS_VEC="${NPZ_FILES[0]}"
  fi
  enqueue_case "protocol_stress" "$STRESS_VEC" \
    MSA2_STRESS_BP=1 MSA2_B2B=1 MSA2_TEST_MID_RST=1
  if [ "${MSA2_SKIP_NAN_TEST:-0}" != "1" ]; then
    enqueue_case "fp8_nan_safety" "$STRESS_VEC" MSA2_TEST_FP8_NAN=1 MSA2_B2B=1
  fi
fi

wait

for name in "${CASE_NAMES[@]}"; do
  work="$OUT_DIR/$name"
  rc="$(cat "$work/rc" 2>/dev/null || echo 1)"
  record_case "$name" "$rc" "$work"
done

python3 - "$OUT_DIR/sim_summary.json" "$JSONL_TMP" "$ANY_FAIL" <<'PY'
import json, sys
out_path, jl_path, any_fail = sys.argv[1], sys.argv[2], int(sys.argv[3])
cases = []
with open(jl_path, encoding='utf-8') as f:
    for line in f:
        if line.strip():
            cases.append(json.loads(line))
with open(out_path, 'w', encoding='utf-8') as f:
    json.dump({
        'pass': (any_fail == 0) and len(cases) > 0,
        'total': len(cases),
        'passed': sum(1 for c in cases if c['status'] == 'PASS'),
        'failed': sum(1 for c in cases if c['status'] != 'PASS'),
        'cases': cases,
    }, f, ensure_ascii=False, indent=2)
PY

cat "$SUMMARY"
exit "$ANY_FAIL"

#!/usr/bin/env bash
# 通用 G2–G4 物理实现 runner：ORFS + ASAP7（强制断网、锁定 digest、声明式白名单宏配置）
#
# 用法（推荐通用形式，适用于任意芯片设计）：
#   bash harness/pnr/run_pnr.sh \
#     --design-dir <task_pnr_dir> \
#     --rtl <rtl_dir> \
#     --out <out_dir> \
#     [--clk-ps <clock_period_ps>] \
#     [--platform <asap7>] \
#     [--top <design_name>]
#
# 兼容简写（未传 --design-dir 时读取 PNR_DESIGN_DIR 或回退至 references/msa2-attention/pnr）：
#   bash harness/pnr/run_pnr.sh <rtl_dir> <out_dir> [clock_period_ps]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

DESIGN_DIR="${PNR_DESIGN_DIR:-}"
RTL_DIR=""
OUT_DIR=""
CLK_PS="${CLK_PS:-${MSA2_CLK_PS:-}}"
PLATFORM="${PNR_PLATFORM:-asap7}"
TOP_NAME="${PNR_TOP:-}"

POSITIONAL=()
while [ $# -gt 0 ]; do
  case "$1" in
    --design-dir) DESIGN_DIR="$2"; shift 2 ;;
    --rtl)        RTL_DIR="$2"; shift 2 ;;
    --out)        OUT_DIR="$2"; shift 2 ;;
    --clk-ps)     CLK_PS="$2"; shift 2 ;;
    --platform)   PLATFORM="$2"; shift 2 ;;
    --top)        TOP_NAME="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,14p' "$0"
      exit 0
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done

if [ -z "$RTL_DIR" ] && [ "${#POSITIONAL[@]}" -ge 1 ]; then
  RTL_DIR="${POSITIONAL[0]}"
fi
if [ -z "$OUT_DIR" ] && [ "${#POSITIONAL[@]}" -ge 2 ]; then
  OUT_DIR="${POSITIONAL[1]}"
fi
if [ -z "$CLK_PS" ] && [ "${#POSITIONAL[@]}" -ge 3 ]; then
  CLK_PS="${POSITIONAL[2]}"
fi
if [ -z "$DESIGN_DIR" ]; then
  DESIGN_DIR="$ROOT/references/msa2-attention/pnr"
fi

if [ -z "$RTL_DIR" ] || [ -z "$OUT_DIR" ]; then
  echo "用法: run_pnr.sh --design-dir <pnr_cfg_dir> --rtl <rtl_dir> --out <out_dir> [--clk-ps <ps>]" >&2
  exit 1
fi
if [ ! -f "$DESIGN_DIR/config.mk" ]; then
  echo "错误：在 $DESIGN_DIR 中找不到 config.mk" >&2
  exit 1
fi

RTL_DIR="$(cd "$RTL_DIR" && pwd)"
DESIGN_DIR="$(cd "$DESIGN_DIR" && pwd)"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"

if [ -z "$TOP_NAME" ]; then
  TOP_NAME="$(sed -nE 's/^[[:space:]]*export[[:space:]]+DESIGN_NAME[[:space:]]*[:?]?=[[:space:]]*([A-Za-z0-9_]+).*/\1/p' "$DESIGN_DIR/config.mk" | head -n 1)"
fi
if [ -z "$TOP_NAME" ]; then
  echo "错误：无法从 $DESIGN_DIR/config.mk 解析 DESIGN_NAME，请通过 --top 显式传入" >&2
  exit 1
fi
CLK_PS="${CLK_PS:-2000}"

# 安全策略检查：禁止重定义平台 FakeRAM 宏或越界 include
python3 "$ROOT/harness/sim/check_rtl_policy.py" "$RTL_DIR"

# 锁定 ORFS 镜像 digest（可由评测管理员通过 ORFS_IMAGE / MSA2_ORFS_IMAGE 显式覆盖）
ORFS_IMAGE="${ORFS_IMAGE:-${MSA2_ORFS_IMAGE:-openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd}}"
# 可配置超时（秒，默认 7200；设为 0 关闭超时）
PNR_TIMEOUT="${PNR_TIMEOUT:-${MSA2_PNR_TIMEOUT:-7200}}"
# OpenROAD 线程上限（防高线程 DRT 在 24 GB 内存环境 OOM；可通过 PNR_CORES / MSA2_PNR_CORES 覆盖）
DEFAULT_PNR_CORES="$(nproc 2>/dev/null || echo 4)"
if [ "$DEFAULT_PNR_CORES" -gt 6 ]; then DEFAULT_PNR_CORES=6; fi
PNR_CORES="${PNR_CORES:-${MSA2_PNR_CORES:-$DEFAULT_PNR_CORES}}"
if [ "$PNR_CORES" -lt 1 ] 2>/dev/null; then PNR_CORES=1; fi

# 可选跳过 Stage 6 KLayout GDS 合并（SKIP_GDS=1 / MSA2_SKIP_GDS=1 时完整跑完 1_synth -> 6_report）
SKIP_GDS_FLAG="${SKIP_GDS:-${MSA2_SKIP_GDS:-0}}"
if [ -n "${PNR_TARGET:-${MSA2_PNR_TARGET:-}}" ]; then
  PNR_TARGET="${PNR_TARGET:-$MSA2_PNR_TARGET}"
elif [ "$SKIP_GDS_FLAG" = "1" ]; then
  PNR_TARGET="/work/logs/${PLATFORM}/${TOP_NAME}/base/6_report.log elapsed"
else
  PNR_TARGET="finish"
fi

# 安全隔离：拒绝直接 include 提交方的 pnr_macros.mk，仅接受声明式白名单 pnr_macros.json
GEN_DIR="$OUT_DIR/_harness_gen"
mkdir -p "$GEN_DIR"
MACROS_MK=""
if [ -f "$RTL_DIR/pnr_macros.json" ]; then
  python3 "$HERE/macros_gen.py" --json "$RTL_DIR/pnr_macros.json" --out-dir "$GEN_DIR"
  MACROS_MK="/harness_gen/generated_macros.mk"
elif [ -f "$RTL_DIR/pnr_macros.mk" ]; then
  echo "安全错误：禁止直接 include 提交方的 pnr_macros.mk（存在 Makefile 注入风险）。" >&2
  echo "请改为提供声明式白名单 $RTL_DIR/pnr_macros.json（格式见 docs/task_schema.md）。" >&2
  exit 1
fi

CONTAINER_NAME="orfs_pnr_$$_$(date +%s)"
cleanup_container() {
  docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
}
trap cleanup_container INT TERM EXIT

# 断网运行（--network none），符合 methodology.md §6 隔离协议
DOCKER_CMD=(
  docker run --rm --network none --name "$CONTAINER_NAME" -u "$(id -u):$(id -g)"
  -e FLOW_HOME=/OpenROAD-flow-scripts/flow/
  -e WORK_HOME=/work
  -e "CLK_PS=$CLK_PS"
  -e "MSA2_CLK_PS=$CLK_PS"
  -e "NUM_CORES=$PNR_CORES"
  -e "PNR_TARGET=$PNR_TARGET"
  -v "$RTL_DIR:/rtl:ro"
  -v "$GEN_DIR:/harness_gen:ro"
  -e "DESIGN_MACROS_MK=$MACROS_MK"
  -e "MSA2_MACROS_MK=$MACROS_MK"
  -v "$DESIGN_DIR:/design:ro"
  -v "$OUT_DIR:/work"
  "$ORFS_IMAGE"
  bash -c 'set -e; cd /OpenROAD-flow-scripts/flow; if [ -f ../env.sh ]; then . ../env.sh; fi; FILES=$(LC_ALL=C ls /rtl/*.sv /rtl/*.v 2>/dev/null | sort | tr "\n" " "); if [ -z "$FILES" ]; then echo "没有 RTL 文件" >&2; exit 1; fi; if [ -f /design/block.mk ]; then make DESIGN_CONFIG=/design/block.mk generate_abstract elapsed; fi; make DESIGN_CONFIG=/design/config.mk VERILOG_FILES="$FILES" $PNR_TARGET'
)

# 记录本次运行指纹，供 collect.py 写入 metrics.json
cat > "$OUT_DIR/pnr_meta.json" <<EOF
{
  "orfs_image": "$ORFS_IMAGE",
  "platform": "$PLATFORM",
  "design_name": "$TOP_NAME",
  "clock_period_ps": $CLK_PS,
  "network_mode": "none"
}
EOF

set +e
if [ "$PNR_TIMEOUT" -gt 0 ] 2>/dev/null; then
  timeout -k 30 "$PNR_TIMEOUT" "${DOCKER_CMD[@]}"
  rc=$?
else
  "${DOCKER_CMD[@]}"
  rc=$?
fi
set -e

if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
  if [ "$rc" -eq 137 ]; then
    echo "错误：ORFS PnR 被 SIGKILL 终止（rc=137，可能触发宿主机 OOM Killer 或超时强杀），正在清理容器 $CONTAINER_NAME" >&2
  else
    echo "错误：ORFS PnR 超时（${PNR_TIMEOUT}s，rc=$rc），正在强制清理容器 $CONTAINER_NAME" >&2
  fi
  cleanup_container
  exit 124
elif [ "$rc" -ne 0 ]; then
  exit "$rc"
fi

echo "ORFS 输出在 $OUT_DIR；最终报告见 logs/${PLATFORM}/${TOP_NAME}/base/6_report.json"

#!/usr/bin/env bash
# 统一 Vivado 批量运行封装（自动适配 WSL Linux 原生 Vivado 与 Windows 侧 Vivado 互操作）
#
# 子命令：
#   1. 编出与 RTL 无关的 KV260 Day-1 DMA 环回 Bitstream：
#        bash harness/fpga/run_vivado.sh loopback <out_dir> [clk_mhz=150] [jobs=8]
#   2. 对任意 RTL 目录运行 KV260 OOC 综合与资源/时序核查（未来 RTL 冻结后即插即用）：
#        bash harness/fpga/run_vivado.sh ooc <rtl_dir> <top_module> <out_dir> [clk_ns=5.0] [clk_port=clk] [jobs=8]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-}"
if [ -z "$MODE" ]; then
    echo "用法:" >&2
    echo "  bash harness/fpga/run_vivado.sh loopback <out_dir> [clk_mhz=150] [jobs=8]" >&2
    echo "  bash harness/fpga/run_vivado.sh ooc <rtl_dir> <top_module> <out_dir> [clk_ns=5.0] [clk_port=clk] [jobs=8]" >&2
    exit 1
fi
shift

# 通过 check_fpga_env.py 自动发现 Vivado（优先 Linux 原生，其次 Windows 侧 vivado.bat）
VIVADO_INFO="$(python3 - "$HERE/check_fpga_env.py" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("chk", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
cands = mod._find_vivado_candidates()
if not cands:
    print("NONE|NONE")
else:
    print(f"{cands[0]['mode']}|{cands[0]['path']}")
PY
)"

VIVADO_MODE="${VIVADO_INFO%%|*}"
VIVADO_PATH="${VIVADO_INFO#*|}"

if [ "$VIVADO_MODE" = "NONE" ]; then
    echo "错误：未检测到 Vivado！请先按 harness/fpga/README.md 安装 Vivado Standard Edition，或设置 VIVADO_BIN。" >&2
    exit 2
fi

to_vivado_path() {
    local p="$1"
    if [ "$VIVADO_MODE" = "windows_interop" ]; then
        local wp
        wp="$(wslpath -w "$p")"
        if [[ "$wp" == \\\\* ]]; then
            echo "错误：Windows 版 Vivado 不支持 WSL UNC 路径 ($wp)。" >&2
            echo "请将输入/输出目录放在 Windows 挂载盘下（例如 <win_mount>/fpga_env/builds/...）。" >&2
            return 1
        fi
        # 使用正斜杠传给 Vivado Tcl，避免反斜杠转义问题
        echo "${wp//\\//}"
    else
        echo "$p"
    fi
}

run_vivado_batch() {
    local tcl_script="$1"
    shift
    local log_dir="$1"
    shift
    mkdir -p "$log_dir"
    local v_tcl
    v_tcl="$(to_vivado_path "$tcl_script")"
    local v_log
    v_log="$(to_vivado_path "$log_dir/vivado.log")"
    local v_jou
    v_jou="$(to_vivado_path "$log_dir/vivado.jou")"

    if [ "$VIVADO_MODE" = "windows_interop" ]; then
        local cmd_exe
        cmd_exe="$(command -v cmd.exe 2>/dev/null || echo /mnt/c/Windows/System32/cmd.exe)"
        if [ ! -x "$cmd_exe" ]; then
            echo "错误：未找到 Windows cmd.exe ($cmd_exe)，无法通过 WSL 互操作调用 Vivado。" >&2
            return 1
        fi
        local v_bin
        v_bin="$(wslpath -w "$VIVADO_PATH")"
        (
            cd "$log_dir"
            "$cmd_exe" /c "$v_bin" -mode batch -nojournal -log "$v_log" -source "$v_tcl" -tclargs "$@"
        )
    else
        "$VIVADO_PATH" -mode batch -journal "$v_jou" -log "$v_log" -source "$v_tcl" -tclargs "$@"
    fi
}

case "$MODE" in
    loopback)
        OUT_DIR="${1:?缺少 out_dir}"
        CLK_MHZ="${2:-150}"
        JOBS="${3:-8}"
        SKIP_IMPL="${4:-${SKIP_IMPL:-0}}"
        mkdir -p "$OUT_DIR"
        OUT_DIR="$(cd "$OUT_DIR" && pwd)"

        BOARD_DIR="${KV260_BOARD_FILES:-$HOME/fpga_env/board_files}"

        echo "== 启动 Vivado ($VIVADO_MODE): KV260 DMA Loopback -> $OUT_DIR (clk=${CLK_MHZ}MHz, jobs=${JOBS}, skip_impl=${SKIP_IMPL}) =="
        run_vivado_batch "$HERE/tcl/build_loopback_bd.tcl" "$OUT_DIR" \
            "$(to_vivado_path "$OUT_DIR")" "$(to_vivado_path "$BOARD_DIR")" "$CLK_MHZ" "$JOBS" "$SKIP_IMPL"

        if [ "$SKIP_IMPL" = "0" ] && [ -f "$OUT_DIR/utilization.rpt" ] && [ -f "$OUT_DIR/timing_summary.rpt" ]; then
            python3 "$HERE/parse_vivado_reports.py" \
                --util "$OUT_DIR/utilization.rpt" \
                --timing "$OUT_DIR/timing_summary.rpt" \
                --out "$OUT_DIR/fpga_loopback_report.json"
        fi
        ;;

    ooc)
        RTL_DIR="$(cd "${1:?缺少 rtl_dir}" && pwd)"
        TOP_MOD="${2:?缺少 top_module}"
        OUT_DIR="${3:?缺少 out_dir}"
        CLK_NS="${4:-5.0}"
        CLK_PORT="${5:-clk}"
        JOBS="${6:-8}"
        mkdir -p "$OUT_DIR"
        OUT_DIR="$(cd "$OUT_DIR" && pwd)"

        echo "== 启动 Vivado ($VIVADO_MODE): KV260 OOC Synth ($TOP_MOD) -> $OUT_DIR =="
        run_vivado_batch "$HERE/tcl/ooc_synth_check.tcl" "$OUT_DIR" \
            "$(to_vivado_path "$RTL_DIR")" "$TOP_MOD" "$(to_vivado_path "$OUT_DIR")" "$CLK_NS" "$CLK_PORT" "$JOBS"

        python3 "$HERE/parse_vivado_reports.py" \
            --util "$OUT_DIR/utilization.rpt" \
            --timing "$OUT_DIR/timing_summary.rpt" \
            --out "$OUT_DIR/fpga_ooc_report.json"
        ;;

    msa2)
        RTL_DIR="$(cd "${1:?缺少 rtl_dir}" && pwd)"
        OUT_DIR="${2:?缺少 out_dir}"
        CLK_MHZ="${3:-100}"
        JOBS="${4:-8}"
        SKIP_IMPL="${5:-${SKIP_IMPL:-0}}"
        mkdir -p "$OUT_DIR"
        OUT_DIR="$(cd "$OUT_DIR" && pwd)"

        BOARD_DIR="${KV260_BOARD_FILES:-$HOME/fpga_env/board_files}"
        if [ "$VIVADO_MODE" = "windows_interop" ] && [ -z "${KV260_BOARD_FILES:-}" ]; then
            for _cand in /mnt/*/fpga_env/board_files; do
                if [ -d "$_cand" ]; then BOARD_DIR="$_cand"; break; fi
            done
        fi

        echo "== 启动 Vivado ($VIVADO_MODE): KV260 MSA2 Full Bitstream -> $OUT_DIR (clk=${CLK_MHZ}MHz, jobs=${JOBS}, skip_impl=${SKIP_IMPL}) =="
        run_vivado_batch "$HERE/tcl/build_msa2_kv260_bd.tcl" "$OUT_DIR" \
            "$(to_vivado_path "$RTL_DIR")" "$(to_vivado_path "$OUT_DIR")" "$(to_vivado_path "$BOARD_DIR")" "$CLK_MHZ" "$JOBS" "$SKIP_IMPL"

        if [ "$SKIP_IMPL" = "0" ] && [ -f "$OUT_DIR/utilization.rpt" ] && [ -f "$OUT_DIR/timing_summary.rpt" ]; then
            python3 "$HERE/parse_vivado_reports.py" \
                --util "$OUT_DIR/utilization.rpt" \
                --timing "$OUT_DIR/timing_summary.rpt" \
                --out "$OUT_DIR/fpga_msa2_report.json"
        fi
        ;;

    *)
        echo "未知子命令: $MODE（支持 loopback | ooc | msa2）" >&2
        exit 1
        ;;
esac

#!/usr/bin/env bash
# 在 Ubuntu (WSL2) 内以普通用户运行：校验 KV260 FPGA 环境配置状态
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

python3 "$ROOT/harness/fpga/check_fpga_env.py" "$@"
echo "== 09 完成 =="

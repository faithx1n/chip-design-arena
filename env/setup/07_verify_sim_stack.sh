#!/usr/bin/env bash
# 在 Ubuntu (WSL2) / Linux 内以普通用户运行：cocotb + Verilator 冒烟测试
# 源文件从仓库内模板复制到用户家目录，避免在跨文件系统挂载目录上编译
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${SRC:-$HERE/../sim_smoke}"
DST="${DST:-$HOME/sim_smoke}"

mkdir -p "$DST"
cp "$SRC/dut.v" "$SRC/test_dut.py" "$SRC/Makefile" "$DST"/
cd "$DST"
export PYTHONDONTWRITEBYTECODE=1
make

echo "== 07 完成 =="

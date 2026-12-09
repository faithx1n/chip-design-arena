#!/usr/bin/env bash
# 推送前检查：
#   1. 公开仓库不得跟踪任何隐藏评测资产或本地开发暂存目录；
#   2. 公开仓库不得跟踪 EDA 仿真 / 形式化 / PnR / Vivado 中间产物；
#   3. 公开仓库文本文件不得泄露开发者本机绝对路径或个人环境标识。
# 用法：bash harness/check_no_hidden.sh
set -euo pipefail

cd "$(dirname "$0")/.."

HIDDEN_PATTERNS=(
  '^dev/'
  '(^|/)devlog/'
  '^\.agents/'
  '^AGENTS\.md$'
  '^private/'
  '^archive/'
  '^tasks/[^/]+/heldout/'
  '^tasks/[^/]+/vip/'
  '^tasks/[^/]+/reference_rtl/'
  '^tasks/[^/]+/mutants/'
  '^tasks/[^/]+/grading/'
  '^archive/[^/]+/[^/]+/(heldout|vip|reference_rtl|mutants|grading)/'
  '^grader/'
)

ARTIFACT_PATTERNS=(
  '(^|/)sim_build/'
  '(^|/)obj_dir/'
  '(^|/)orfs_work/'
  '(^|/)__pycache__/'
  '(^|/)\.Xil/'
  '\.pyc$'
  '\.(vcd|fst|lxt|lxt2|ghw|vvp)$'
  '(^|/)coverage\.dat$'
  '\.(il|smt2|smtc|aig|yw|ywa|aim)$'
  '(^|/)status\.sqlite(-wal|-shm)?$'
  '\.(gds|odb|spef|def|sdf|rdb)$'
  '\.(dcp|bit|hwh|xsa|ltx|jou|str)$'
  '^results/.*/work/'
)

LOCAL_PATH_REGEX='(/mnt/[a-zA-Z]/workspace/|/mnt/[a-zA-Z]/fpga_env/|/home/(msa2|xxin0816)/|minimax_msa2|[A-Za-z]:[\\/]Users[\\/]|[A-Za-z]:[\\/]workspace[\\/]|xxin0816@)'

bad=0
while IFS= read -r f; do
  [ -e "$f" ] || continue
  for p in "${HIDDEN_PATTERNS[@]}"; do
    if [[ "$f" =~ $p ]]; then
      echo "隐藏资产被跟踪: $f"
      bad=1
    fi
  done
  for p in "${ARTIFACT_PATTERNS[@]}"; do
    if [[ "$f" =~ $p ]]; then
      echo "EDA 中间产物被跟踪: $f"
      bad=1
    fi
  done
done < <(git ls-files)

# 扫描已跟踪文本文件是否包含个人本机绝对路径（排除本检查脚本自身）
while IFS= read -r f; do
  [ "$f" = "harness/check_no_hidden.sh" ] && continue
  [ -f "$f" ] || continue
  case "$f" in
    *.md|*.py|*.sh|*.ps1|*.json|*.mk|*.sdc|*.tcl|*.xdc|*.sv|*.v|*.sby|*.txt|*.yml|*.yaml|*.eda|*/Makefile|Makefile)
      if grep -En "$LOCAL_PATH_REGEX" "$f" >/dev/null 2>&1; then
        echo "检测到本机绝对路径或个人标识泄漏: $f"
        grep -En "$LOCAL_PATH_REGEX" "$f" | head -n 3 | sed 's/^/  /'
        bad=1
      fi
      ;;
  esac
done < <(git ls-files)

if [ "$bad" -ne 0 ]; then
  echo "检查失败：公开仓库不应包含隐藏评测资产、EDA 中间产物或本机绝对路径" >&2
  exit 1
fi

echo "检查通过：没有跟踪任何隐藏评测资产、EDA 中间产物或本机绝对路径"

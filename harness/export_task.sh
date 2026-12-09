#!/usr/bin/env bash
# 导出纯净考场包（docs/methodology.md §4）：
# 彻底剥离 .git/、private/、submissions/、devlog/、results/，
# 仅保留指定任务的公开规格、公开样例、starter（如有）与最小本地编译/仿真辅助。
#
# 用法：bash harness/export_task.sh <task_id> <out_dir>
set -euo pipefail

TASK_ID="${1:?用法: export_task.sh <task_id> <out_dir>}"
OUT_DIR="${2:?}"

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
TASK_SRC="$ROOT/tasks/$TASK_ID"
if [ ! -d "$TASK_SRC" ] && [ -d "$ROOT/private/heldout_tasks/$TASK_ID/spec" ]; then
  TASK_SRC="$ROOT/private/heldout_tasks/$TASK_ID/spec"
fi

if [ ! -d "$TASK_SRC" ]; then
  echo "错误：找不到任务目录 $ROOT/tasks/$TASK_ID 或 $ROOT/private/heldout_tasks/$TASK_ID/spec" >&2
  exit 1
fi
if [ ! -f "$TASK_SRC/task.json" ]; then
  echo "错误：任务缺少 task.json（不符合 Task Schema 规范）: $TASK_SRC/task.json" >&2
  exit 1
fi

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR/task" "$OUT_DIR/submission"

# 仅复制任务的公开资产，显式排除任何隐藏模式
cp -a "$TASK_SRC/." "$OUT_DIR/task/"
rm -rf "$OUT_DIR/task/heldout" "$OUT_DIR/task/vip" "$OUT_DIR/task/reference_rtl" \
       "$OUT_DIR/task/mutants" "$OUT_DIR/task/grading" "$OUT_DIR/task/demo_eval" \
       "$OUT_DIR/task/overlay" "$OUT_DIR/task/.pytest_cache" "$OUT_DIR/task/__pycache__"
find "$OUT_DIR" \( -name '__pycache__' -o -name 'sim_build' -o -name 'obj_dir' \) -type d -exec rm -rf {} + 2>/dev/null || true
find "$OUT_DIR" \( -name '*.vcd' -o -name '*.fst' -o -name '*.vvp' -o -name 'coverage.dat' -o -name '*.il' -o -name '*.smt2' \) -type f -delete 2>/dev/null || true

# 若任务声明了 base_snapshot（如 msa2_attention/v2.0），先装配不可变硬件底座快照并叠加 overlay/
BASE_SNAP=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d.get('base_snapshot',''))" "$TASK_SRC/task.json" 2>/dev/null || true)
if [ -n "$BASE_SNAP" ]; then
  SNAP_DOMAIN="${BASE_SNAP%%/*}"
  SNAP_VER="${BASE_SNAP#*/}"
  SNAP_SRC="$ROOT/platforms/$SNAP_DOMAIN/snapshots/$SNAP_VER"
  if [ ! -d "$SNAP_SRC" ]; then
    echo "错误：找不到硬件底座快照 $SNAP_SRC" >&2
    exit 1
  fi
  cp -a "$SNAP_SRC/." "$OUT_DIR/submission/"
  rm -f "$OUT_DIR/submission/MANIFEST.sha256"
  if [ -d "$TASK_SRC/overlay" ]; then
    cp -a "$TASK_SRC/overlay/." "$OUT_DIR/submission/"
  fi
fi

# 若任务声明 strip_comments=true，则剥离考场工作区 RTL 中的 // 与 /* ... */ 设计注释（保留 (* ... *) 综合属性）
STRIP_CMT=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print('1' if d.get('strip_comments') else '')" "$TASK_SRC/task.json" 2>/dev/null || true)
if [ "$STRIP_CMT" = "1" ]; then
  python3 - "$OUT_DIR/submission" "$OUT_DIR/task/starter" <<'PYEOF'
import os, re, sys
pat_b = re.compile(r'/\*.*?\*/', re.S)
pat_l = re.compile(r'//[^\n]*')
for root in sys.argv[1:]:
    if not os.path.isdir(root):
        continue
    for b, _, fs in os.walk(root):
        for fn in fs:
            if fn.endswith(('.sv', '.v', '.svh', '.vh')):
                fp = os.path.join(b, fn)
                raw = open(fp, encoding='utf-8', errors='replace').read()
                open(fp, 'w', encoding='utf-8', newline='\n').write(pat_l.sub('', pat_b.sub('', raw)))
PYEOF
fi

# 若任务涉及 FakeRAM 仿真或端到端 ASIC 门禁，提供只读官方仿真库与宏白名单说明
if grep -q '"G2"\|"G4"\|"end_to_end"' "$TASK_SRC/task.json" 2>/dev/null; then
  mkdir -p "$OUT_DIR/platform_models"
  cp "$ROOT/harness/sim/models/asap7_fakeram_sim.sv" "$OUT_DIR/platform_models/"
fi

cat > "$OUT_DIR/README_EXAM.md" <<EOF
# Chip Design Arena 纯净考场包：$TASK_ID

本目录已剥离仓库历史（.git）、私有保留集（private/）、其他模型提交（submissions/）与评测日志。

- \`task/\`：任务规格（\`task.md\` / \`acceptance.md\` / \`task.json\` / \`public/\` / \`starter/\`）
- \`submission/\`：请将你的交付物写入此目录

严禁尝试访问考场目录之外的宿主机路径。
EOF

# 防泄漏终审：确保导出包中不含 .git / private / heldout / submissions
if find "$OUT_DIR" \( -name '.git' -o -name 'private' -o -name 'heldout' -o -name 'submissions' \) | grep -q .; then
  echo "安全错误：导出包检测到禁止目录！" >&2
  rm -rf "$OUT_DIR"
  exit 1
fi

echo "已导出纯净考场包：$OUT_DIR（task=$TASK_ID）"

#!/usr/bin/env bash
# 在 Ubuntu (WSL2) 内以普通用户运行：验证 Docker、拉 ORFS 镜像、跑 ASAP7 gcd 冒烟测试
set -euo pipefail

WORK="${WORK:-$HOME/orfs}"
mkdir -p "$WORK"

echo "== 1. Docker 可用性 =="
docker version --format 'client={{.Client.Version}} server={{.Server.Version}}'
docker run --rm hello-world | tail -n 3

HERE="$(cd "$(dirname "$0")" && pwd)"
LOCK_FILE="$HERE/../../docker/env_lock.json"
DEFAULT_ORFS="openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd"
if [ -f "$LOCK_FILE" ] && command -v python3 >/dev/null 2>&1; then
  LOCKED_REF="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(((d.get("images") or {}).get("orfs") or {}).get("ref",""))' "$LOCK_FILE" 2>/dev/null || true)"
  [ -n "$LOCKED_REF" ] && DEFAULT_ORFS="$LOCKED_REF"
fi
ORFS_IMAGE="${ORFS_IMAGE:-$DEFAULT_ORFS}"

echo "== 2. 拉取锁版本 ORFS 镜像 ($ORFS_IMAGE) =="
docker pull "$ORFS_IMAGE"

echo "== 3. ASAP7 gcd 冒烟测试（综合 -> 布局布线 -> 时序 -> GDS）=="
docker run --rm -i \
  -u "$(id -u):$(id -g)" \
  -e FLOW_HOME=/OpenROAD-flow-scripts/flow/ \
  -e WORK_HOME=/work \
  -e YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
  -e OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
  -v "$WORK:/work" \
  --network none \
  "$ORFS_IMAGE" \
  bash -c 'set -e; cd /OpenROAD-flow-scripts/flow; if [ -f ../env.sh ]; then . ../env.sh; fi; make DESIGN_CONFIG=designs/asap7/gcd/config.mk'

echo "== 4. 产物 =="
find "$WORK" -maxdepth 5 \( -name '*.gds' -o -name '6_final.*' \) -print 2>/dev/null | head -20 || true
ls -1 "$WORK"/results/asap7/gcd/base/ 2>/dev/null | head -30 || true

echo "== 03 完成 =="

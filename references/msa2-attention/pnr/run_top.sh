#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
RTL_DIR="$(cd "$HERE/../rtl" && pwd)"
OUT_DIR="${1:-/tmp/msa2_orfs_hier}"
CLK_PS="${CLK_PS:-2000}"
PNR_CORES="${PNR_CORES:-4}"
ORFS_IMAGE="openroad/orfs@sha256:355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd"

mkdir -p "$OUT_DIR"

docker run --rm --network none -u "$(id -u):$(id -g)" \
  -e FLOW_HOME=/OpenROAD-flow-scripts/flow/ \
  -e WORK_HOME=/work \
  -e "CLK_PS=$CLK_PS" \
  -e "NUM_CORES=$PNR_CORES" \
  -v "$RTL_DIR:/rtl:ro" \
  -v "$HERE:/design:ro" \
  -v "$OUT_DIR:/work" \
  "$ORFS_IMAGE" \
  bash -c 'set -e; cd /OpenROAD-flow-scripts/flow; if [ -f ../env.sh ]; then . ../env.sh; fi; make DESIGN_CONFIG=/design/config.mk /work/logs/asap7/msa2_attention/base/6_report.log elapsed'

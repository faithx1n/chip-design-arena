#!/usr/bin/env bash
# 一键部署 Bitstream (.bit/.hwh) 与 PYNQ 验证脚本至 KV260 开发板
#
# 用法：
#   bash harness/fpga/deploy_to_kv260.sh <board_ip> <deploy_dir_with_bit_hwh> [user=ubuntu] [remote_dir=~/chip_eval_fpga]
set -euo pipefail

BOARD_IP="${1:?用法: deploy_to_kv260.sh <board_ip> <deploy_dir> [user=ubuntu] [remote_dir=~/chip_eval_fpga]}"
DEPLOY_DIR="$(cd "${2:?缺少 deploy_dir（包含 .bit 与 .hwh）}" && pwd)"
BOARD_USER="${3:-ubuntu}"
REMOTE_DIR="${4:-~/chip_eval_fpga}"

HERE="$(cd "$(dirname "$0")" && pwd)"

if ! ls "$DEPLOY_DIR"/*.bit >/dev/null 2>&1 || ! ls "$DEPLOY_DIR"/*.hwh >/dev/null 2>&1; then
    echo "错误：$DEPLOY_DIR 中必须同时包含配对的 *.bit 与 *.hwh 文件" >&2
    exit 1
fi

echo "== [1/3] 在 KV260 (${BOARD_USER}@${BOARD_IP}) 创建目标目录 $REMOTE_DIR =="
ssh "${BOARD_USER}@${BOARD_IP}" "mkdir -p ${REMOTE_DIR}/bitstreams ${REMOTE_DIR}/pynq"

echo "== [2/3] 同步 .bit / .hwh 至 KV260 =="
scp "$DEPLOY_DIR"/*.bit "$DEPLOY_DIR"/*.hwh "${BOARD_USER}@${BOARD_IP}:${REMOTE_DIR}/bitstreams/"

echo "== [3/3] 同步 PYNQ 验证脚本至 KV260 =="
scp "$HERE/pynq/"*.py "${BOARD_USER}@${BOARD_IP}:${REMOTE_DIR}/pynq/"

echo "== 部署完成！在 KV260 上运行全项硬件体检与 Day-1 环回测试示例： =="
echo "  ssh ${BOARD_USER}@${BOARD_IP} 'source /etc/profile.d/pynq_venv.sh && cd ${REMOTE_DIR} && sudo -E /usr/local/share/pynq-venv/bin/python3 pynq/board_health_check.py --bit bitstreams/kv260_dma_loopback.bit --dma-rounds 50 --out health_full.json'"
echo "  ssh ${BOARD_USER}@${BOARD_IP} 'source /etc/profile.d/pynq_venv.sh && cd ${REMOTE_DIR} && sudo -E /usr/local/share/pynq-venv/bin/python3 pynq/test_dma_loopback.py --bit bitstreams/kv260_dma_loopback.bit --out loopback_result.json'"

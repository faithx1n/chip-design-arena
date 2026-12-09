#!/usr/bin/env bash
# 在 Ubuntu (WSL2) 内以 root 运行：安装 RTL 仿真栈（Python + cocotb + Verilator）
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

VERILATOR_VERSION="${VERILATOR_VERSION:-5.042}"
VERILATOR_URL="https://github.com/verilator/verilator/archive/refs/tags/v${VERILATOR_VERSION}.tar.gz"
BUILD_DIR="${BUILD_DIR:-/opt/verilator-build}"

echo "== 1. apt 安装 python3 与编译工具链 =="
apt-get update -y
apt-get install -y python3 python3-pip python3-venv python3-numpy \
  build-essential perl help2man autoconf flex bison libfl-dev zlib1g-dev ccache \
  ca-certificates curl

echo "== 2. pip 安装锁版本 Python 评测依赖 =="
HERE="$(cd "$(dirname "$0")" && pwd)"
REQ_LOCK="$HERE/../../docker/requirements-eval.lock"
# Ubuntu 24.04 启用 PEP 668，系统级 pip 安装需要 --break-system-packages
if [ -f "$REQ_LOCK" ]; then
  python3 -m pip install --break-system-packages -r "$REQ_LOCK"
else
  python3 -m pip install --break-system-packages cocotb==2.1.0 numpy==1.26.4 pytest==9.2.0 PyYAML==6.0.1
fi

echo "== 3. 源码编译 Verilator ${VERILATOR_VERSION} =="
# Ubuntu 24.04 自带 5.020，cocotb 2.x 要求 >= 5.036
cur=$(verilator --version 2>/dev/null | awk '{print $2}' | head -1 || true)
if [ -n "$cur" ] && [ "$(printf '%s\n5.036\n' "$cur" | sort -V | head -1)" = "5.036" ]; then
  echo "  已有 Verilator $cur，跳过编译"
else
  mkdir -p "$BUILD_DIR"
  TARBALL="$BUILD_DIR/verilator-${VERILATOR_VERSION}.tar.gz"
  curl -fsSL --retry 3 -m 600 -o "$TARBALL" "$VERILATOR_URL"
  tar -xzf "$TARBALL" -C "$BUILD_DIR"
  cd "$BUILD_DIR/verilator-${VERILATOR_VERSION}"
  autoconf
  ./configure --prefix=/usr/local
  make -j"$(nproc)"
  make install
  cd /
fi

echo "== 4. 版本确认 =="
python3 --version
python3 -m pip --version
verilator --version
cocotb-config --version
python3 -c "import numpy; print('numpy', numpy.__version__)"

echo "== 06 完成 =="

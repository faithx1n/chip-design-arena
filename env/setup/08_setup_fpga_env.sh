#!/usr/bin/env bash
# 在 Ubuntu (WSL2) 内以普通用户运行：预先准备 KV260 FPGA 开发与评测辅助环境（不依赖业务 RTL）
# 完成项：
#   1. 从官方 Xilinx/XilinxBoardStore 稀疏拉取 Kria KV260 / K26 Board Files
#   2. 同步一份到 WSL ($HOME/fpga_env) 与 Windows 侧可选目录（供 Windows 版 Vivado 直接读取）
#   3. 生成 Vivado_init.tcl（自动挂载 KV260 board repo）与工作目录骨架
set -euo pipefail

FPGA_ENV_DIR="${FPGA_ENV_DIR:-$HOME/fpga_env}"
BOARD_STORE_DIR="$FPGA_ENV_DIR/XilinxBoardStore"
BOARD_FILES_DIR="$FPGA_ENV_DIR/board_files"
BOARD_STORE_BRANCH="${BOARD_STORE_BRANCH:-2024.2}"
BOARD_STORE_URL="${BOARD_STORE_URL:-https://github.com/Xilinx/XilinxBoardStore.git}"
WIN_BOARD_MIRROR="${WIN_BOARD_MIRROR:-}"

mkdir -p "$FPGA_ENV_DIR" "$BOARD_FILES_DIR" "$FPGA_ENV_DIR/builds" "$FPGA_ENV_DIR/bitstreams"

echo "== [1/3] 稀疏拉取官方 XilinxBoardStore (branch=${BOARD_STORE_BRANCH}) =="
if [ -d "$BOARD_STORE_DIR/.git" ]; then
    echo "  已存在仓库，执行增量更新: $BOARD_STORE_DIR"
    git -C "$BOARD_STORE_DIR" fetch --depth 1 origin "$BOARD_STORE_BRANCH"
    git -C "$BOARD_STORE_DIR" sparse-checkout set \
        boards/Xilinx/kv260_som \
        boards/Xilinx/kv260_carrier \
        boards/Xilinx/k26c \
        boards/Xilinx/k26i
    git -C "$BOARD_STORE_DIR" checkout -q FETCH_HEAD
else
    rm -rf "$BOARD_STORE_DIR"
    git clone --filter=blob:none --no-checkout --depth 1 --branch "$BOARD_STORE_BRANCH" \
        "$BOARD_STORE_URL" "$BOARD_STORE_DIR"
    git -C "$BOARD_STORE_DIR" sparse-checkout set \
        boards/Xilinx/kv260_som \
        boards/Xilinx/kv260_carrier \
        boards/Xilinx/k26c \
        boards/Xilinx/k26i
    git -C "$BOARD_STORE_DIR" checkout -q
fi

echo "== [2/3] 整理 KV260 / K26 Board Files =="
rm -rf "$BOARD_FILES_DIR"/*
for b in kv260_som kv260_carrier k26c k26i; do
    cp -a "$BOARD_STORE_DIR/boards/Xilinx/$b" "$BOARD_FILES_DIR/$b"
done

# 若显式指定了 WIN_BOARD_MIRROR（如 Windows 版 Vivado 需读取 Windows 挂载盘路径），额外同步一份轻量镜像（~2 MB）
if [ -n "$WIN_BOARD_MIRROR" ]; then
    mkdir -p "$WIN_BOARD_MIRROR"
    rm -rf "$WIN_BOARD_MIRROR"/*
    cp -a "$BOARD_FILES_DIR/." "$WIN_BOARD_MIRROR/"
    echo "  已同步 Windows 侧镜像: $WIN_BOARD_MIRROR"
fi

echo "== [3/3] 生成 Vivado_init.tcl 与环境清单 =="
cat > "$FPGA_ENV_DIR/Vivado_init.tcl" <<EOF
# 自动将本地 KV260 / K26 Board Files 加入 Vivado board.repoPaths
set _kv260_repo "$BOARD_FILES_DIR"
if {[file isdirectory \$_kv260_repo]} {
    set _cur [get_param board.repoPaths]
    if {[lsearch -exact \$_cur \$_kv260_repo] < 0} {
        lappend _cur \$_kv260_repo
        set_param board.repoPaths \$_cur
    }
}
EOF

# 若用户安装了 Linux 版 Vivado，写入 ~/.Xilinx/Vivado/Vivado_init.tcl
mkdir -p "$HOME/.Xilinx/Vivado"
cp -f "$FPGA_ENV_DIR/Vivado_init.tcl" "$HOME/.Xilinx/Vivado/Vivado_init.tcl"

# 若处于 WSL 环境且 Windows 侧镜像存在，同步写入 Windows %APPDATA%\Xilinx\Vivado\Vivado_init.tcl
CMD_EXE="$(command -v cmd.exe 2>/dev/null || echo /mnt/c/Windows/System32/cmd.exe)"
if [ -x "$CMD_EXE" ] && command -v wslpath >/dev/null 2>&1 && [ -d "$WIN_BOARD_MIRROR" ]; then
    WIN_APPDATA="$(cd /mnt/c && "$CMD_EXE" /c echo %APPDATA% 2>/dev/null | tr -d '\r\n')"
    if [ -n "$WIN_APPDATA" ] && [[ "$WIN_APPDATA" != *"%"* ]]; then
        WSL_APPDATA="$(wslpath -u "$WIN_APPDATA")"
        WIN_BOARD_TCL_PATH="$(wslpath -w "$WIN_BOARD_MIRROR" | sed 's|\\|/|g')"
        mkdir -p "$WSL_APPDATA/Xilinx/Vivado"
        cat > "$WSL_APPDATA/Xilinx/Vivado/Vivado_init.tcl" <<EOF
# 自动将 Windows 侧 KV260 / K26 Board Files 加入 Vivado board.repoPaths
set _kv260_repo "$WIN_BOARD_TCL_PATH"
if {[file isdirectory \$_kv260_repo]} {
    set _cur [get_param board.repoPaths]
    if {[lsearch -exact \$_cur \$_kv260_repo] < 0} {
        lappend _cur \$_kv260_repo
        set_param board.repoPaths \$_cur
    }
}
EOF
        echo "  已写入 Windows Vivado_init.tcl: $WSL_APPDATA/Xilinx/Vivado/Vivado_init.tcl"
    fi
fi

cat > "$FPGA_ENV_DIR/env_summary.txt" <<EOF
FPGA_ENV_DIR=$FPGA_ENV_DIR
BOARD_STORE_BRANCH=$BOARD_STORE_BRANCH
BOARD_FILES_WSL=$BOARD_FILES_DIR
BOARD_FILES_WIN=$WIN_BOARD_MIRROR
KV260_PART=xck26-sfvc784-2LV-c
KV260_BOARD_PART=xilinx.com:kv260_som:part0:1.4
EOF

echo "== 08 完成：KV260 Board Files 与 Vivado 初始化配置已就绪 =="
echo "  WSL 路径 : $BOARD_FILES_DIR"
echo "  Win 镜像 : $WIN_BOARD_MIRROR"
echo "  Vivado Init: $HOME/.Xilinx/Vivado/Vivado_init.tcl"

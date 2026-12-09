#!/usr/bin/env python3
"""KV260 FPGA 工具链与上板环境自检脚本（与具体业务 RTL 解耦）。

支持同时检测：
  1. WSL / Linux 原生 Vivado 与 Windows 侧 Vivado（通过 /mnt/{c,d}/... 互操作）
  2. 官方 Kria KV260 / K26 Board Files 完整性与器件号（xck26-sfvc784-2LV-c）
  3. 磁盘空间裕量（推荐 >= 80 GB 供 Vivado 安装与工程缓存）
  4. 主机侧传输与脚本依赖（ssh / scp / rsync / python3 / numpy）
  5. 可选：KV260 真机 SSH / PYNQ 连通性检查（--board-ip）

用法：
    python3 harness/fpga/check_fpga_env.py
    python3 harness/fpga/check_fpga_env.py --require-vivado
    python3 harness/fpga/check_fpga_env.py --board-ip 192.168.137.10 --json /tmp/fpga_env.json
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

KV260_PART = "xck26-sfvc784-2LV-c"
KV260_BOARD_PART = "xilinx.com:kv260_som:part0:1.4"

# KV260 (XCK26) 官方硬资源上限（用于后续 OOC 综合资源预算校核）
KV260_LIMITS = {
    "lut": 117120,
    "ff": 234240,
    "bram36": 144,
    "uram288": 64,
    "dsp48e2": 1248,
}


def _find_vivado_candidates() -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(path_str: str, mode: str) -> None:
        if not path_str:
            return
        p = os.path.abspath(path_str)
        if os.path.isfile(p) and p not in seen:
            seen.add(p)
            found.append({"path": p, "mode": mode})

    env_bin = os.environ.get("VIVADO_BIN", "").strip()
    if env_bin:
        mode = "windows_interop" if env_bin.lower().endswith((".bat", ".exe")) else "linux_native"
        _add(env_bin, mode)

    which_vivado = shutil.which("vivado")
    if which_vivado:
        _add(which_vivado, "linux_native")

    linux_globs = [
        "/tools/Xilinx/Vivado/*/bin/vivado",
        "/opt/Xilinx/Vivado/*/bin/vivado",
        "/opt/AMD/Vivado/*/bin/vivado",
        "/tools/AMD/*/Vivado/bin/vivado",
        "/opt/AMD/*/Vivado/bin/vivado",
        os.path.expanduser("~/Xilinx/Vivado/*/bin/vivado"),
    ]
    for pat in linux_globs:
        for match in sorted(glob.glob(pat), reverse=True):
            _add(match, "linux_native")

    win_globs = [
        "/mnt/c/Xilinx/Vivado/*/bin/vivado.bat",
        "/mnt/d/Xilinx/Vivado/*/bin/vivado.bat",
        "/mnt/e/Xilinx/Vivado/*/bin/vivado.bat",
        "/mnt/c/AMD/*/Vivado/bin/vivado.bat",
        "/mnt/d/AMD/*/Vivado/bin/vivado.bat",
        "/mnt/c/Xilinx/*/Vivado/bin/vivado.bat",
        "/mnt/d/Xilinx/*/Vivado/bin/vivado.bat",
    ]
    for pat in win_globs:
        for match in sorted(glob.glob(pat), reverse=True):
            _add(match, "windows_interop")

    return found


def _find_cmd_exe() -> str | None:
    p = shutil.which("cmd.exe")
    if p:
        return p
    fallback = "/mnt/c/Windows/System32/cmd.exe"
    return fallback if os.path.isfile(fallback) else None


def _probe_vivado_version(vivado_entry: dict[str, str]) -> str | None:
    path = vivado_entry["path"]
    mode = vivado_entry["mode"]
    try:
        if mode == "windows_interop":
            cmd_exe = _find_cmd_exe()
            if not cmd_exe:
                return None
            win_path = subprocess.check_output(["wslpath", "-w", path], text=True).strip()
            cmd = [cmd_exe, "/c", win_path, "-version"]
            cwd = "/mnt/d" if os.path.isdir("/mnt/d") else "/mnt/c"
        else:
            cmd = [path, "-version"]
            cwd = None
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=30,
            cwd=cwd,
        )
        out = proc.stdout or ""
        for line in out.splitlines():
            if "vivado" in line.lower():
                return line.strip()
        return out.strip().splitlines()[0] if out.strip() else None
    except Exception:
        return None


def _detect_win_vivado_init() -> Path | None:
    cmd_exe = _find_cmd_exe()
    if not cmd_exe or not shutil.which("wslpath"):
        return None
    try:
        appdata_win = subprocess.check_output(
            [cmd_exe, "/c", "echo", "%APPDATA%"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
            cwd="/mnt/c" if os.path.isdir("/mnt/c") else None,
        ).strip()
        if appdata_win and "%" not in appdata_win:
            appdata_wsl = subprocess.check_output(["wslpath", "-u", appdata_win], text=True).strip()
            return Path(appdata_wsl) / "Xilinx" / "Vivado" / "Vivado_init.tcl"
    except Exception:
        return None
    return None


def _check_board_files(board_dir: Path) -> dict[str, Any]:
    som_xml = board_dir / "kv260_som" / "1.4" / "board.xml"
    present_boards = [
        name for name in ("kv260_som", "kv260_carrier", "k26c", "k26i")
        if (board_dir / name).is_dir()
    ]
    part_ok = False
    if som_xml.is_file():
        text = som_xml.read_text(encoding="utf-8", errors="ignore")
        part_ok = KV260_PART in text

    return {
        "dir": str(board_dir),
        "exists": board_dir.is_dir(),
        "boards_found": present_boards,
        "kv260_som_1_4_xml": str(som_xml),
        "part_verified": part_ok,
        "ok": board_dir.is_dir() and "kv260_som" in present_boards and part_ok,
    }


def _check_disks() -> list[dict[str, Any]]:
    mounts = ["/", "/mnt/c", "/mnt/d"]
    res: list[dict[str, Any]] = []
    for m in mounts:
        if os.path.isdir(m):
            usage = shutil.disk_usage(m)
            free_gb = round(usage.free / (1024 ** 3), 1)
            total_gb = round(usage.total / (1024 ** 3), 1)
            res.append({
                "mount": m,
                "free_gb": free_gb,
                "total_gb": total_gb,
                "enough_for_vivado": free_gb >= 80.0,
            })
    return res


def _check_host_tools() -> dict[str, Any]:
    tools = {name: shutil.which(name) for name in ("git", "ssh", "scp", "rsync", "python3")}
    py_mods: dict[str, str | None] = {}
    for mod in ("numpy", "yaml"):
        try:
            m = __import__(mod)
            py_mods[mod] = getattr(m, "__version__", "installed")
        except ImportError:
            py_mods[mod] = None
    return {"cli": tools, "python_modules": py_mods}


def _check_board_connectivity(ip: str, port: int = 22, timeout: float = 3.0) -> dict[str, Any]:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return {"ip": ip, "port": port, "reachable": True, "error": None}
    except OSError as exc:
        return {"ip": ip, "port": port, "reachable": False, "error": str(exc)}


def main() -> int:
    ap = argparse.ArgumentParser(description="KV260 FPGA 环境自检（与业务 RTL 解耦）")
    ap.add_argument(
        "--board-dir",
        default=os.environ.get("KV260_BOARD_FILES", os.path.expanduser("~/fpga_env/board_files")),
        help="KV260 Board Files 目录（默认 ~/fpga_env/board_files）",
    )
    ap.add_argument("--board-ip", default="", help="可选：KV260 开发板 IP（检测 SSH 端口连通性）")
    ap.add_argument("--require-vivado", action="store_true", help="若未检测到 Vivado 则返回非零退出码")
    ap.add_argument("--json", dest="json_out", default="", help="将结构化自检报告写入 JSON 文件")
    args = ap.parse_args()

    vivado_candidates = _find_vivado_candidates()
    vivado_primary = vivado_candidates[0] if vivado_candidates else None
    vivado_version = _probe_vivado_version(vivado_primary) if vivado_primary else None

    board_info = _check_board_files(Path(args.board_dir))
    win_mirror_env = os.environ.get("WIN_BOARD_MIRROR", "").strip()
    win_mirror_info = (
        _check_board_files(Path(win_mirror_env))
        if win_mirror_env
        else {"path": None, "exists": False, "ok": False, "present": [], "missing": []}
    )
    disks = _check_disks()
    host_tools = _check_host_tools()
    board_net = _check_board_connectivity(args.board_ip) if args.board_ip else None

    vivado_init = Path(os.path.expanduser("~/.Xilinx/Vivado/Vivado_init.tcl"))
    init_ok = vivado_init.is_file()
    win_vivado_init = _detect_win_vivado_init()
    win_init_ok = bool(win_vivado_init and win_vivado_init.is_file())

    report: dict[str, Any] = {
        "target_device": KV260_PART,
        "target_board_part": KV260_BOARD_PART,
        "kv260_limits": KV260_LIMITS,
        "vivado": {
            "installed": vivado_primary is not None,
            "primary": vivado_primary,
            "version": vivado_version,
            "all_candidates": vivado_candidates,
        },
        "board_files_wsl": board_info,
        "board_files_win_mirror": win_mirror_info,
        "vivado_init_tcl": {"path": str(vivado_init), "exists": init_ok},
        "win_vivado_init_tcl": {"path": str(win_vivado_init) if win_vivado_init else None, "exists": win_init_ok},
        "disks": disks,
        "host_tools": host_tools,
        "board_network": board_net,
        "pre_arrival_ready": bool(
            board_info["ok"]
            and init_ok
            and all(host_tools["cli"].get(k) for k in ("git", "ssh", "scp", "python3"))
            and host_tools["python_modules"].get("numpy") is not None
        ),
        "bitstream_build_ready": bool(vivado_primary is not None and board_info["ok"]),
    }

    print(f"=== KV260 FPGA 环境自检 ({KV260_PART} / {KV260_BOARD_PART}) ===")
    if vivado_primary:
        print(f"  [OK]   Vivado          : {vivado_primary['path']} ({vivado_primary['mode']})")
        if vivado_version:
            print(f"         Version         : {vivado_version}")
    else:
        print("  [WAIT] Vivado          : 未检测到（请按 harness/fpga/README.md 安装 Vivado Standard + Zynq UltraScale+ MPSoC）")

    bf_tag = "[OK]  " if board_info["ok"] else "[MISS]"
    print(f"  {bf_tag} KV260 BoardFiles: {board_info['dir']} (boards={board_info['boards_found']}, part_ok={board_info['part_verified']})")
    if win_mirror_info["exists"]:
        wm_tag = "[OK]  " if win_mirror_info["ok"] else "[WARN]"
        print(f"  {wm_tag} Win BoardMirror : {win_mirror_info['dir']} (part_ok={win_mirror_info['part_verified']})")

    init_tag = "[OK]  " if init_ok else "[MISS]"
    print(f"  {init_tag} Vivado_init.tcl : {vivado_init}")
    if win_vivado_init is not None:
        winit_tag = "[OK]  " if win_init_ok else "[WARN]"
        print(f"  {winit_tag} Win Vivado_init : {win_vivado_init}")

    for d in disks:
        d_tag = "[OK]  " if d["enough_for_vivado"] else "[WARN]"
        print(f"  {d_tag} Disk {d['mount']:6s}     : 可用 {d['free_gb']} GB / 总计 {d['total_gb']} GB")

    missing_cli = [k for k, v in host_tools["cli"].items() if not v]
    cli_tag = "[OK]  " if not missing_cli else "[WARN]"
    print(f"  {cli_tag} Host CLI/Python : missing={missing_cli}, numpy={host_tools['python_modules'].get('numpy')}")

    if board_net is not None:
        net_tag = "[OK]  " if board_net["reachable"] else "[FAIL]"
        print(f"  {net_tag} KV260 SSH       : {board_net['ip']}:{board_net['port']} reachable={board_net['reachable']}")

    print("---")
    print(f"  板前辅助环境就绪 (pre_arrival_ready)  : {report['pre_arrival_ready']}")
    print(f"  Bitstream 编译就绪 (bitstream_ready)  : {report['bitstream_build_ready']}")

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"  已写入报告: {out_p}")

    if not report["pre_arrival_ready"]:
        return 1
    if args.require_vivado and not report["bitstream_build_ready"]:
        return 2
    if board_net is not None and not board_net["reachable"]:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

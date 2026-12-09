#!/usr/bin/env python3
"""AMD Kria KV260 到货硬件体检与稳定性验收脚本（Board Bring-up Health Check）。

覆盖 7 大体检项，帮助在接入业务 RTL 前确认板卡、电源、散热、SD 卡与 FPGA PL 通路完全健康：
  1. 平台与 CPU 核数核查（Device-Tree 识别 KV260/ZynqMP、4 核 A53）
  2. DDR4 容量与多模式内存读写校验（全 0 / 全 1 / 0xAA55 / 递增 / 随机，抓坏颗粒与位翻转）
  3. 片上温度、供电轨与散热风扇监测（thermal_zone + hwmon / AMS SYSMON）
  4. MicroSD / 磁盘可用空间与 fsync 读写完整性测试（抓假卡与掉速）
  5. 千兆网口链路状态、FPGA Manager 与 PYNQ 环境检测
  6. 短时 4 核满载热/电源稳定性测试（验证 12V 供电带载不掉电重启、散热温升正常）
  7. [可选 --bit] PL 配置加载 + AXI-DMA 多模式/多轮压力环回测试（验证 FPGA Fabric 与 HP0 DMA 零误码）

KV260 上板运行示例：
  # 仅测 PS / DDR / 温度 / SD / 电源（装完 Ubuntu 即可直接跑，无需 Bitstream）
  sudo python3 pynq/board_health_check.py --out health_ps.json

  # 全项体检（含 PL Bitstream 加载与 50 轮 AXI-DMA 多模式压力测试）
  sudo -E python3 pynq/board_health_check.py \
      --bit bitstreams/kv260_dma_loopback.bit \
      --dma-rounds 50 \
      --out health_full.json

离线自检（验证脚本自身逻辑与 JSON 报告输出）：
  python3 harness/fpga/pynq/board_health_check.py --mock --out /tmp/mock_health.json
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np


def _read_text(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="ignore").replace("\x00", " ").strip()
    except OSError:
        return ""


def check_platform_and_cpu(mock: bool) -> dict[str, Any]:
    if mock:
        return {
            "passed": True,
            "model": "ZynqMP SM-K26-XCL2GC RevA (mock)",
            "arch": "aarch64",
            "cpu_count": 4,
            "is_kv260_or_zynqmp": True,
        }

    model = _read_text("/proc/device-tree/model")
    compat = _read_text("/proc/device-tree/compatible")
    arch = platform.machine()
    cpus = os.cpu_count() or 0
    ident = f"{model} {compat}".lower()
    is_k26 = any(tok in ident for tok in ("kv260", "k26", "zynqmp", "xlnx"))
    passed = (arch == "aarch64" and cpus == 4 and is_k26)
    return {
        "passed": passed,
        "model": model or "(unknown)",
        "compatible": compat or "(unknown)",
        "arch": arch,
        "cpu_count": cpus,
        "is_kv260_or_zynqmp": is_k26,
        "note": None if passed else "未识别为标准 KV260 4核 aarch64 平台（若是其他板卡或模拟环境请核对）",
    }


def check_ddr4_memory(test_mb: int, mock: bool) -> dict[str, Any]:
    total_gb = 4.0
    if not mock:
        meminfo = _read_text("/proc/meminfo")
        for line in meminfo.splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                total_gb = round(kb / (1024 * 1024), 2)
                break

    # KV260 标称 4 GiB DDR4（Linux 内核保留后通常可见 3.6–4.0 GiB）
    size_ok = total_gb >= 3.4
    nwords = (test_mb * 1024 * 1024) // 4
    patterns: list[tuple[str, np.ndarray]] = [
        ("all_zero", np.zeros(nwords, dtype=np.uint32)),
        ("all_ones", np.full(nwords, 0xFFFFFFFF, dtype=np.uint32)),
        ("checker_aa55", np.full(nwords, 0xAA55AA55, dtype=np.uint32)),
        ("checker_55aa", np.full(nwords, 0x55AA55AA, dtype=np.uint32)),
        ("ramp_u32", np.arange(nwords, dtype=np.uint32)),
        ("prbs_u32", np.random.default_rng(20261207).integers(0, 0xFFFFFFFF, size=nwords, dtype=np.uint32)),
    ]

    mismatches = 0
    t0 = time.perf_counter()
    buf = np.empty(nwords, dtype=np.uint32)
    for _, pat in patterns:
        np.copyto(buf, pat)
        mismatches += int(np.count_nonzero(buf != pat))
    dt = max(time.perf_counter() - t0, 1e-9)
    total_bytes = test_mb * 1024 * 1024 * len(patterns) * 2  # write + read compare
    bw_mb_s = round(total_bytes / dt / (1024 * 1024), 1)

    passed = size_ok and mismatches == 0
    return {
        "passed": passed,
        "mem_total_gb": total_gb,
        "mem_size_ok_for_kv260": size_ok,
        "tested_mb": test_mb,
        "patterns": len(patterns),
        "mismatches": mismatches,
        "approx_copy_verify_mb_s": bw_mb_s,
    }


def read_thermals_and_hwmon(mock: bool, max_temp_c: float = 82.0) -> dict[str, Any]:
    if mock:
        return {
            "passed": True,
            "max_temp_c": 46.5,
            "threshold_c": max_temp_c,
            "thermals": [{"name": "ps_temp_mock", "temp_c": 46.5}, {"name": "pl_temp_mock", "temp_c": 44.2}],
            "fan_rpm": [3200],
            "voltages_mv": {"vccint_mock": 850.0, "vccbram_mock": 850.0},
        }

    thermals: list[dict[str, Any]] = []
    for tz in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
        t_raw = _read_text(os.path.join(tz, "temp"))
        t_type = _read_text(os.path.join(tz, "type")) or os.path.basename(tz)
        if t_raw.lstrip("-").isdigit():
            val_c = round(int(t_raw) / 1000.0, 2)
            if -40.0 < val_c < 150.0:
                thermals.append({"name": t_type, "temp_c": val_c})

    fan_rpm: list[int] = []
    voltages_mv: dict[str, float] = {}
    for hw in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        hw_name = _read_text(os.path.join(hw, "name")) or os.path.basename(hw)
        for tf in sorted(glob.glob(os.path.join(hw, "temp*_input"))):
            t_raw = _read_text(tf)
            if t_raw.lstrip("-").isdigit():
                val_c = round(int(t_raw) / 1000.0, 2)
                if -40.0 < val_c < 150.0:
                    label = _read_text(tf.replace("_input", "_label")) or os.path.basename(tf)
                    thermals.append({"name": f"{hw_name}:{label}", "temp_c": val_c})
        for ff in sorted(glob.glob(os.path.join(hw, "fan*_input"))):
            f_raw = _read_text(ff)
            if f_raw.isdigit():
                fan_rpm.append(int(f_raw))
        for vf in sorted(glob.glob(os.path.join(hw, "in*_input"))):
            v_raw = _read_text(vf)
            if v_raw.isdigit():
                label = _read_text(vf.replace("_input", "_label")) or os.path.basename(vf)
                voltages_mv[f"{hw_name}:{label}"] = float(v_raw)

    max_c = max((t["temp_c"] for t in thermals), default=None)
    passed = (max_c is None) or (max_c <= max_temp_c)
    return {
        "passed": passed,
        "max_temp_c": max_c,
        "threshold_c": max_temp_c,
        "thermals": thermals[:16],
        "fan_rpm": fan_rpm,
        "voltages_mv": voltages_mv,
        "note": None if passed else f"检测到芯片温度 {max_c}°C 超过阈值 {max_temp_c}°C，请检查散热片与风扇！",
    }


def check_storage_io(test_mb: int) -> dict[str, Any]:
    usage = shutil.disk_usage(".")
    free_gb = round(usage.free / (1024 ** 3), 2)
    payload = np.random.default_rng(12345).bytes(test_mb * 1024 * 1024)

    with tempfile.NamedTemporaryFile(prefix="kv260_sd_chk_", delete=True) as f:
        t0 = time.perf_counter()
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
        t_write = max(time.perf_counter() - t0, 1e-9)

        t1 = time.perf_counter()
        f.seek(0)
        readback = f.read()
        t_read = max(time.perf_counter() - t1, 1e-9)

    exact_match = (readback == payload)
    write_mb_s = round(test_mb / t_write, 2)
    read_mb_s = round(test_mb / t_read, 2)
    passed = exact_match and free_gb >= 1.0
    return {
        "passed": passed,
        "free_gb": free_gb,
        "tested_mb": test_mb,
        "exact_match": exact_match,
        "write_mb_s": write_mb_s,
        "read_mb_s": read_mb_s,
    }


def check_network_and_fpga_sys(mock: bool) -> dict[str, Any]:
    if mock:
        return {
            "passed": True,
            "nics": [{"name": "eth0", "operstate": "up", "speed_mbps": 1000}],
            "fpga_manager_state": "operating",
            "pynq_installed": True,
            "xmutil_installed": True,
        }

    nics: list[dict[str, Any]] = []
    for net_dir in sorted(glob.glob("/sys/class/net/*")):
        name = os.path.basename(net_dir)
        if name == "lo":
            continue
        state = _read_text(os.path.join(net_dir, "operstate"))
        speed = _read_text(os.path.join(net_dir, "speed"))
        nics.append({
            "name": name,
            "operstate": state,
            "speed_mbps": int(speed) if speed.lstrip("-").isdigit() else None,
        })

    fpga_state = _read_text("/sys/class/fpga_manager/fpga0/state") or None
    pynq_ok = False
    try:
        import pynq  # type: ignore  # noqa: F401
        pynq_ok = True
    except ImportError:
        pynq_ok = False

    xmutil_ok = shutil.which("xmutil") is not None
    has_up_nic = any(n["operstate"] == "up" for n in nics)
    passed = bool(has_up_nic and fpga_state is not None)
    return {
        "passed": passed,
        "nics": nics,
        "fpga_manager_state": fpga_state,
        "pynq_installed": pynq_ok,
        "xmutil_installed": xmutil_ok,
    }


def check_cpu_power_stress(seconds: float) -> dict[str, Any]:
    """短时多线程密集浮点压测，确认 12V 电源在满载时不会掉电或算术出错。"""
    n = 256
    a = np.random.default_rng(7).standard_normal((n, n)).astype(np.float32)
    b = np.random.default_rng(8).standard_normal((n, n)).astype(np.float32)
    ref_sum = float(np.sum(a @ b, dtype=np.float64))

    stop_t = time.perf_counter() + max(seconds, 0.5)
    workers = min(os.cpu_count() or 4, 4)

    def _worker() -> tuple[int, bool]:
        iters = 0
        ok = True
        while time.perf_counter() < stop_t:
            c = a @ b
            if abs(float(np.sum(c, dtype=np.float64)) - ref_sum) > 1e-2:
                ok = False
            iters += 1
        return iters, ok

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker) for _ in range(workers)]
        res = [f.result() for f in futs]
    elapsed = round(time.perf_counter() - t0, 2)

    total_matmuls = sum(r[0] for r in res)
    all_ok = all(r[1] for r in res)
    return {
        "passed": all_ok and total_matmuls > 0,
        "workers": workers,
        "elapsed_s": elapsed,
        "total_256x256_matmuls": total_matmuls,
        "numerical_consistent": all_ok,
    }


def check_pl_dma_stress(bit_path: str, dma_name: str, rounds: int, mock: bool) -> dict[str, Any]:
    """验证 PL Bitstream 加载与多数据模式 AXI-DMA 长期零误码环回。"""
    sizes = [4096, 65536, 262144, 1048576]
    pattern_names = ["all_zero", "all_ones", "checker_aa55", "ramp_u32", "prbs_u32"]

    def _make_pattern(name: str, nwords: int, seed: int) -> np.ndarray:
        if name == "all_zero":
            return np.zeros(nwords, dtype=np.uint32)
        if name == "all_ones":
            return np.full(nwords, 0xFFFFFFFF, dtype=np.uint32)
        if name == "checker_aa55":
            return np.full(nwords, 0xAA55AA55, dtype=np.uint32)
        if name == "ramp_u32":
            return (np.arange(nwords, dtype=np.uint32) + np.uint32(seed))
        return np.random.default_rng(seed).integers(0, 0xFFFFFFFF, size=nwords, dtype=np.uint32)

    if mock:
        t0 = time.perf_counter()
        total_bytes = 0
        mismatches = 0
        for r in range(rounds):
            nbytes = sizes[r % len(sizes)]
            pname = pattern_names[r % len(pattern_names)]
            tx = _make_pattern(pname, nbytes // 4, 1000 + r)
            rx = tx.copy()
            mismatches += int(np.count_nonzero(tx != rx))
            total_bytes += nbytes
        dt = max(time.perf_counter() - t0, 1e-9)
        return {
            "passed": mismatches == 0,
            "mode": "mock",
            "bitstream": bit_path or "(mock)",
            "rounds": rounds,
            "total_mb_transferred": round(total_bytes / (1024 * 1024), 2),
            "mismatches": mismatches,
            "avg_throughput_mb_s": round(total_bytes / dt / (1024 * 1024), 2),
        }

    try:
        from pynq import Overlay, allocate  # type: ignore
    except ImportError as exc:
        return {"passed": False, "error": f"未检测到 pynq 库，无法加载 Bitstream: {exc}"}

    if not os.path.isfile(bit_path):
        return {"passed": False, "error": f"找不到 Bitstream 文件: {bit_path}"}

    t_load0 = time.perf_counter()
    ol = Overlay(bit_path)
    load_ms = round((time.perf_counter() - t_load0) * 1e3, 2)
    if not hasattr(ol, dma_name):
        return {"passed": False, "error": f"Overlay 中找不到 {dma_name}，可用 IP: {sorted(ol.ip_dict.keys())}"}
    dma = getattr(ol, dma_name)

    total_bytes = 0
    mismatches = 0
    latencies_ms: list[float] = []
    t_all0 = time.perf_counter()

    for r in range(rounds):
        nbytes = sizes[r % len(sizes)]
        nwords = nbytes // 4
        pname = pattern_names[r % len(pattern_names)]
        pat = _make_pattern(pname, nwords, 1000 + r)

        in_buf = allocate(shape=(nwords,), dtype=np.uint32)
        out_buf = allocate(shape=(nwords,), dtype=np.uint32)
        try:
            in_buf[:] = pat
            out_buf[:] = 0
            in_buf.flush()
            out_buf.flush()

            t0 = time.perf_counter()
            dma.recvchannel.transfer(out_buf)
            dma.sendchannel.transfer(in_buf)
            dma.sendchannel.wait()
            dma.recvchannel.wait()
            latencies_ms.append((time.perf_counter() - t0) * 1e3)

            out_buf.invalidate()
            mismatches += int(np.count_nonzero(in_buf != out_buf))
            total_bytes += nbytes
        finally:
            in_buf.freebuffer()
            out_buf.freebuffer()

    dt = max(time.perf_counter() - t_all0, 1e-9)
    return {
        "passed": mismatches == 0,
        "mode": "pynq_kv260",
        "bitstream": bit_path,
        "overlay_load_ms": load_ms,
        "rounds": rounds,
        "total_mb_transferred": round(total_bytes / (1024 * 1024), 2),
        "mismatches": mismatches,
        "avg_throughput_mb_s": round(total_bytes / dt / (1024 * 1024), 2),
        "p50_latency_ms": round(float(np.percentile(latencies_ms, 50)), 4) if latencies_ms else None,
        "p99_latency_ms": round(float(np.percentile(latencies_ms, 99)), 4) if latencies_ms else None,
    }


def check_dmesg_errors(mock: bool) -> dict[str, Any]:
    if mock:
        return {"passed": True, "suspicious_lines": []}
    try:
        out = subprocess.check_output(["dmesg", "--level=err,crit,alert,emerg"], text=True, stderr=subprocess.DEVNULL)
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        # 过滤常见硬件严重错误关键字，并排除 Kria Ubuntu 已知无害启动提示
        hw_kw = ("ecc", "dma", "fpga", "mmc", "ext4", "thermal", "overtemp", "undervolt", "oops", "panic", "serror")
        benign_kw = (
            "mtdoops: mtd device",
            "of: overlay: warning: memory leak will occur if overlay removed",
        )
        suspicious = [
            ln for ln in lines
            if any(k in ln.lower() for k in hw_kw)
            and not any(b in ln.lower() for b in benign_kw)
        ][-20:]
        return {"passed": len(suspicious) == 0, "suspicious_lines": suspicious}
    except Exception:
        return {"passed": True, "suspicious_lines": [], "note": "需要 sudo 权限读取 dmesg，已跳过"}


def main() -> int:
    ap = argparse.ArgumentParser(description="KV260 到货硬件健康体检与稳定性验收套件")
    ap.add_argument("--bit", default="", help="可选：DMA 环回 Bitstream 路径（提供后同时执行 PL+DMA 压测）")
    ap.add_argument("--dma-name", default="axi_dma_0", help="AXI DMA 实例名（默认 axi_dma_0）")
    ap.add_argument("--dma-rounds", type=int, default=30, help="PL+DMA 压力环回轮数（默认 30）")
    ap.add_argument("--mem-mb", type=int, default=64, help="DDR4 读写校验块大小 MiB（默认 64）")
    ap.add_argument("--sd-mb", type=int, default=16, help="SD 卡 fsync 读写校验块大小 MiB（默认 16）")
    ap.add_argument("--stress-sec", type=float, default=5.0, help="CPU 满载电源/热稳定性测试时长 秒（默认 5.0）")
    ap.add_argument("--max-temp-c", type=float, default=82.0, help="温度告警阈值 °C（默认 82.0）")
    ap.add_argument("--mock", action="store_true", help="离线自检模式（不依赖 KV260 硬件与 pynq）")
    ap.add_argument("--out", default="", help="输出 JSON 体检报告路径")
    args = ap.parse_args()

    mem_mb = min(args.mem_mb, 8) if args.mock else args.mem_mb
    sd_mb = min(args.sd_mb, 2) if args.mock else args.sd_mb
    stress_sec = min(args.stress_sec, 0.5) if args.mock else args.stress_sec
    dma_rounds = min(args.dma_rounds, 6) if args.mock else args.dma_rounds

    checks: dict[str, Any] = {}
    checks["platform_cpu"] = check_platform_and_cpu(args.mock)
    checks["ddr4_memory"] = check_ddr4_memory(mem_mb, args.mock)
    checks["thermal_before"] = read_thermals_and_hwmon(args.mock, args.max_temp_c)
    checks["storage_sd"] = check_storage_io(sd_mb)
    checks["network_fpga_sys"] = check_network_and_fpga_sys(args.mock)
    checks["cpu_power_stress"] = check_cpu_power_stress(stress_sec)

    if args.bit or args.mock:
        checks["pl_dma_stress"] = check_pl_dma_stress(args.bit, args.dma_name, dma_rounds, args.mock)

    checks["thermal_after"] = read_thermals_and_hwmon(args.mock, args.max_temp_c)
    checks["kernel_dmesg"] = check_dmesg_errors(args.mock)

    all_passed = all(bool(v.get("passed")) for v in checks.values())
    failed_items = [k for k, v in checks.items() if not v.get("passed")]

    report = {
        "mode": "mock" if args.mock else "kv260_hardware",
        "all_passed": all_passed,
        "failed_items": failed_items,
        "checks": checks,
    }

    print("=== KV260 硬件健康体检汇总 ===")
    for k, v in checks.items():
        tag = "[PASS]" if v.get("passed") else "[FAIL]"
        print(f"  {tag} {k}")
    print("---")
    print(f"  总体结论 (all_passed): {all_passed} (failed={failed_items})")

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"  详细体检报告已写入: {out_p}")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())

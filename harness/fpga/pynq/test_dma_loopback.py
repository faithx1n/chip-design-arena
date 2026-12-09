#!/usr/bin/env python3
"""KV260 Day-1 PYNQ AXI-DMA 环回与带宽冒烟脚本（不依赖业务 RTL）。

在 KV260（PYNQ 环境）上运行：
    sudo python3 test_dma_loopback.py --bit kv260_dma_loopback.bit --out loopback_result.json

无板离线自检（验证脚本与数据统计逻辑）：
    python3 test_dma_loopback.py --mock --out /tmp/mock_loopback.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

# 覆盖 4 KiB（单 KV 页）、64 KiB、624 KiB（单 Query 工作集量级）、1 MiB
DEFAULT_SIZES_BYTES = [4096, 65536, 638976, 1048576]


def run_mock_loopback(sizes: list[int], iters: int) -> list[dict[str, Any]]:
    rng = np.random.default_rng(20261207)
    results: list[dict[str, Any]] = []
    for nbytes in sizes:
        nwords = nbytes // 4
        tx = rng.integers(0, 0xFFFFFFFF, size=nwords, dtype=np.uint32)
        t0 = time.perf_counter()
        rx = np.empty_like(tx)
        for _ in range(iters):
            np.copyto(rx, tx)
        dt = max(time.perf_counter() - t0, 1e-9)
        mismatches = int(np.count_nonzero(tx != rx))
        avg_ms = (dt / iters) * 1e3
        bw_mb_s = (nbytes * iters) / dt / (1024 * 1024)
        results.append({
            "size_bytes": nbytes,
            "iters": iters,
            "mismatches": mismatches,
            "avg_latency_ms": round(avg_ms, 4),
            "throughput_mb_s": round(bw_mb_s, 2),
            "passed": mismatches == 0,
        })
    return results


def run_pynq_loopback(bit_path: str, dma_name: str, sizes: list[int], iters: int) -> list[dict[str, Any]]:
    try:
        from pynq import Overlay, allocate  # type: ignore
    except ImportError as exc:
        raise RuntimeError("未检测到 pynq 库：请在 KV260 PYNQ 环境下运行，或添加 --mock 进行离线自检") from exc

    ol = Overlay(bit_path)
    if not hasattr(ol, dma_name):
        avail = sorted(ol.ip_dict.keys())
        raise KeyError(f"Overlay 中找不到 DMA IP '{dma_name}'，可用 IP: {avail}")
    dma = getattr(ol, dma_name)

    rng = np.random.default_rng(20261207)
    results: list[dict[str, Any]] = []
    for nbytes in sizes:
        if nbytes % 16 != 0:
            raise ValueError(f"128-bit AXI-DMA 传输字节数必须为 16 的倍数: {nbytes}")
        nwords = nbytes // 4
        in_buf = allocate(shape=(nwords,), dtype=np.uint32)
        out_buf = allocate(shape=(nwords,), dtype=np.uint32)
        try:
            in_buf[:] = rng.integers(0, 0xFFFFFFFF, size=nwords, dtype=np.uint32)
            out_buf[:] = 0
            in_buf.flush()
            out_buf.flush()

            # 预热 1 次
            dma.recvchannel.transfer(out_buf)
            dma.sendchannel.transfer(in_buf)
            dma.sendchannel.wait()
            dma.recvchannel.wait()

            t0 = time.perf_counter()
            for _ in range(iters):
                in_buf.flush()
                dma.recvchannel.transfer(out_buf)
                dma.sendchannel.transfer(in_buf)
                dma.sendchannel.wait()
                dma.recvchannel.wait()
                out_buf.invalidate()
            dt = max(time.perf_counter() - t0, 1e-9)

            mismatches = int(np.count_nonzero(in_buf != out_buf))
            avg_ms = (dt / iters) * 1e3
            bw_mb_s = (nbytes * iters) / dt / (1024 * 1024)
            results.append({
                "size_bytes": nbytes,
                "iters": iters,
                "mismatches": mismatches,
                "avg_latency_ms": round(avg_ms, 4),
                "throughput_mb_s": round(bw_mb_s, 2),
                "passed": mismatches == 0,
            })
        finally:
            in_buf.freebuffer()
            out_buf.freebuffer()

    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="KV260 PYNQ AXI-DMA 环回与带宽冒烟测试")
    ap.add_argument("--bit", default="kv260_dma_loopback.bit", help="Bitstream (.bit) 路径（同目录需有同名 .hwh）")
    ap.add_argument("--dma-name", default="axi_dma_0", help="Block Design 中 AXI DMA 实例名")
    ap.add_argument("--iters", type=int, default=10, help="每个包长重复传输次数")
    ap.add_argument("--mock", action="store_true", help="离线模拟模式（不依赖 pynq 与硬件）")
    ap.add_argument("--out", default="", help="输出 JSON 报告路径")
    args = ap.parse_args()

    if args.mock:
        rows = run_mock_loopback(DEFAULT_SIZES_BYTES, args.iters)
    else:
        rows = run_pynq_loopback(args.bit, args.dma_name, DEFAULT_SIZES_BYTES, args.iters)

    all_passed = all(r["passed"] for r in rows)
    report = {
        "mode": "mock" if args.mock else "pynq_kv260",
        "bitstream": None if args.mock else args.bit,
        "dma_name": args.dma_name,
        "all_passed": all_passed,
        "cases": rows,
    }

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())

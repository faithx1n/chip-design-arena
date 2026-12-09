#!/usr/bin/env python3
"""KV260 真机端到端验收脚本：加载 msa2_kv260.bit 并全量实测公开测试集。

在 KV260 (PYNQ v3.0.1) 上运行：
    source /etc/profile.d/pynq_venv.sh
    sudo -E /usr/local/share/pynq-venv/bin/python3 pynq/run_msa2_on_kv260.py \
        --bit bitstreams/msa2_kv260.bit \
        --vectors vectors \
        --clk-mhz 150 \
        --out g6_kv260_report.json
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

REG_MAGIC     = 0x00
REG_NUM_PAGES = 0x04
REG_CMD       = 0x08
REG_STATUS    = 0x0C
REG_CYC_TOTAL = 0x10
REG_CYC_COMP  = 0x14
REG_BEATS_IN  = 0x18
REG_VERSION   = 0x1C

EXPECTED_MAGIC = 0x4D534132  # "MSA2"
O_BYTES = 128 * 192 * 2      # 49,152 bytes (768 * 64B BF16)


def _read_max_temp_c() -> float | None:
    temps: list[float] = []
    for p in glob.glob("/sys/class/hwmon/hwmon*/temp*_input"):
        try:
            v = int(Path(p).read_text().strip()) / 1000.0
            if -40.0 < v < 150.0:
                temps.append(v)
        except Exception:
            pass
    return round(max(temps), 2) if temps else None


def bf16_u16_to_f64(raw_u16: np.ndarray) -> np.ndarray:
    u32 = raw_u16.astype(np.uint32) << np.uint32(16)
    return u32.view(np.float32).astype(np.float64)


def audit_output(
    raw_u16: np.ndarray,
    o_ref: np.ndarray,
    o_bf16_bits: np.ndarray | None,
    *,
    atol: float = 5e-4,
    rtol: float = 1e-2,
    gain_lim: float = 5e-4,
) -> dict[str, Any]:
    exp8 = (raw_u16 >> 7) & 0xFF
    nan_inf_cnt = int(np.count_nonzero(exp8 == 0xFF))
    out_f64 = bf16_u16_to_f64(raw_u16)

    abs_err = np.abs(out_f64 - o_ref)
    tol = atol + rtol * np.abs(o_ref)
    exceed = int(np.sum(abs_err > tol))
    max_abs = float(np.max(abs_err))
    rmse = float(np.sqrt(np.mean((out_f64 - o_ref) ** 2)))
    ref_norm = float(np.linalg.norm(o_ref))
    rel_l2 = float(np.linalg.norm(out_f64 - o_ref) / ref_norm) if ref_norm > 1e-12 else max_abs

    gain_err = 0.0
    if ref_norm > 1e-6:
        gain = float(np.sum(out_f64 * o_ref) / np.sum(o_ref * o_ref))
        gain_err = abs(gain - 1.0)

    bf16_exact_ratio = None
    if o_bf16_bits is not None:
        bf16_exact_ratio = round(float(np.mean(raw_u16 == o_bf16_bits)), 6)

    passed = (nan_inf_cnt == 0) and (exceed == 0) and (gain_err <= gain_lim or ref_norm <= 1e-6)
    return {
        "passed": passed,
        "nan_inf_count": nan_inf_cnt,
        "exceed_count": exceed,
        "max_abs_err": round(max_abs, 8),
        "rmse": round(rmse, 8),
        "rel_l2": round(rel_l2, 8),
        "gain_err": round(gain_err, 8),
        "bf16_exact_match_ratio": bf16_exact_ratio,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="KV260 真机 MSA2 Attention 全量精度与吞吐验收")
    ap.add_argument("--bit", required=True, help="msa2_kv260.bit 路径（同目录需有同名 .hwh）")
    ap.add_argument("--vectors", required=True, help="包含 manifest.json 与 *.npz 的向量目录")
    ap.add_argument("--clk-mhz", type=float, default=150.0, help="PL 时钟频率 MHz（用于换算硬件周期时延）")
    ap.add_argument("--atol", type=float, default=5e-4)
    ap.add_argument("--rtol", type=float, default=1e-2)
    ap.add_argument("--gain-lim", type=float, default=5e-4)
    ap.add_argument("--out", default="g6_kv260_report.json", help="输出 JSON 验收报告路径")
    args = ap.parse_args()

    from pynq import Overlay, allocate  # type: ignore

    temp_before = _read_max_temp_c()
    t_ov0 = time.perf_counter()
    ol = Overlay(args.bit)
    ov_load_ms = round((time.perf_counter() - t_ov0) * 1e3, 2)

    dma = ol.axi_dma_0
    ctrl = ol.msa2_kv260_top_0.mmio

    magic = ctrl.read(REG_MAGIC)
    version = ctrl.read(REG_VERSION)
    if magic != EXPECTED_MAGIC:
        raise RuntimeError(f"AXI-Lite MAGIC 校验失败: got 0x{magic:08x}, expected 0x{EXPECTED_MAGIC:08x}")

    # 上电先发一次软复位确保干净起点
    ctrl.write(REG_CMD, 2)
    time.sleep(0.002)

    vec_dir = Path(args.vectors)
    manifest = json.loads((vec_dir / "manifest.json").read_text(encoding="utf-8"))

    print(f"=== KV260 真机 G6 验收 (MAGIC=0x{magic:08x}, VER=0x{version:08x}, clk={args.clk_mhz} MHz, load={ov_load_ms} ms) ===")
    cases_out: list[dict[str, Any]] = []

    for entry in manifest:
        name = entry["name"]
        npz_path = vec_dir / f"{name}.npz"
        d = np.load(npz_path)
        q_bits = np.ascontiguousarray(d["q_bits"], dtype=np.uint8)
        kv_bits = np.ascontiguousarray(d["kv_bits"], dtype=np.uint8)
        o_ref = np.asarray(d["o_ref"], dtype=np.float64)
        o_bf16_bits = np.asarray(d["o_bf16_bits"], dtype=np.uint16) if "o_bf16_bits" in d.files else None
        n_pages = int(kv_bits.shape[0])

        tx_bytes = np.frombuffer(q_bits.tobytes() + kv_bits.tobytes(), dtype=np.uint8)
        in_buf = allocate(shape=(tx_bytes.size,), dtype=np.uint8)
        out_buf = allocate(shape=(O_BYTES,), dtype=np.uint8)
        try:
            in_buf[:] = tx_bytes
            out_buf[:] = 0
            in_buf.flush()
            out_buf.flush()

            # 配置页数并启动新查询（测试真正背靠背无复位！）
            ctrl.write(REG_NUM_PAGES, n_pages)
            ctrl.write(REG_CMD, 1)

            t0 = time.perf_counter()
            dma.recvchannel.transfer(out_buf)
            dma.sendchannel.transfer(in_buf)
            dma.sendchannel.wait()
            dma.recvchannel.wait()
            wall_ms = (time.perf_counter() - t0) * 1e3

            out_buf.invalidate()
            raw_u16 = np.frombuffer(bytes(out_buf), dtype=np.uint16).reshape(128, 192).copy()

            status = ctrl.read(REG_STATUS)
            cyc_total = ctrl.read(REG_CYC_TOTAL)
            cyc_comp = ctrl.read(REG_CYC_COMP)
            beats_in = ctrl.read(REG_BEATS_IN)
        finally:
            in_buf.freebuffer()
            out_buf.freebuffer()

        acc = audit_output(
            raw_u16,
            o_ref,
            o_bf16_bits,
            atol=args.atol,
            rtol=args.rtol,
            gain_lim=args.gain_lim,
        )
        hw_ms = cyc_total / (args.clk_mhz * 1e3)
        # 主分支计算量：128 heads * (16 * n_pages) tokens * (256 + 192) MACs
        total_macs = 128 * (16 * n_pages) * (256 + 192)
        gmac_s = (total_macs / (hw_ms * 1e-3)) / 1e9 if hw_ms > 0 else 0.0

        row = {
            "name": name,
            "pages": n_pages,
            "passed": acc["passed"],
            "accuracy": acc,
            "hw_cycles_total": int(cyc_total),
            "hw_cycles_compute": int(cyc_comp),
            "hw_latency_ms": round(hw_ms, 4),
            "wall_latency_ms": round(wall_ms, 4),
            "effective_gmac_s": round(gmac_s, 3),
            "status_hex": f"0x{status:08x}",
            "beats_in_hex": f"0x{beats_in:08x}",
        }
        cases_out.append(row)
        tag = "[PASS]" if acc["passed"] else "[FAIL]"
        print(
            f"  {tag} {name:16s} pages={n_pages:3d}  max_abs={acc['max_abs_err']:.3e}  "
            f"gain_err={acc['gain_err']:.2e}  exceed={acc['exceed_count']}  "
            f"cyc={cyc_total:7d} ({hw_ms:6.3f} ms)  wall={wall_ms:6.3f} ms  {gmac_s:5.2f} GMAC/s"
        )

    temp_after = _read_max_temp_c()
    all_passed = all(c["passed"] for c in cases_out)
    report = {
        "target_board": "AMD Kria KV260 (xck26-sfvc784-2LV-c)",
        "bitstream": args.bit,
        "magic_hex": f"0x{magic:08x}",
        "shell_version_hex": f"0x{version:08x}",
        "pl_clock_mhz": args.clk_mhz,
        "overlay_load_ms": ov_load_ms,
        "temp_before_c": temp_before,
        "temp_after_c": temp_after,
        "budget": {"atol": args.atol, "rtol": args.rtol, "gain_lim": args.gain_lim},
        "total_cases": len(cases_out),
        "passed_cases": sum(1 for c in cases_out if c["passed"]),
        "all_passed": all_passed,
        "cases": cases_out,
    }

    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("---")
    print(f"G6 真机全量验收汇总: {report['passed_cases']}/{report['total_cases']} PASS  (all_passed={all_passed})")
    print(f"温度: {temp_before}°C -> {temp_after}°C | 报告: {out_p}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())

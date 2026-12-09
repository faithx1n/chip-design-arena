#!/usr/bin/env python3
"""KV260 PYNQ 通用板级精度与性能评测骨架（与具体内部 RTL 微架构解耦）。

设计目的：
  - 将「Overlay/DMA/MMIO 驱动传输层」与「误差预算/系统偏置判分 + 时延吞吐统计」彻底分离。
  - 待未来硬件架构 RTL 与 AXI-DMA Shell 冻结后，只需提供对应的 pack_inputs / unpack_outputs
    适配器（或 .npz 打包向量），即可直接复用本脚本完成 G6 真机验收。

离线自检（验证误差预算判别器、系统偏置检出与报告格式）：
    python3 harness/fpga/pynq/board_eval_harness.py --self-test
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np


@dataclass(frozen=True)
class ErrorBudget:
    atol: float = 5e-4
    rtol: float = 2e-3
    max_abs_bias: float = 5e-4
    max_gain_bias: float = 5e-4


def evaluate_accuracy(
    actual: np.ndarray,
    expected: np.ndarray,
    budget: ErrorBudget = ErrorBudget(),
) -> dict[str, Any]:
    """按 G2a/G6 一致口径校核逐元素误差与系统缩放/零偏误差。"""
    act = np.asarray(actual, dtype=np.float64).ravel()
    exp = np.asarray(expected, dtype=np.float64).ravel()
    if act.shape != exp.shape:
        raise ValueError(f"输出形状不匹配: actual={act.shape}, expected={exp.shape}")

    if not np.all(np.isfinite(act)):
        return {
            "passed": False,
            "reason": "non_finite_output",
            "non_finite_count": int(np.count_nonzero(~np.isfinite(act))),
        }

    diff = act - exp
    abs_err = np.abs(diff)
    tol = budget.atol + budget.rtol * np.abs(exp)
    violations = abs_err > tol

    max_abs = float(np.max(abs_err)) if abs_err.size else 0.0
    rmse = float(np.sqrt(np.mean(diff ** 2))) if diff.size else 0.0
    mean_bias = float(np.mean(diff)) if diff.size else 0.0

    # 线性回归斜率偏置检测（抓出 0.1% 级系统缩放错误）
    denom = float(np.dot(exp, exp))
    if denom > 1e-12:
        gain_est = float(np.dot(act, exp) / denom)
        gain_bias = abs(gain_est - 1.0)
    else:
        gain_est = 1.0
        gain_bias = 0.0

    elem_ok = int(np.count_nonzero(violations)) == 0
    bias_ok = abs(mean_bias) <= budget.max_abs_bias and gain_bias <= budget.max_gain_bias
    passed = bool(elem_ok and bias_ok)

    return {
        "passed": passed,
        "count": int(act.size),
        "violation_count": int(np.count_nonzero(violations)),
        "max_abs_err": round(max_abs, 8),
        "rmse": round(rmse, 8),
        "mean_bias": round(mean_bias, 8),
        "gain_est": round(gain_est, 8),
        "gain_bias": round(gain_bias, 8),
        "budget": {
            "atol": budget.atol,
            "rtol": budget.rtol,
            "max_abs_bias": budget.max_abs_bias,
            "max_gain_bias": budget.max_gain_bias,
        },
    }


class BoardTransport(Protocol):
    """板级传输抽象接口（真实 PYNQ-KV260 与离线 Mock 共享同一协议）。"""

    def write_cfg_regs(self, reg_map: dict[int, int]) -> None: ...
    def run_stream(self, tx_bytes: np.ndarray, rx_nbytes: int) -> tuple[np.ndarray, float]: ...
    def close(self) -> None: ...


class PynqDmaTransport:
    """PYNQ-KV260 真实板级驱动：Overlay + AXI-Lite MMIO + AXI-DMA。"""

    def __init__(self, bit_path: str, dma_name: str = "axi_dma_0", ctrl_ip_name: str | None = None):
        try:
            from pynq import Overlay, allocate  # type: ignore
        except ImportError as exc:
            raise RuntimeError("未检测到 pynq 库：请在 KV260 上运行") from exc

        self._allocate = allocate
        self.overlay = Overlay(bit_path)
        self.dma = getattr(self.overlay, dma_name)
        self.ctrl_mmio = getattr(self.overlay, ctrl_ip_name).mmio if ctrl_ip_name else None

    def write_cfg_regs(self, reg_map: dict[int, int]) -> None:
        if not reg_map:
            return
        if self.ctrl_mmio is None:
            raise RuntimeError("未配置 ctrl_ip_name，无法写入 AXI-Lite 控制寄存器")
        for offset, val in reg_map.items():
            self.ctrl_mmio.write(int(offset), int(val))

    def run_stream(self, tx_bytes: np.ndarray, rx_nbytes: int) -> tuple[np.ndarray, float]:
        tx_u8 = np.ascontiguousarray(tx_bytes, dtype=np.uint8)
        in_buf = self._allocate(shape=(tx_u8.size,), dtype=np.uint8)
        out_buf = self._allocate(shape=(rx_nbytes,), dtype=np.uint8)
        try:
            in_buf[:] = tx_u8
            out_buf[:] = 0
            in_buf.flush()
            out_buf.flush()

            t0 = time.perf_counter()
            self.dma.recvchannel.transfer(out_buf)
            self.dma.sendchannel.transfer(in_buf)
            self.dma.sendchannel.wait()
            self.dma.recvchannel.wait()
            elapsed_ms = (time.perf_counter() - t0) * 1e3

            out_buf.invalidate()
            return np.array(out_buf, copy=True), elapsed_ms
        finally:
            in_buf.freebuffer()
            out_buf.freebuffer()

    def close(self) -> None:
        return None


def _self_test() -> int:
    rng = np.random.default_rng(42)
    ref = rng.standard_normal(4096).astype(np.float64)

    # 1. 合法量化噪声（1e-4 量级）必须 PASS
    good = ref + rng.normal(0.0, 5e-5, size=ref.shape)
    res_good = evaluate_accuracy(good, ref)
    assert res_good["passed"] is True, res_good

    # 2. 0.1% 系统缩放误差（参考 acceptance.md m12）必须被系统偏置判别器抓出
    biased = ref * 1.001
    res_bad = evaluate_accuracy(biased, ref)
    assert res_bad["passed"] is False, res_bad
    assert res_bad["gain_bias"] > 5e-4, res_bad

    # 3. NaN 输出必须拦截
    nan_out = ref.copy()
    nan_out[17] = np.nan
    res_nan = evaluate_accuracy(nan_out, ref)
    assert res_nan["passed"] is False and res_nan["reason"] == "non_finite_output", res_nan

    print("[OK] board_eval_harness.py self-test passed (good=PASS, 0.1%_bias=CAUGHT, NaN=CAUGHT)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="KV260 PYNQ 通用板级评测骨架")
    ap.add_argument("--self-test", action="store_true", help="运行误差预算与系统偏置判别器自检")
    args = ap.parse_args()

    if args.self_test:
        return _self_test()

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

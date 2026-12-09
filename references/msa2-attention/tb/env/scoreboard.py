"""Scoreboard & Numerical Auditor (Oracle-Free Invariants + Independent FP64 Oracle)."""

from __future__ import annotations

import cocotb
import numpy as np


def assert_close(
    out: np.ndarray,
    ref: np.ndarray,
    tag: str,
    *,
    atol: float = 1e-2,
    rtol: float = 2e-2,
    gain_lim: float | None = 5e-4,
) -> dict:
    abs_err = np.abs(out - ref)
    tol = atol + rtol * np.abs(ref)
    exceed = int(np.sum(abs_err > tol))
    max_abs = float(np.max(abs_err))
    ref_norm = float(np.linalg.norm(ref))
    rel_l2 = float(np.linalg.norm(out - ref) / ref_norm) if ref_norm > 1e-12 else max_abs
    gain_err = 0.0
    if ref_norm > 1e-6:
        gain = float(np.sum(out * ref) / np.sum(ref * ref))
        gain_err = abs(gain - 1.0)

    cocotb.log.info(
        f"[{tag}] max_abs={max_abs:.3e} rel_l2={rel_l2:.3e} gain_err={gain_err:.3e} exceed={exceed}"
    )
    if exceed > 0:
        bad_idx = np.argwhere(abs_err > tol)
        for h, d in bad_idx[:15]:
            cocotb.log.error(
                f"  [{tag}] EXCEED head={h} dim={d}: dut={out[h, d]:.6f} ref={ref[h, d]:.6f} "
                f"err={abs_err[h, d]:.4e} tol={tol[h, d]:.4e}"
            )
    assert exceed == 0, f"[{tag}] {exceed} elements exceed tolerance (max_abs={max_abs:.3e})"
    if gain_lim is not None and ref_norm > 1e-6:
        assert gain_err <= gain_lim, (
            f"[{tag}] systematic gain error {gain_err:.3e} > {gain_lim:.3e}"
        )
    return {
        'tag': tag,
        'max_abs': max_abs,
        'rel_l2': rel_l2,
        'gain_err': gain_err,
        'exceed': exceed,
    }

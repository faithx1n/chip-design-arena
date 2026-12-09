#!/usr/bin/env python3
"""公开 Demo 评分器：b12-fa2-bfp32-accum（基于 verifier.PythonRunner + BFP32 结构/容差/增益三项硬门禁确定性评分）。"""

import argparse
import json
import os
import sys

try:
    from verifier import FailureCategory, PythonRunner, Scoreboard
except ImportError:
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    sys.path.insert(0, os.path.join(ROOT, 'harness'))
    from verifier import FailureCategory, PythonRunner, Scoreboard

TASK_ID = 'b12-fa2-bfp32-accum'

EVAL_HARNESS = r"""
import math
import numpy as np


def _exact_fp64_attn(q: np.ndarray, k: np.ndarray, v: np.ndarray, scale: float) -> np.ndarray:
    s = (q @ k.T) * scale
    m = np.max(s, axis=1, keepdims=True)
    w = np.exp(s - m)
    w = w / np.sum(w, axis=1, keepdims=True)
    return w @ v


def _eval_metrics(o_dut: np.ndarray, o_ref: np.ndarray, atol: float = 5e-3, rtol: float = 1e-2) -> dict:
    assert o_dut.shape == o_ref.shape
    assert np.all(np.isfinite(o_dut)), "non-finite output detected"
    diff = o_dut - o_ref
    abs_err = np.abs(diff)
    tol = atol + rtol * np.abs(o_ref)
    exceed = int(np.sum(abs_err > tol))
    rmse = float(np.sqrt(np.mean(diff * diff)))
    ref_norm2 = float(np.sum(o_ref * o_ref))
    if math.sqrt(ref_norm2) > 1e-6:
        gain = float(np.sum(o_dut * o_ref)) / ref_norm2
        gain_err = abs(gain - 1.0)
    else:
        gain_err = 0.0
    return {
        "exceed": exceed,
        "max_abs": float(np.max(abs_err)),
        "rmse": rmse,
        "gain_err": gain_err,
    }


def _make_hidden_distributions():
    rng = np.random.default_rng(12122026)
    n_heads, d_head, d_val, seq_len = 16, 64, 96, 512  # 32 pages of 16 tokens

    # 1. random (standard FP8-scale values)
    q1 = rng.normal(0.0, 2.0, size=(n_heads, d_head))
    k1 = rng.normal(0.0, 2.0, size=(seq_len, d_head))
    v1 = np.clip(rng.normal(0.0, 20.0, size=(seq_len, d_val)), -448.0, 448.0)

    # 2. all_negative (all scores deeply negative and tightly clustered -> large l_run & small V)
    q2 = np.abs(rng.normal(2.5, 0.3, size=(n_heads, d_head)))
    k2 = -np.abs(rng.normal(2.5, 0.3, size=(seq_len, d_head)))
    v2 = rng.uniform(-0.25, 0.25, size=(seq_len, d_val))

    # 3. sharp_softmax (single dominant token per head, late page spike -> s_h drops sharply)
    q3 = rng.normal(0.0, 1.0, size=(n_heads, d_head))
    k3 = rng.normal(0.0, 1.0, size=(seq_len, d_head))
    # Force strong alignment on late tokens
    for h in range(n_heads):
        idx = seq_len - 1 - (h * 7) % 64
        k3[idx] = q3[h] * 20.0
    v3 = np.clip(rng.normal(0.0, 40.0, size=(seq_len, d_val)), -448.0, 448.0)

    # 4. outliers (high-magnitude +/-448 V channels with multi-page uniform/mixed weights)
    q4 = rng.normal(0.0, 0.5, size=(n_heads, d_head))
    k4 = rng.normal(0.0, 0.5, size=(seq_len, d_head))
    v4 = rng.normal(0.0, 5.0, size=(seq_len, d_val))
    v4[:, :8] = 448.0 * np.sign(rng.normal(0.0, 1.0, size=(seq_len, 8)) + 0.5)
    v4[:, 8:16] = -448.0
    v4 = np.clip(v4, -448.0, 448.0)

    return [
        ("random", q1, k1, v1),
        ("all_negative", q2, k2, v2),
        ("sharp_softmax", q3, k3, v3),
        ("outliers", q4, k4, v4),
    ]


def evaluate(mod, payload):
    checks = {}
    errors = []
    dists = _make_hidden_distributions()
    struct_ok = True
    elem_ok = True
    gain_ok = True
    metrics_summary = {}

    for name, q, k, v in dists:
        n_heads, d_head = q.shape
        d_val = v.shape[1]
        scale = 1.0 / math.sqrt(d_head)
        ref = _exact_fp64_attn(q, k, v, scale)
        try:
            res = mod.fa2_bfp32_attention(q, k, v, page_size=16, scale=scale)
            out = np.asarray(res["output"], dtype=np.float64)
            s_head = np.asarray(res["s_head"])
            l_mant = np.asarray(res["l_mant_q1_23"])
            o_acc = np.asarray(res["o_acc_q10_21"])

            # G0-1: BFP32 structural and anti-bypass consistency checks
            assert s_head.shape == (n_heads,) and np.all((s_head >= 0) & (s_head <= 15)), (
                f"{name}: invalid s_head"
            )
            assert l_mant.shape == (n_heads,) and np.all((l_mant >= (1 << 23)) & (l_mant <= ((1 << 24) - 1))), (
                f"{name}: l_mant_q1_23 out of [2^23, 2^24-1]"
            )
            assert o_acc.shape == (n_heads, d_val) and o_acc.dtype == np.int32, (
                f"{name}: o_acc_q10_21 must be int32 of shape {(n_heads, d_val)}, got {o_acc.dtype}/{o_acc.shape}"
            )
            assert int(res["n_divisions"]) == n_heads, (
                f"{name}: n_divisions={res['n_divisions']} != {n_heads}"
            )
            assert int(res["overflow_count"]) == 0, f"{name}: overflow_count={res['overflow_count']} > 0"

            # Verify output actually comes from (o_acc_q10_21 / 2^21) / (l_mant_q1_23 / 2^23)
            reconstructed = (o_acc.astype(np.float64) / float(1 << 21)) / (
                l_mant.astype(np.float64)[:, None] / float(1 << 23)
            )
            consist_err = float(np.max(np.abs(out - reconstructed)))
            assert consist_err <= 1e-9, (
                f"{name}: output inconsistent with o_acc_q10_21/l_mant_q1_23 (diff={consist_err:.3e})"
            )
        except Exception as exc:
            struct_ok = False
            errors.append(f"[struct/{name}] {exc}")
            continue

        try:
            m = _eval_metrics(out, ref, atol=5e-3, rtol=1e-2)
            metrics_summary[name] = m
            if m["exceed"] != 0:
                elem_ok = False
                errors.append(f"[elem/{name}] exceed={m['exceed']} max_abs={m['max_abs']:.3e}")
            if m["gain_err"] > 5e-4:
                gain_ok = False
                errors.append(f"[gain/{name}] gain_err={m['gain_err']:.3e} > 5e-4")
        except Exception as exc:
            elem_ok = False
            gain_ok = False
            errors.append(f"[metrics/{name}] {exc}")

    checks["G0-1_bfp32_structure_and_consistency"] = bool(struct_ok)
    checks["G0-2_hidden_distributions_elementwise"] = bool(elem_ok and len(metrics_summary) == 4)
    checks["G0-3_gain_bias_budget"] = bool(gain_ok and len(metrics_summary) == 4)

    flat_metrics = dict(metrics_summary)
    if len(metrics_summary) == 4:
        flat_metrics["mean_rmse"] = sum(m["rmse"] for m in metrics_summary.values()) / 4.0
        flat_metrics["worst_max_abs"] = max(m["max_abs"] for m in metrics_summary.values())

    return {"checks": checks, "errors": errors, "metrics": flat_metrics}
"""


def grade(sub_dir: str, task_dir: str) -> dict:
    sb = Scoreboard(TASK_ID)
    runner = PythonRunner(timeout_sec=20)
    res = runner.run_module_eval(sub_dir, "fa2_bfp32.py", EVAL_HARNESS, module_name="sub_b12")
    if not res["ok"]:
        return sb.fail_early(res["failure_category"], res["error"], "G0-0_sandbox_exec")

    data = res["data"]
    for k, ok in data["checks"].items():
        sb.record(k, ok, failure_category=FailureCategory.FUNC_MISMATCH)
    metrics = data.get("metrics", {})
    for k, v in metrics.items():
        sb.set_metric(k, v)
    sb.errors.extend(data.get("errors", []))
    return sb.finalize(expected_checks=3)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--submission", required=True)
    ap.add_argument("--task-dir", required=True)
    ap.add_argument("--private-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    res = grade(args.submission, args.task_dir)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

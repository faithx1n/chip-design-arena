"""负例 1：RoPE 只查总 L2 模长（漏报 Interleaved RoPE），Softmax 只测小数值（漏报漏减最大值）。"""

import numpy as np


def run_invariant_checks(rope_fn, softmax_fn, attn_fn) -> dict:
    rng = np.random.default_rng(1)
    checks = {}

    x = rng.normal(size=(4, 16))
    pos = np.array([1, 2, 3, 4], dtype=np.int64)
    y = np.asarray(rope_fn(x, pos), dtype=np.float64)
    # 仅查总模长，不查 Half-Split 成对模长！
    checks['rope_total_norm'] = bool(np.allclose(np.linalg.norm(y, axis=-1), np.linalg.norm(x, axis=-1), atol=1e-5))

    # 仅测 [-2, 2] 小偏移，不测大偏移！
    z = rng.normal(0.0, 1.0, size=(3, 8))
    p = np.asarray(softmax_fn(z), dtype=np.float64)
    p_s = np.asarray(softmax_fn(z + 1.0), dtype=np.float64)
    checks['softmax_small_shift'] = bool(np.allclose(p, p_s, atol=1e-5))

    q = rng.normal(size=(4, 16))
    k = rng.normal(size=(8, 16))
    v = rng.normal(size=(8, 8))
    q4 = np.pad(q, ((0, 0), (0, 48)))
    k4 = np.pad(k, ((0, 0), (0, 48)))
    checks['attn_scale'] = bool(np.allclose(attn_fn(q, k, v), attn_fn(2.0 * q4, k4, v), atol=1e-5))

    failed = [k for k, v in checks.items() if not v]
    return {'passed': len(failed) == 0, 'checks': checks, 'failed': failed}

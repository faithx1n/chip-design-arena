"""负例 2：Attention 只查常数 V 与置换不变性，漏检 1/sqrt(d) 缩放缺失。"""

import numpy as np


def run_invariant_checks(rope_fn, softmax_fn, attn_fn) -> dict:
    rng = np.random.default_rng(2)
    checks = {}

    x = rng.normal(size=(6, 16))
    pos = np.array([1, 3, 5, 9, 17, 33], dtype=np.int64)
    y = np.asarray(rope_fn(x, pos), dtype=np.float64)
    h = 8
    checks['rope_pair_norm'] = bool(np.all(np.isfinite(y)) and np.allclose(
        y[:, :h] ** 2 + y[:, h:] ** 2, x[:, :h] ** 2 + x[:, h:] ** 2, atol=1e-5
    ))

    z = rng.normal(size=(4, 10))
    p0 = np.asarray(softmax_fn(z), dtype=np.float64)
    p1 = np.asarray(softmax_fn(z + 1000.0), dtype=np.float64)
    checks['softmax_shift'] = bool(np.all(np.isfinite(p1)) and np.allclose(p0, p1, atol=1e-5))

    q = rng.normal(size=(3, 16))
    k = rng.normal(size=(6, 16))
    v = np.ones((6, 8)) * 3.5
    o = np.asarray(attn_fn(q, k, v), dtype=np.float64)
    checks['attn_const_v'] = bool(np.allclose(o, 3.5, atol=1e-5))

    failed = [k for k, v in checks.items() if not v]
    return {'passed': len(failed) == 0, 'checks': checks, 'failed': failed}

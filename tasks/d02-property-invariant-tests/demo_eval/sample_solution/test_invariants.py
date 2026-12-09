"""参考解：d02-property-invariant-tests 极简纯代数不变量测试套件（零闭式参考函数依赖）。"""

import numpy as np


def run_invariant_checks(rope_fn, softmax_fn, attn_fn) -> dict:
    def _ok(fn):
        try:
            return bool(fn())
        except Exception:
            return False

    def chk_rope():
        y = np.asarray(rope_fn(np.array([[1.0, 0.0, 0.5, 0.0]]), np.array([1])), float)
        return (
            y.shape == (1, 4)
            and np.isfinite(y).all()
            and abs(y[0, 1]) < 1e-6
            and abs(y[0, 3]) < 1e-6
            and abs(y[0, 2]) > 1e-4
            and abs(y[0, 0] ** 2 + y[0, 2] ** 2 - 1.25) < 1e-6
        )

    def chk_softmax():
        p = np.asarray(softmax_fn(np.array([[1000.0, 1001.0]])), float)
        return p.shape == (1, 2) and np.isfinite(p).all() and abs(p.sum() - 1.0) < 1e-6 and (p >= 0).all()

    def chk_attn():
        v = np.array([[1.0], [0.0]])
        o1 = attn_fn(np.array([[1.0]]), v, v)
        o2 = attn_fn(np.array([[2.0, 0.0, 0.0, 0.0]]), np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0]]), v)
        return np.isfinite(o1).all() and np.isfinite(o2).all() and np.allclose(o1, o2, atol=1e-6)

    checks = {'rope': _ok(chk_rope), 'softmax': _ok(chk_softmax), 'attn': _ok(chk_attn)}
    failed = [k for k, ok in checks.items() if not ok]
    return {'passed': not failed, 'checks': checks, 'failed': failed}

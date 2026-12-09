"""无 Oracle 数学不变量与数值统计偏差审计工具（零微架构依赖，防 RNE 退化为截断等隐性偏差）。"""

from __future__ import annotations

import math
from typing import Any, Sequence


def _to_floats(vals: Sequence[float]) -> list[float]:
    return [float(x) for x in vals]


def audit_zero_identity(outputs: Sequence[float], *, max_abs_tol: float = 0.0) -> dict[str, Any]:
    """零输入恒等性检查：零激励输出幅值不得超过 max_abs_tol。"""
    arr = _to_floats(outputs)
    worst = max((abs(x) for x in arr), default=0.0)
    ok = (not any(math.isnan(x) or math.isinf(x) for x in arr)) and (worst <= max_abs_tol)
    return {
        'ok': ok,
        'max_abs_err': round(worst, 8),
        'tol': max_abs_tol,
        'count': len(arr),
    }


def audit_linear_homogeneity(
    base_outputs: Sequence[float],
    scaled_outputs: Sequence[float],
    *,
    scale: float = 2.0,
    rel_tol: float = 1e-2,
    abs_tol: float = 1e-3,
) -> dict[str, Any]:
    """齐次线性不变量检查：f(alpha * x) ≈ alpha * f(x)（排除饱和/下溢边界后校验）。"""
    a = _to_floats(base_outputs)
    b = _to_floats(scaled_outputs)
    if len(a) != len(b):
        return {'ok': False, 'error': f'length mismatch: {len(a)} vs {len(b)}'}
    worst_abs = 0.0
    worst_rel = 0.0
    ok = True
    for x, y in zip(a, b):
        if math.isnan(x) or math.isnan(y) or math.isinf(x) or math.isinf(y):
            ok = False
            continue
        exp = scale * x
        ae = abs(y - exp)
        re = ae / max(abs(exp), 1e-12)
        worst_abs = max(worst_abs, ae)
        worst_rel = max(worst_rel, re)
        if ae > abs_tol and re > rel_tol:
            ok = False
    return {
        'ok': ok,
        'scale': scale,
        'max_abs_err': round(worst_abs, 8),
        'max_rel_err': round(worst_rel, 8),
        'count': len(a),
    }


def audit_permutation_invariance(
    outputs_a: Sequence[float],
    outputs_b: Sequence[float],
    *,
    max_abs_tol: float = 1e-3,
) -> dict[str, Any]:
    """置换不变性检查：对交换/重排等价输入后输出一致性的无 Oracle 审计。"""
    a = _to_floats(outputs_a)
    b = _to_floats(outputs_b)
    if len(a) != len(b):
        return {'ok': False, 'error': f'length mismatch: {len(a)} vs {len(b)}'}
    worst = max((abs(x - y) for x, y in zip(a, b)), default=0.0)
    ok = all(not (math.isnan(x) or math.isnan(y)) for x, y in zip(a, b)) and worst <= max_abs_tol
    return {'ok': ok, 'max_abs_err': round(worst, 8), 'tol': max_abs_tol, 'count': len(a)}


def audit_gain_and_bias(
    actual: Sequence[float],
    expected: Sequence[float],
    *,
    max_gain_err: float = 5e-4,
    max_bias_err: float = 1e-3,
    max_abs_err: float | None = None,
) -> dict[str, Any]:
    """高精度线性回归增益/偏置审计（专抓 RNE 退化为截断、符号偏置、系统性尺度漂移）。

    对 `(expected, actual)` 拟合 `actual ≈ gain * expected + bias`：
      - `gain_err = |gain - 1.0|`
      - `bias_err = |mean(actual - expected)|`
      - 截断舍入会在随机正负/单侧样本上引入系统性 `bias_err` 或 `gain_err` 漂移。
    """
    act = _to_floats(actual)
    exp = _to_floats(expected)
    n = len(exp)
    if n == 0 or len(act) != n:
        return {'ok': False, 'error': f'invalid lengths: actual={len(act)} expected={n}'}
    if any(math.isnan(x) or math.isinf(x) for x in act + exp):
        return {'ok': False, 'error': 'NaN or Inf detected'}

    diffs = [a - e for a, e in zip(act, exp)]
    mean_e = sum(exp) / n
    mean_a = sum(act) / n
    mean_bias = sum(diffs) / n
    abs_bias = abs(mean_bias)
    worst_abs = max(abs(d) for d in diffs)
    rmse = math.sqrt(sum(d * d for d in diffs) / n)

    var_e = sum((e - mean_e) ** 2 for e in exp)
    if var_e > 1e-18:
        cov = sum((e - mean_e) * (a - mean_a) for e, a in zip(exp, act))
        gain = cov / var_e
    else:
        gain = 1.0
    gain_err = abs(gain - 1.0)

    ok = (gain_err <= max_gain_err) and (abs_bias <= max_bias_err)
    if max_abs_err is not None and worst_abs > max_abs_err:
        ok = False
    return {
        'ok': ok,
        'count': n,
        'gain': round(gain, 8),
        'gain_err': round(gain_err, 8),
        'mean_bias': round(mean_bias, 8),
        'abs_bias': round(abs_bias, 8),
        'max_abs_err': round(worst_abs, 8),
        'rmse': round(rmse, 8),
        'thresholds': {
            'max_gain_err': max_gain_err,
            'max_bias_err': max_bias_err,
            'max_abs_err': max_abs_err,
        },
    }

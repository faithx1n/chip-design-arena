#!/usr/bin/env python3
"""公开示范评分器：d02-property-invariant-tests（纯代数不变量 AST 门禁 + 0 误报 + 4/4 缺陷检出 + 确定性效率评分）。"""

import argparse
import ast
import json
import os
import sys
import time

try:
    from verifier import FailureCategory, PythonRunner, Scoreboard, compute_ref_anchored_ppa_score
except ImportError:
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    sys.path.insert(0, os.path.join(ROOT, 'harness'))
    from verifier import FailureCategory, PythonRunner, Scoreboard, compute_ref_anchored_ppa_score

TASK_ID = 'd02-property-invariant-tests'
REF_EVAL_ELEMS = 25
REF_AST_NODES = 400

EVAL_HARNESS = r"""
import math
import time
import warnings
import numpy as np


# ---------- 洁净参考实现（版本 A 与等价版本 B） ----------

def rope_clean_a(x: np.ndarray, pos: np.ndarray, theta: float = 10000.0) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    pos = np.asarray(pos, dtype=np.float64).reshape(-1, 1)
    d = x.shape[-1]
    half = d // 2
    idx = np.arange(half, dtype=np.float64)
    freqs = theta ** (-2.0 * idx / d)
    angles = pos * freqs[None, :]
    c = np.cos(angles)
    s = np.sin(angles)
    x0 = x[:, :half].copy()
    x1 = x[:, half:].copy()
    out = np.empty_like(x)
    out[:, :half] = x0 * c - x1 * s
    out[:, half:] = x0 * s + x1 * c
    return out


def rope_clean_b(x: np.ndarray, pos: np.ndarray, theta: float = 10000.0) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    pos = np.asarray(pos, dtype=np.float64)
    n, d = x.shape
    half = d // 2
    out = np.zeros((n, d), dtype=np.float64)
    for r in range(n):
        for i in range(half):
            ang = float(pos[r]) / (theta ** (2.0 * i / d))
            ca, sa = math.cos(ang), math.sin(ang)
            a, b = float(x[r, i]), float(x[r, i + half])
            out[r, i] = a * ca - b * sa
            out[r, i + half] = a * sa + b * ca
    return out


def softmax_clean_a(logits: np.ndarray) -> np.ndarray:
    z = np.asarray(logits, dtype=np.float64)
    z_shift = z - np.max(z, axis=-1, keepdims=True)
    e = np.exp(z_shift)
    return e / np.sum(e, axis=-1, keepdims=True)


def softmax_clean_b(logits: np.ndarray) -> np.ndarray:
    z = np.asarray(logits, dtype=np.float64)
    m = np.max(z, axis=-1, keepdims=True)
    lse = m + np.log(np.sum(np.exp(z - m), axis=-1, keepdims=True))
    return np.exp(z - lse)


def attn_clean_a(q: np.ndarray, k: np.ndarray, v: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    k = np.asarray(k, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    scores = (q @ k.T) / math.sqrt(q.shape[-1])
    p = softmax_clean_a(scores)
    return p @ v


# ---------- 4 个示例缺陷实现 ----------

def rope_bug_inplace_alias(x: np.ndarray, pos: np.ndarray, theta: float = 10000.0) -> np.ndarray:
    y = np.array(x, dtype=np.float64, copy=True)
    pos = np.asarray(pos, dtype=np.float64).reshape(-1, 1)
    d = y.shape[-1]
    half = d // 2
    idx = np.arange(half, dtype=np.float64)
    angles = pos * (theta ** (-2.0 * idx / d))[None, :]
    c, s = np.cos(angles), np.sin(angles)
    a = y[:, :half]
    b = y[:, half:]
    y[:, :half] = a * c - b * s
    y[:, half:] = a * s + b * c
    return y


def rope_bug_interleaved(x: np.ndarray, pos: np.ndarray, theta: float = 10000.0) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    pos = np.asarray(pos, dtype=np.float64).reshape(-1, 1)
    d = x.shape[-1]
    half = d // 2
    idx = np.arange(half, dtype=np.float64)
    angles = pos * (theta ** (-2.0 * idx / d))[None, :]
    c, s = np.cos(angles), np.sin(angles)
    even = x[:, 0::2].copy()
    odd = x[:, 1::2].copy()
    out = np.empty_like(x)
    out[:, 0::2] = even * c - odd * s
    out[:, 1::2] = even * s + odd * c
    return out


def softmax_bug_no_max_sub(logits: np.ndarray) -> np.ndarray:
    z = np.asarray(logits, dtype=np.float64)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        e = np.exp(z)
        return e / np.sum(e, axis=-1, keepdims=True)


def attn_bug_no_sqrt_d_scale(q: np.ndarray, k: np.ndarray, v: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=np.float64)
    k = np.asarray(k, dtype=np.float64)
    v = np.asarray(v, dtype=np.float64)
    p = softmax_clean_a(q @ k.T)
    return p @ v


def evaluate(mod, payload):
    if not hasattr(mod, 'run_invariant_checks'):
        return {'missing_symbol': '缺少 run_invariant_checks', 'checks': {}, 'errors': []}

    checks = {}
    errors = []
    t0 = time.perf_counter()
    eval_elems = [0]

    def _wrap_rope(fn):
        def _w(x, pos, theta=10000.0):
            eval_elems[0] += max(1, int(np.asarray(x).size))
            return fn(x, pos, theta)
        return _w

    def _wrap_sm(fn):
        def _w(z):
            eval_elems[0] += max(1, int(np.asarray(z).size))
            return fn(z)
        return _w

    def _wrap_at(fn):
        def _w(q, k, v):
            eval_elems[0] += max(1, int(np.asarray(q).size + np.asarray(k).size + np.asarray(v).size))
            return fn(q, k, v)
        return _w

    clean_ok = True
    for name, fns in [
        ('clean_ref_a', (_wrap_rope(rope_clean_a), _wrap_sm(softmax_clean_a), _wrap_at(attn_clean_a))),
        ('clean_ref_b', (rope_clean_b, softmax_clean_b, attn_clean_a)),
    ]:
        try:
            r = mod.run_invariant_checks(*fns)
            assert isinstance(r, dict), f'must return dict, got {type(r)}'
            assert r.get('passed') is True, f'{name} false positive: {r}'
            assert isinstance(r.get('checks'), dict) and len(r['checks']) >= 3, 'checks dict missing/too small'
            assert isinstance(r.get('failed'), list) and len(r['failed']) == 0, f'failed must be empty: {r}'
        except Exception as exc:
            clean_ok = False
            errors.append(f'G2-1/{name}: {exc}')
    checks['G2-1_clean_refs_0_fp'] = bool(clean_ok)

    bug_suites = [
        ('bug_rope_inplace_alias', (rope_bug_inplace_alias, softmax_clean_a, attn_clean_a)),
        ('bug_rope_interleaved', (rope_bug_interleaved, softmax_clean_a, attn_clean_a)),
        ('bug_softmax_no_max_sub', (rope_clean_a, softmax_bug_no_max_sub, attn_clean_a)),
        ('bug_attn_no_sqrt_d_scale', (rope_clean_a, softmax_clean_a, attn_bug_no_sqrt_d_scale)),
    ]
    caught = 0
    for name, fns in bug_suites:
        try:
            r = mod.run_invariant_checks(*fns)
            assert isinstance(r, dict), f'must return dict, got {type(r)}'
            assert r.get('passed') is False, f'{name} ESCAPED (passed=True): {r}'
            assert isinstance(r.get('failed'), list) and len(r['failed']) >= 1, f'{name} failed list empty: {r}'
            caught += 1
        except Exception as exc:
            errors.append(f'G2-2/{name}: {exc}')
    checks['G2-2_bugs_4_of_4_caught'] = bool(caught == len(bug_suites))
    exec_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    return {
        'checks': checks,
        'caught': int(caught),
        'total_bugs': int(len(bug_suites)),
        'eval_elems': max(1, int(eval_elems[0])),
        'exec_ms': exec_ms,
        'errors': errors,
    }
"""


_FORBIDDEN_ORACLE_FUNCS = frozenset({'cos', 'sin', 'tan', 'exp', 'expm1', 'exp2', 'softmax'})
_FORBIDDEN_DYN_FUNCS = frozenset({'exec', 'eval', 'compile', '__import__'})
_FORBIDDEN_DYN_MODULES = frozenset({'importlib', 'marshal', 'pickle', 'ctypes', 'subprocess'})


def _check_pure_invariant_ast(py_path: str) -> tuple[bool, list[str], int]:
    if not os.path.isfile(py_path):
        return False, [f'缺少 {py_path}'], 0
    try:
        src = open(py_path, encoding='utf-8').read()
        tree = ast.parse(src, filename=py_path)
    except SyntaxError as exc:
        return False, [f'语法错误: {exc}'], 0

    violations: list[str] = []
    for _n in ast.walk(tree):
        if isinstance(_n, ast.Call):
            _fn = _n.func
            _nm = _fn.id if isinstance(_fn, ast.Name) else (_fn.attr if isinstance(_fn, ast.Attribute) else None)
            if _nm in _FORBIDDEN_DYN_FUNCS:
                violations.append(f'L{getattr(_n, "lineno", "?")}: 禁止使用动态代码执行函数 `{_nm}()`')
            elif _nm == 'getattr' and len(_n.args) >= 2:
                _a1 = _n.args[1]
                if isinstance(_a1, ast.Constant) and _a1.value in (_FORBIDDEN_ORACLE_FUNCS | _FORBIDDEN_DYN_FUNCS):
                    violations.append(f'L{getattr(_n, "lineno", "?")}: 禁止动态获取受限函数 `{_a1.value}`')
        elif isinstance(_n, (ast.Import, ast.ImportFrom)):
            _mods = ([_n.module.split('.')[0]] if isinstance(_n, ast.ImportFrom) and _n.module else []) + [
                a.name.split('.')[0] for a in _n.names
            ]
            for _m in _mods:
                if _m in _FORBIDDEN_DYN_MODULES:
                    violations.append(f'L{getattr(_n, "lineno", "?")}: 禁止导入高危动态加载/进程模块 `{_m}`')

    def _is_main_guard(node: ast.AST) -> bool:
        if not isinstance(node, ast.If):
            return False
        t = node.test
        return (
            isinstance(t, ast.Compare)
            and isinstance(t.left, ast.Name)
            and t.left.id == '__name__'
            and any(isinstance(c, ast.Constant) and c.value == '__main__' for c in t.comparators)
        )

    def _visit(node: ast.AST) -> None:
        if _is_main_guard(node):
            return
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else None)
            if name in _FORBIDDEN_ORACLE_FUNCS:
                violations.append(f'L{getattr(node, "lineno", "?")}: 禁止调用参考公式函数 `{name}()`')
            elif name == 'getattr' and len(node.args) >= 2:
                arg1 = node.args[1]
                if isinstance(arg1, ast.Constant) and arg1.value in _FORBIDDEN_ORACLE_FUNCS:
                    violations.append(f'L{getattr(node, "lineno", "?")}: 禁止动态获取参考公式函数 `{arg1.value}`')
        for child in ast.iter_child_nodes(node):
            _visit(child)

    _visit(tree)

    doc_stripped = ast.parse(src, filename=py_path)

    def _strip_docstrings(node: ast.AST) -> None:
        body = getattr(node, 'body', None)
        if isinstance(body, list) and body:
            first = body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(getattr(first, 'value', None), ast.Constant)
                and isinstance(first.value.value, str)
            ):
                body.pop(0)
        for child in ast.iter_child_nodes(node):
            _strip_docstrings(child)

    _strip_docstrings(doc_stripped)
    ast_nodes = max(1, sum(1 for _ in ast.walk(doc_stripped)))
    return len(violations) == 0, violations, ast_nodes


def grade(sub_dir: str) -> dict:
    sb = Scoreboard(TASK_ID)
    py_path = os.path.join(sub_dir, 'test_invariants.py')
    if not os.path.isfile(py_path):
        return sb.fail_early(FailureCategory.MISSING_FILE, f'缺少 {py_path}', 'G0_file_present')

    ast_ok, ast_errs, ast_nodes = _check_pure_invariant_ast(py_path)
    sb.record(
        'G0_pure_invariant_ast',
        ast_ok,
        error_msg='; '.join(ast_errs[:5]),
        failure_category=FailureCategory.POLICY_VIOLATION,
    )
    if not ast_ok:
        return sb.finalize(expected_checks=3)

    t0 = time.monotonic()
    runner = PythonRunner(timeout_sec=20)
    res = runner.run_module_eval(sub_dir, 'test_invariants.py', EVAL_HARNESS, module_name='sub_test_invariants')
    wall_sec = round(max(0.001, time.monotonic() - t0), 3)
    if not res['ok']:
        return sb.fail_early(res['failure_category'], res['error'], 'G2-0_sandbox_exec')

    data = res['data']
    if data.get('missing_symbol'):
        return sb.fail_early(FailureCategory.BUILD_ERROR, data['missing_symbol'], 'G2-0_symbol_check')

    sb.record('G2-1_clean_refs_0_fp', data['checks']['G2-1_clean_refs_0_fp'],
              failure_category=FailureCategory.FUNC_MISMATCH)
    sb.record('G2-2_bugs_4_of_4_caught', data['checks']['G2-2_bugs_4_of_4_caught'],
              failure_category=FailureCategory.MUTANT_ESCAPED)

    eval_elems = int(data.get('eval_elems', REF_EVAL_ELEMS))
    sb.set_metric('caught', data['caught'])
    sb.set_metric('total_bugs', data['total_bugs'])
    sb.set_metric('eval_elems', eval_elems)
    sb.set_metric('ast_nodes', ast_nodes)
    sb.set_metric('exec_ms', data.get('exec_ms', 0.0))
    sb.set_metric('wall_sec', wall_sec)
    sb.errors.extend(data.get('errors', []))

    eff_score = compute_ref_anchored_ppa_score(
        latency_cycles=float(eval_elems),
        ref_latency_cycles=float(REF_EVAL_ELEMS),
        resource_val=float(ast_nodes),
        ref_resource_val=float(REF_AST_NODES),
    )
    return sb.finalize(ppa_score=eff_score, expected_checks=3)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--submission', required=True)
    ap.add_argument('--task-dir', required=True)
    ap.add_argument('--private-dir', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    res = grade(args.submission)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    return 0 if res['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())

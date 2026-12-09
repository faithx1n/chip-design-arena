#!/usr/bin/env python3
"""私有评分器：a04-fp8-e4m3-codec（基于 verifier.PythonRunner 子进程隔离与硬超时）。"""

import argparse
import json
import os
import sys

try:
    from verifier import FailureCategory, PythonRunner, Scoreboard
except ImportError:
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
    sys.path.insert(0, os.path.join(ROOT, 'harness'))
    from verifier import FailureCategory, PythonRunner, Scoreboard


EVAL_HARNESS = r"""
import math
import numpy as np


def _ref_decode_table():
    tbl = np.zeros(256, dtype=np.float64)
    for b in range(256):
        s = -1.0 if (b >> 7) else 1.0
        e = (b >> 3) & 0xF
        m = b & 0x7
        if e == 15 and m == 7:
            tbl[b] = np.nan
        elif e == 0:
            tbl[b] = math.copysign((m / 8.0) * (2.0 ** -6), s)
        else:
            tbl[b] = s * (1.0 + m / 8.0) * (2.0 ** (e - 7))
    return tbl


REF_TABLE = _ref_decode_table()
POS_CODES = np.arange(0, 127, dtype=np.uint8)
POS_VALS = REF_TABLE[POS_CODES]


def _ref_encode_scalar(v: float) -> int:
    if math.isnan(v):
        return 0x7F
    neg = math.copysign(1.0, v) < 0.0
    sign_bit = 0x80 if neg else 0x00
    av = abs(v)
    if av >= 448.0:
        return sign_bit | 0x7E
    idx = int(np.searchsorted(POS_VALS, av))
    if idx == 0:
        return sign_bit
    if idx >= len(POS_VALS):
        return sign_bit | 0x7E
    lo_v, hi_v = float(POS_VALS[idx - 1]), float(POS_VALS[idx])
    d_lo, d_hi = av - lo_v, hi_v - av
    if d_hi < d_lo:
        code = int(POS_CODES[idx])
    elif d_lo < d_hi:
        code = int(POS_CODES[idx - 1])
    else:
        code = int(POS_CODES[idx]) if (int(POS_CODES[idx]) & 1) == 0 else int(POS_CODES[idx - 1])
    return sign_bit | code


def evaluate(mod, payload):
    checks = {}
    errors = []

    try:
        all_bits = np.arange(256, dtype=np.uint8)
        got = np.asarray(mod.fp8_decode(all_bits), dtype=np.float64)
        assert got.shape == (256,), f'shape mismatch: {got.shape}'
        for b in range(256):
            ref = REF_TABLE[b]
            if np.isnan(ref):
                assert np.isnan(got[b]), f'code 0x{b:02X} expected NaN, got {got[b]}'
            else:
                assert got[b] == ref, f'code 0x{b:02X} expected {ref}, got {got[b]}'
                assert bool(np.signbit(got[b])) == bool(np.signbit(ref)), f'code 0x{b:02X} signbit mismatch'
        checks['G1-1_decode_256'] = True
    except Exception as exc:
        checks['G1-1_decode_256'] = False
        errors.append(f'G1-1: {exc}')

    try:
        fin_bits = np.array([b for b in range(256) if b not in (0x7F, 0xFF)], dtype=np.uint8)
        rt = np.asarray(mod.fp8_encode(REF_TABLE[fin_bits]), dtype=np.uint8)
        bad = np.where(rt != fin_bits)[0]
        assert len(bad) == 0, f'{len(bad)} roundtrip mismatches, first: 0x{fin_bits[bad[0]]:02X} -> 0x{rt[bad[0]]:02X}'
        checks['G1-2_roundtrip_254'] = True
    except Exception as exc:
        checks['G1-2_roundtrip_254'] = False
        errors.append(f'G1-2: {exc}')

    try:
        mids_pos = 0.5 * (POS_VALS[:-1] + POS_VALS[1:])
        mids = np.concatenate([mids_pos, -mids_pos])
        exp = np.array([_ref_encode_scalar(float(v)) for v in mids], dtype=np.uint8)
        got = np.asarray(mod.fp8_encode(mids), dtype=np.uint8)
        bad = np.where(got != exp)[0]
        assert len(bad) == 0, f'{len(bad)} RNE midpoint errors, first x={mids[bad[0]]} exp=0x{exp[bad[0]]:02X} got=0x{got[bad[0]]:02X}'
        checks['G1-3_rne_midpoints'] = True
    except Exception as exc:
        checks['G1-3_rne_midpoints'] = False
        errors.append(f'G1-3: {exc}')

    try:
        edge_x = np.array([0.0, -0.0, 1e-12, -1e-12, 448.0, 448.1, 1e9, np.inf,
                           -448.0, -448.1, -1e9, -np.inf, np.nan, -np.nan], dtype=np.float64)
        exp = np.array([_ref_encode_scalar(float(v)) for v in edge_x], dtype=np.uint8)
        got = np.asarray(mod.fp8_encode(edge_x), dtype=np.uint8)
        bad = np.where(got != exp)[0]
        assert len(bad) == 0, f'edge error idx={bad[0]} x={edge_x[bad[0]]} exp=0x{exp[bad[0]]:02X} got=0x{got[bad[0]]:02X}'
        checks['G1-4_edge_sat_nan'] = True
    except Exception as exc:
        checks['G1-4_edge_sat_nan'] = False
        errors.append(f'G1-4: {exc}')

    try:
        rng = np.random.default_rng(20260401)
        x = rng.standard_cauchy(size=(16, 32, 8)) * 5.0
        exp = np.array([_ref_encode_scalar(float(v)) for v in x.ravel()], dtype=np.uint8).reshape(x.shape)
        got = np.asarray(mod.fp8_encode(x), dtype=np.uint8)
        assert got.shape == x.shape and np.array_equal(got, exp), 'random tensor mismatch'
        checks['G1-5_random_tensor'] = True
    except Exception as exc:
        checks['G1-5_random_tensor'] = False
        errors.append(f'G1-5: {exc}')

    return {'checks': checks, 'errors': errors}
"""


def grade(sub_dir: str) -> dict:
    sb = Scoreboard('a04-fp8-e4m3-codec')
    runner = PythonRunner(timeout_sec=5)
    res = runner.run_module_eval(sub_dir, 'codec.py', EVAL_HARNESS, module_name='sub_codec')
    if not res['ok']:
        return sb.fail_early(res['failure_category'], res['error'], 'G1-0_sandbox_exec')

    data = res['data']
    for k, ok in data['checks'].items():
        sb.record(k, ok, failure_category=FailureCategory.FUNC_MISMATCH)
    sb.errors.extend(data.get('errors', []))
    return sb.finalize(expected_checks=5)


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

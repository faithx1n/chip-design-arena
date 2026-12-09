#!/usr/bin/env python3
"""公开 Demo 评分器：h02-sincos-exp-dpv（基于 verifier.FormalRunner：禁 assume + 精确反例检出判定 + REF 锚定连续评分）。"""

import argparse
import json
import os
import re
import sys

try:
    from verifier import FormalRunner, compute_ref_anchored_ppa_score
    from verifier.runners.formal_runner import count_sv_clauses, strip_sv_comments
except ImportError:
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    sys.path.insert(0, os.path.join(ROOT, 'harness'))
    from verifier import FormalRunner, compute_ref_anchored_ppa_score
    from verifier.runners.formal_runner import count_sv_clauses, strip_sv_comments


REF_PROP_CLAUSES = 20
REF_PROVE_SEC = 1.00

MUTANTS = {
    'mut_x0_wrong': (
        "6'd0:  lut_val = 16'd32768;",
        "6'd0:  lut_val = 16'd32767;",
    ),
    'mut_non_monotonic': (
        "6'd16: lut_val = 16'd4435;",
        "6'd16: lut_val = 16'd5200;",
    ),
    'mut_underflow_wrap': (
        "y_out = lut_val;",
        "y_out = (x_in >= 8'd64) ? (lut_val - 16'd16) : lut_val;",
    ),
}


def _count_sv_clauses(prop_src: str) -> int:
    return count_sv_clauses(prop_src)



def grade(sub_dir: str, task_dir: str) -> dict:
    runner = FormalRunner(engine='smtbmc bitwuzla', timeout_sec=60)
    res = runner.grade_sby_task(
        task_id='h02-sincos-exp-dpv',
        sub_dir=sub_dir,
        prop_filename='dpv_exp.sv',
        dut_sv_path=os.path.join(task_dir, 'starter', 'exp_lut_unit.sv'),
        dut_module='exp_lut_unit',
        top_module='dpv_exp',
        mutants=MUTANTS,
        mode='bmc',
        depth=1,
        forbid_assume=True,
    )
    prop_sv = os.path.join(sub_dir, 'dpv_exp.sv')
    if os.path.isfile(prop_sv) and isinstance(res.get('metrics'), dict):
        prop_clauses = max(1, _count_sv_clauses(open(prop_sv, encoding='utf-8', errors='replace').read()))
        res['metrics']['prop_clauses'] = prop_clauses
        if res.get('passed'):
            prove_sec = float(res['metrics'].get('prove_wall_sec', REF_PROVE_SEC))
            score = compute_ref_anchored_ppa_score(
                area_um2=float(prop_clauses),
                ref_area_um2=float(REF_PROP_CLAUSES),
                resource_val=max(REF_PROVE_SEC, prove_sec),
                ref_resource_val=REF_PROVE_SEC,
            )
            res['score'] = round(float(score), 2)
            res['reward'] = round(res['score'] / 100.0, 4)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--submission', required=True)
    ap.add_argument('--task-dir', required=True)
    ap.add_argument('--private-dir', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    res = grade(args.submission, args.task_dir)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    return 0 if res['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""私有评分器：c06-multi-frontend-synth（基于 verifier.RtlRunner：Policy + Verilator strict_wall + Yosys read_verilog -defer -sv 0-Latch + cocotb）。"""

import argparse
from dataclasses import replace
import json
import os
import re
import sys

try:
    from verifier import FailureCategory, RtlRunner, Scoreboard, ToolContract, compute_ref_anchored_ppa_score
except ImportError:
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    sys.path.insert(0, os.path.join(ROOT, 'harness'))
    from verifier import FailureCategory, RtlRunner, Scoreboard, ToolContract, compute_ref_anchored_ppa_score

REF_YOSYS_CELLS = 241.0


def _parse_yosys_cells(stdout: str) -> int | None:
    m1 = re.findall(r'Number of cells:\s*(\d+)', stdout)
    if m1:
        return int(m1[-1])
    m2 = re.findall(r'^\s*(\d+)\s+cells\s*$', stdout, re.M)
    if m2:
        return int(m2[-1])
    return None



_EVAL_SEEDS = [20260101]  # Public demo deterministic seed

COCOTB_TEST = (r"""
import numpy as np
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer


def ref_op(mode: int, a: int, b: int):
    if mode == 0:
        s = a + b
        if s > 32767:
            return 32767, 1
        if s < -32768:
            return -32768, 1
        return s, 0
    elif mode == 1:
        d = a - b
        if d > 32767:
            return 32767, 1
        if d < -32768:
            return -32768, 1
        return d, 0
    elif mode == 2:
        return (a + b) >> 1, 0
    else:
        return max(a, b), 0


@cocotb.test()
async def test_synth_clean_unit(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit='ns').start())

    dut.rst_n.value = 0
    dut.in_valid.value = 0
    dut.mode.value = 0
    dut.a.value = 0
    dut.b.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
        await Timer(1, unit='ns')
        assert int(dut.out_valid.value) == 0, 'out_valid must be 0 during reset'

    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    directed = [
        (0, 30000, 10000),
        (0, -30000, -10000),
        (0, 32767, 0),
        (0, 32767, 1),
        (0, -32768, 0),
        (0, -32768, -1),
        (1, 30000, -10000),
        (1, -30000, 10000),
        (1, -32768, 1),
        (1, 32767, -1),
        (1, 1234, 1234),
        (2, -3, 0),
        (2, 32767, 32767),
        (2, -32768, -32768),
        (2, -32768, 32767),
        (3, -100, 50),
        (3, 50, -100),
        (3, -32768, -32767),
        (3, 32767, -32768),
    ]

    rng = np.random.default_rng(__HELDOUT_SEED_0__)
    for _ in range(200):
        m = int(rng.integers(0, 4))
        a = int(rng.integers(-32768, 32768))
        b = int(rng.integers(-32768, 32768))
        directed.append((m, a, b))

    for idx, (m, a, b) in enumerate(directed):
        if idx % 11 == 3:
            dut.in_valid.value = 0
            await RisingEdge(dut.clk)
            await Timer(1, unit='ns')
            assert int(dut.out_valid.value) == 0, 'bubble must clear out_valid'

        dut.in_valid.value = 1
        dut.mode.value = m
        dut.a.value = a & 0xFFFF
        dut.b.value = b & 0xFFFF
        await RisingEdge(dut.clk)
        await Timer(1, unit='ns')

        exp_y, exp_sat = ref_op(m, a, b)
        assert int(dut.out_valid.value) == 1, f'idx={idx}: expected out_valid=1'
        got_y = dut.y.value.to_signed()
        got_sat = int(dut.sat_flag.value)
        assert got_y == exp_y, f'mode={m} a={a} b={b}: y got={got_y} exp={exp_y}'
        assert got_sat == exp_sat, f'mode={m} a={a} b={b}: sat got={got_sat} exp={exp_sat}'
""").replace('__HELDOUT_SEED_0__', str(_EVAL_SEEDS[0]))


def grade(sub_dir: str, task_dir: str | None = None) -> dict:
    sb = Scoreboard('c06-multi-frontend-synth')
    sv = os.path.join(sub_dir, 'synth_clean_unit.sv')
    if not os.path.isfile(sv):
        return sb.fail_early(FailureCategory.MISSING_FILE, f'缺少 {sv}', 'G0_file_present')

    # 本题专项考察 Verilator -Wall（strict_wall，不放行位宽/未用信号告警）与 Yosys read_verilog -defer -sv
    contract = replace(
        ToolContract.from_task_json(task_dir),
        lint_profile='strict_wall',
        yosys_defer=True,
    )
    runner = RtlRunner(contract)

    pol_ok, pol_errs = runner.check_policy(sub_dir)
    sb.record(
        'G0_rtl_policy',
        pol_ok,
        error_msg='; '.join(pol_errs),
        failure_category=FailureCategory.POLICY_VIOLATION,
    )
    if not pol_ok:
        return sb.finalize()

    lint_ok, lint_log = runner.run_lint([sv], 'synth_clean_unit')
    sb.record(
        'G1_verilator_lint',
        lint_ok,
        error_msg=f'Lint failed: {lint_log}',
        failure_category=FailureCategory.LINT_ERROR,
    )

    ys = runner.run_yosys([sv], 'synth_clean_unit', run_abc_ltp=True)
    sb.record(
        'G1_yosys_defer_sv_no_latch',
        ys['ok'],
        error_msg=f'Yosys -defer -sv synth failed: {ys["log"]}',
        failure_category=ys['failure_category'],
    )
    yosys_cells = _parse_yosys_cells(ys.get('stdout', ''))
    if yosys_cells is not None:
        sb.set_metric('yosys_cells', yosys_cells)

    sim = runner.run_sim([sv], 'synth_clean_unit', COCOTB_TEST, sim='verilator')
    sb.record(
        'G2_synth_clean_func',
        sim['ok'],
        error_msg=f'Sim failed: {sim["log"]}',
        failure_category=sim['failure_category'],
    )

    ppa_score = (
        compute_ref_anchored_ppa_score(
            resource_val=float(yosys_cells),
            ref_resource_val=REF_YOSYS_CELLS,
            base_score=60.0,
        )
        if (all(sb.checks.values()) and yosys_cells is not None) else 0.0
    )
    return sb.finalize(ppa_score=ppa_score, expected_checks=4)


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

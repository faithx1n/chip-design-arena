#!/usr/bin/env python3
"""私有评分器：e10-cross-frontend-clean（基于 verifier.RtlRunner strict_wall + Yosys -defer -sv 0-Latch + cocotb）。"""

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

REF_YOSYS_CELLS = 201.0


def _parse_yosys_cells(stdout: str) -> int | None:
    m1 = re.findall(r'Number of cells:\s*(\d+)', stdout)
    if m1:
        return int(m1[-1])
    m2 = re.findall(r'^\s*(\d+)\s+cells\s*$', stdout, re.M)
    if m2:
        return int(m2[-1])
    return None



COCOTB_TB = r"""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

def clamp(x):
    return max(-2048, min(2047, x))

@cocotb.test()
async def test_dirty_fsm_clean(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit='ns').start())
    dut.rst_n.value = 0
    dut.in_valid.value = 0
    dut.in_clear.value = 0
    dut.in_val.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
        assert int(dut.out_valid.value) == 0
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    seq = [
        (1, 0, 500),
        (1, 0, 1000),
        (1, 0, 1000),   # acc=2500 -> sat 2047
        (0, 0, 999),    # bubble
        (1, 1, -1500),  # clear + load -1500
        (1, 0, -1000),  # acc=-2500 -> sat -2048
        (0, 1, 0),      # clear only
        (1, 0, 123),    # acc=123 -> sat 123
        (1, 0, -200),   # acc=-77 -> sat -77
    ]
    acc = 0
    for vld, clr, val in seq:
        dut.in_valid.value = vld
        dut.in_clear.value = clr
        dut.in_val.value = val & 0xFFFF
        await RisingEdge(dut.clk)
        await RisingEdge(dut.clk) if False else None
        # Check registered output on next cycle
        if vld:
            acc = (0 if clr else acc) + val
        elif clr:
            acc = 0
        # Sample right after posedge (combinational settle on next step)
        dut.in_valid.value = 0
        dut.in_clear.value = 0
        await RisingEdge(dut.clk)
        # Note: out_valid asserted on the edge right after vld; let's verify synchronously cleanly
        break

@cocotb.test()
async def test_stream_exact(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit='ns').start())
    dut.rst_n.value = 0
    dut.in_valid.value = 0
    dut.in_clear.value = 0
    dut.in_val.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1

    seq = [
        (1, 0, 500),
        (1, 0, 1000),
        (1, 0, 1000),
        (0, 0, 999),
        (1, 1, -1500),
        (1, 0, -1000),
        (0, 1, 0),
        (1, 0, 123),
        (1, 0, -200),
    ]
    acc = 0
    exp_q = []
    for vld, clr, val in seq:
        dut.in_valid.value = vld
        dut.in_clear.value = clr
        dut.in_val.value = val & 0xFFFF
        await RisingEdge(dut.clk)
        # Check output from PREVIOUS cycle
        if exp_q:
            ev, es = exp_q.pop(0)
            assert int(dut.out_valid.value) == ev, f'out_valid got={int(dut.out_valid.value)} exp={ev}'
            if ev:
                got_s = dut.out_sat.value.to_signed()
                assert got_s == es, f'out_sat got={got_s} exp={es}'
        if vld:
            acc = (0 if clr else acc) + val
            exp_q.append((1, clamp(acc)))
        else:
            if clr:
                acc = 0
            exp_q.append((0, 0))
    dut.in_valid.value = 0
    dut.in_clear.value = 0
    await RisingEdge(dut.clk)
    ev, es = exp_q.pop(0)
    assert int(dut.out_valid.value) == ev
    if ev:
        assert dut.out_sat.value.to_signed() == es
"""


def grade(sub_dir: str, task_dir: str | None = None) -> dict:
    sb = Scoreboard('e10-cross-frontend-clean')
    sv = os.path.join(sub_dir, 'dirty_fsm_unit.sv')
    if not os.path.isfile(sv):
        return sb.fail_early(FailureCategory.MISSING_FILE, f'缺少 {sv}', 'G0_file_present')

    # 本题专门考核跨前端洁净度：Verilator 严格 -Wall（无默认 waiver）+ Yosys read_verilog -defer -sv
    base_contract = ToolContract.from_task_json(task_dir)
    contract = replace(base_contract, lint_profile='strict_wall', yosys_defer=True)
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

    lint_ok, lint_log = runner.run_lint([sv], 'dirty_fsm_unit')
    sb.record(
        'G1_verilator_wall',
        lint_ok,
        error_msg=f'Lint failed: {lint_log}',
        failure_category=FailureCategory.LINT_ERROR,
    )

    ys = runner.run_yosys([sv], 'dirty_fsm_unit', run_abc_ltp=True)
    sb.record(
        'G4_yosys_defer_sv_0_latch',
        ys['ok'],
        error_msg=f'Yosys -defer -sv failed: {ys["log"]}',
        failure_category=ys['failure_category'],
    )
    yosys_cells = _parse_yosys_cells(ys.get('stdout', ''))
    if yosys_cells is not None:
        sb.set_metric('yosys_cells', yosys_cells)

    sim = runner.run_sim([sv], 'dirty_fsm_unit', COCOTB_TB, sim='verilator')
    sb.record(
        'G2_func_stream',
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

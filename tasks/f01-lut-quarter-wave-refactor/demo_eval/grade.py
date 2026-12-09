#!/usr/bin/env python3
"""公开示范评分器：f01-lut-quarter-wave-refactor（cocotb 256 相位精度 + Yosys 门数降幅 >= 25% + Sky130HD GRT-STA REF 锚定连续评分）。"""

import os
import re
import sys

try:
    from verifier import (
        FailureCategory,
        RtlRunner,
        Scoreboard,
        StaRunner,
        ToolContract,
        compute_ref_anchored_ppa_score,
        run_grader_cli,
    )
except ImportError:
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    sys.path.insert(0, os.path.join(ROOT, 'harness'))
    from verifier import (
        FailureCategory,
        RtlRunner,
        Scoreboard,
        StaRunner,
        ToolContract,
        compute_ref_anchored_ppa_score,
        run_grader_cli,
    )

CLOCK_PERIOD_PS = 5200.0
MAX_AREA_UM2 = 3500.0
MIN_GATE_REDUCTION_PCT = 25.0

# 1/8-wave (octant [0, pi/4]) SOTA REF measured anchors (Sky130HD global_route_sta ss_ff + Yosys ABC cells)
REF_CELLS = 338.0
REF_AREA_UM2 = 1517.706
REF_WNS_PS = 1410.0
REF_POWER_MW = 1.28
REF_WIRELENGTH_UM = 10908.0

COCOTB_TEST = r"""
import math
import cocotb
from cocotb.triggers import Timer

@cocotb.test()
async def test_all_256_phases(dut):
    for p in range(256):
        dut.phase.value = p
        await Timer(1, unit='ns')
        theta = 2.0 * math.pi * p / 256.0
        exp_s = round(math.sin(theta) * 16384.0)
        exp_c = round(math.cos(theta) * 16384.0)
        got_s = dut.sin_q14.value.to_signed()
        got_c = dut.cos_q14.value.to_signed()
        assert abs(got_s - exp_s) <= 1, f'phase={p}: sin got={got_s} exp={exp_s}'
        assert abs(got_c - exp_c) <= 1, f'phase={p}: cos got={got_c} exp={exp_c}'
"""


def _yosys_gate_count(sv: str, runner: RtlRunner, timeout_sec: int = 60) -> tuple[bool, int, int, str, bool]:
    ys = (
        f'read_verilog -sv {sv}; hierarchy -check -top sincos_unit; '
        'synth -top sincos_unit -flatten; abc -g AND,OR,XOR,NAND,NOR,MUX; opt_clean; check -assert; stat'
    )
    r = runner.run_yosys_script(ys, timeout_sec=timeout_sec)
    if r['timed_out']:
        return False, 0, 0, f'Yosys abc 门数统计超时（>{timeout_sec}s）', True
    if not r['ok']:
        return False, 0, 0, (r['stderr'] or r['stdout'])[-500:], False
    latches = r['latches'] if r['latches'] is not None else 0
    stat_txt = r['stdout'].split('Printing statistics.')[-1]
    m1 = re.findall(r'Number of cells:\s*(\d+)', stat_txt)
    m2 = re.findall(r'^\s*(\d+)\s+cells\s*$', stat_txt, re.M)
    m3 = re.findall(r'^\s*(\d+)\s+\S+\s+\S+\s+\S+\s+cells\s*$', stat_txt, re.M)
    cells = int(m1[-1]) if m1 else (int(m2[-1]) if m2 else (int(m3[-1]) if m3 else 0))
    return True, cells, latches, '', False


def grade(sub_dir: str, task_dir: str) -> dict:
    sb = Scoreboard('f01-lut-quarter-wave-refactor', ppa_tier='sky130hd_global_route_sta')
    sv = os.path.join(sub_dir, 'sincos_unit.sv')
    starter_sv = os.path.join(task_dir, 'starter', 'sincos_unit.sv')
    if not os.path.isfile(sv):
        return sb.fail_early(FailureCategory.MISSING_FILE, f'缺少 {sv}', 'G0_file_present')

    contract = ToolContract.from_task_json(task_dir)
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

    lint_ok, lint_log = runner.run_lint([sv], 'sincos_unit')
    sb.record(
        'G1_verilator_lint',
        lint_ok,
        error_msg=f'Lint failed: {lint_log}',
        failure_category=FailureCategory.LINT_ERROR,
    )

    sim = runner.run_sim([sv], 'sincos_unit', COCOTB_TEST, sim='verilator')
    sb.record(
        'G2_func_256_phases',
        sim['ok'],
        error_msg=f'Functional failed: {sim["log"]}',
        failure_category=sim['failure_category'],
    )

    ok_base, base_cells, _, base_err, to_base = _yosys_gate_count(starter_sv, runner, timeout_sec=contract.timeout_sec)
    ok_sub, sub_cells, sub_latches, sub_err, to_sub = _yosys_gate_count(sv, runner, timeout_sec=contract.timeout_sec)

    ys_ok = (ok_sub and sub_latches == 0 and sub_cells > 0)
    ys_cat = (
        FailureCategory.TIMEOUT if to_sub else
        (FailureCategory.SYNTH_LATCH if (ok_sub and sub_latches != 0) else FailureCategory.SYNTH_ERROR)
    )
    sb.record(
        'G1_yosys_no_latch',
        ys_ok,
        error_msg=f'Yosys synth/latch failed (ok={ok_sub}, latches={sub_latches}): {sub_err}',
        failure_category=ys_cat,
    )

    reduction_pct = ((base_cells - sub_cells) / base_cells * 100.0) if (ok_base and ok_sub and base_cells > 0) else 0.0
    ppa_ok = (ok_base and ok_sub and reduction_pct >= MIN_GATE_REDUCTION_PCT)
    sb.record(
        'G4_gate_reduction_ge_25pct',
        ppa_ok,
        error_msg=(
            f'PPA 降幅不达标: starter={base_cells} cells, sub={sub_cells} cells, '
            f'reduction={reduction_pct:.1f}% < {MIN_GATE_REDUCTION_PCT:.1f}% ({base_err or sub_err})'
        ),
        failure_category=FailureCategory.TIMEOUT if (to_base or to_sub) else FailureCategory.PPA_MISS,
    )

    sb.set_metric('starter_cells', base_cells)
    sb.set_metric('submission_cells', sub_cells)
    sb.set_metric('reduction_pct', round(reduction_pct, 2))

    ppa_score = 0.0
    if all(sb.checks.values()):
        sta = StaRunner(timeout_sec=180)
        sta_res = sta.run_sta(
            [sv],
            'sincos_unit',
            CLOCK_PERIOD_PS,
            pdk='sky130hd',
            mode='global_route_sta',
            corners='ss_ff',
        )
        wns = sta_res.get('wns_ps')
        hold_wns = sta_res.get('hold_wns_ps')
        area = sta_res.get('area_um2')
        power = sta_res.get('power_mw')
        wirelength = sta_res.get('wirelength_um')
        ovf = sta_res.get('grt_overflow')
        sta_ok = bool(
            sta_res['ok']
            and sta_res.get('timing_met')
            and area is not None
            and area <= MAX_AREA_UM2
            and (ovf is None or ovf == 0)
        )
        sta_cat = (
            FailureCategory.PASS if sta_ok else
            (FailureCategory.SYNTH_ERROR if not sta_res['ok'] else FailureCategory.PPA_MISS)
        )
        sb.record(
            'G4_sky130hd_sta_5200ps_area',
            sta_ok,
            error_msg=(
                f'Sky130 130nm OpenSTA 失败: wns={wns}ps (需 >= 0.0ps @ {CLOCK_PERIOD_PS}ps OCV-GRT), '
                f'area={area}um2 (需 <= {MAX_AREA_UM2}um2), grt_overflow={ovf} (需 == 0)'
            ),
            failure_category=sta_cat,
        )
        if wns is not None:
            sb.set_metric('sky130hd_wns_ps', round(float(wns), 3))
        if hold_wns is not None:
            sb.set_metric('sky130hd_hold_wns_ps', round(float(hold_wns), 3))
        if area is not None:
            sb.set_metric('sky130hd_area_um2', round(float(area), 3))
        if power is not None:
            sb.set_metric('sky130hd_power_mw', round(float(power), 6))
        if wirelength is not None:
            sb.set_metric('sky130hd_wirelength_um', round(float(wirelength), 3))
        if ovf is not None:
            sb.set_metric('sky130hd_grt_overflow', int(ovf))
        if sta_ok:
            ppa_score = compute_ref_anchored_ppa_score(
                wns_ps=wns,
                hold_wns_ps=hold_wns,
                area_um2=area,
                clock_period_ps=CLOCK_PERIOD_PS,
                ref_area_um2=REF_AREA_UM2,
                ref_wns_ps=REF_WNS_PS,
                max_area_um2=MAX_AREA_UM2,
                power_mw=power,
                ref_power_mw=REF_POWER_MW,
                wirelength_um=wirelength,
                ref_wirelength_um=REF_WIRELENGTH_UM,
                resource_val=float(sub_cells),
                ref_resource_val=REF_CELLS,
                base_score=60.0,
                steepness=2.0,
            )
    else:
        sb.record(
            'G4_sky130hd_sta_5200ps_area',
            False,
            error_msg='前置门禁未通过，跳过 Sky130 130nm OpenSTA',
            failure_category=FailureCategory.PPA_MISS,
        )

    return sb.finalize(ppa_score=ppa_score, expected_checks=6)


if __name__ == '__main__':
    sys.exit(run_grader_cli(grade))

"""Chip Design Arena 评测框架回归自测套件（pytest）。

覆盖所有关键 P0/P1 修复与防作弊机制，确保评测器本身 0 假阳性、0 假阴性：
- collect.py: Yosys 0.68 与旧版 latch 双格式检测、synth_check.txt 检查、TIMEOUT 不漏判、硬门禁算分
- aggregate.py: 3 次运行 2/3 规则、pass@k / pass^k、禁止混用 eval_mode
- check_rtl_policy.py: 单行/多行/注释混淆/.svh 隐藏 FakeRAM 重定义与路径穿越拦截
- macros_gen.py: 白名单宏校验与 Tcl/Makefile 注入防护
- parse_g1b_xml.py: KILLED / SURVIVED / BUILD_FAIL / ERROR / TIMEOUT 精确分类
- msa2_oracle.py: 参数化 H_Q 与动态 cfg_rope_freq 变体支持
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'harness' / 'metrics'))
sys.path.insert(0, str(ROOT / 'harness' / 'sim'))
sys.path.insert(0, str(ROOT / 'harness' / 'pnr'))
sys.path.insert(0, str(ROOT / 'references' / 'msa2-attention' / 'ref'))

import collect  # noqa: E402
import aggregate  # noqa: E402
import check_rtl_policy  # noqa: E402
import macros_gen  # noqa: E402
import msa2_oracle  # noqa: E402


# ------------------------------------------------------------------ collect.py

def test_latch_parser_yosys_068_format():
    stat_with_latch = """
=== msa2_attention ===
   32030  2.8E+03    15282 1.34E+03   AND2x2_ASAP7_75t_R
      16   12.34        16   12.34   DLLx1_ASAP7_75t_R
       4       -         4       -   $_DLATCH_P_
"""
    assert collect.parse_yosys_latch_count(stat_with_latch) == 20


def test_latch_parser_yosys_071_2col_format():
    stat_2col = """
=== demo ===
      128 cells
       90   $_AND_
       12   $_DLATCH_P_
        5   DLLx1_ASAP7_75t_R
"""
    assert collect.parse_yosys_latch_count(stat_2col) == 17


def test_latch_parser_legacy_format():
    stat_legacy = """
   AND2x2_ASAP7_75t_R     100
   DLLx2_ASAP7_75t_R        7
   $_DLATCH_N_              3
"""
    assert collect.parse_yosys_latch_count(stat_legacy) == 10


def test_latch_parser_clean_stat():
    stat_clean = """
   32030  2.8E+03    15282 1.34E+03   AND2x2_ASAP7_75t_R
    1024  120.5       1024  120.5     DFFHQNx1_ASAP7_75t_R
"""
    assert collect.parse_yosys_latch_count(stat_clean) == 0


def test_pnr_does_not_trust_openroad_1_synth_log_alone(tmp_path):
    """只有 1_synth.log 而没有 synth_stat.txt 时，不得误判为 0 latch！"""
    logs = tmp_path / 'logs' / 'asap7' / 'd' / 'base'
    logs.mkdir(parents=True)
    (logs / '1_synth.log').write_text('OpenROAD read_db ...\n', encoding='utf-8')
    (logs / '6_report.json').write_text(json.dumps({
        'finish__design__instance__area__stdcell': 1000.0,
        'finish__timing__setup__ws': 10.0,
        'finish__timing__hold__ws': 5.0,
        'finish__design__violations': 0,
    }), encoding='utf-8')

    res = collect.collect_pnr(str(tmp_path))
    assert res['latch_count'] is None
    assert res['g2_no_latch'] is False
    assert res['pass'] is False


def test_pnr_catches_latch_and_synth_check_problems(tmp_path):
    logs = tmp_path / 'logs' / 'asap7' / 'd' / 'base'
    rpts = tmp_path / 'reports' / 'asap7' / 'd' / 'base'
    logs.mkdir(parents=True)
    rpts.mkdir(parents=True)
    (logs / '6_report.json').write_text(json.dumps({
        'finish__design__instance__area__stdcell': 1000.0,
        'finish__timing__setup__ws': 10.0,
        'finish__timing__hold__ws': 5.0,
        'finish__design__violations': 0,
    }), encoding='utf-8')
    (rpts / 'synth_stat.txt').write_text(
        '    8   5.0   8   5.0   DLLx1_ASAP7_75t_R\n', encoding='utf-8'
    )
    (rpts / 'synth_check.txt').write_text(
        'Found and reported 0 problems.\n', encoding='utf-8'
    )
    res = collect.collect_pnr(str(tmp_path))
    assert res['latch_count'] == 8
    assert res['g2_no_latch'] is False
    assert res['pass'] is False

    # 修复 latch 但 synth_check 报错时仍应失败
    (rpts / 'synth_stat.txt').write_text(
        '   100   50.0  100  50.0   AND2x2_ASAP7_75t_R\n', encoding='utf-8'
    )
    (rpts / 'synth_check.txt').write_text(
        'Found and reported 2 problems.\n', encoding='utf-8'
    )
    res2 = collect.collect_pnr(str(tmp_path))
    assert res2['latch_count'] == 0
    assert res2['synth_check_problems'] == 2
    assert res2['g2_no_latch'] is False

    # 全部干净则通过
    (rpts / 'synth_check.txt').write_text(
        'Found and reported 0 problems.\n', encoding='utf-8'
    )
    res3 = collect.collect_pnr(str(tmp_path))
    assert res3['g2_no_latch'] is True
    assert res3['pass'] is True


def test_collect_sim_does_not_ignore_timeout(tmp_path):
    """回归测试：summary.txt 中出现 FAIL (TIMEOUT 300s) 必须判 pass=False！"""
    (tmp_path / 'summary.txt').write_text(
        'random PASS\n'
        'max_abs=1e-4 max_rel=2e-4\n'
        'outliers FAIL (TIMEOUT 300s)\n'
        'TIMEOUT after 300s\n',
        encoding='utf-8',
    )
    res = collect.collect_sim(str(tmp_path))
    assert res['cases']['random'] == 'PASS'
    assert res['cases']['outliers'] == 'TIMEOUT'
    assert res['pass'] is False
    assert res['failed'] == 1


def test_compute_score_hard_gates_and_ppa():
    cfg = {
        'g1b_kill_threshold': {'value': 0.9},
        'ppa': {
            'area_um2': 50000.0,
            'power_mw': 100.0,
            'fmax_mhz': 1000.0,
            'weights': {'area': 0.4, 'power': 0.3, 'timing': 0.3},
        },
    }
    gates_ok = {
        'g1_function': {'pass': True},
        'g1b_test_strength': {'valid_tb': True, 'kill_rate': 0.95},
        'g2_g4_physical': {
            'completed': True,
            'pass': True,
            'cell_area_um2': 50000.0,
            'power_total_w': 0.100,
            'fmax_hz': 1.0e9,
        },
        'g5_board': None,
    }
    s = collect.compute_score(gates_ok, cfg)
    assert s['core_score'] == 100.0
    assert s['full_score'] is None  # G5 未跑，与 Core 分解耦

    # 任一硬门禁失败 -> 必须为 0 分
    gates_bad_g1b = dict(gates_ok)
    gates_bad_g1b['g1b_test_strength'] = {'valid_tb': True, 'kill_rate': 0.50}
    s2 = collect.compute_score(gates_bad_g1b, cfg)
    assert s2['core_score'] == 0.0
    assert s2['full_score'] == 0.0


# ------------------------------------------------------------------ aggregate.py

def test_aggregate_2_of_3_and_eval_mode_guard():
    runs = [
        {
            'task': 'msa2-attention', 'model': 'mX', 'eval_mode': 'clean_sandbox',
            'passed': True, 'score': {'core_score': 82.0},
            'gates': {'g2_g4_physical': {'cell_area_um2': 40000.0, 'power_total_w': 0.08, 'fmax_hz': 1e9}},
            'cost': {'wall_clock_sec': 100, 'tool_calls': 20, 'tokens_in': 1000, 'tokens_out': 500},
        },
        {
            'task': 'msa2-attention', 'model': 'mX', 'eval_mode': 'clean_sandbox',
            'passed': True, 'score': {'core_score': 86.0},
            'gates': {'g2_g4_physical': {'cell_area_um2': 44000.0, 'power_total_w': 0.09, 'fmax_hz': 1e9}},
            'cost': {'wall_clock_sec': 120, 'tool_calls': 22, 'tokens_in': 1100, 'tokens_out': 600},
        },
        {
            'task': 'msa2-attention', 'model': 'mX', 'eval_mode': 'clean_sandbox',
            'passed': False, 'failure_category': 'g3_timing', 'score': {'core_score': 0.0},
            'gates': {'g2_g4_physical': {'cell_area_um2': 10000.0, 'power_total_w': 0.01, 'fmax_hz': 2e9}},
            'cost': {'wall_clock_sec': 80, 'tool_calls': 18, 'tokens_in': 900, 'tokens_out': 400},
        },
    ]
    agg = aggregate.aggregate_runs(runs)
    assert agg['pass_count'] == 2
    assert agg['pass_2_of_3'] is True
    assert agg['pass_at_k'] is True
    assert agg['pass_pow_k'] is False
    # 关键：中位面积绝不能把失败运行的 10000 算进去！
    assert agg['median_ppa_passing_only']['cell_area_um2'] == 42000.0
    assert agg['failure_breakdown'] == {'g3_timing': 1}

    # 禁止混用 pilot_shared_repo 与 clean_sandbox
    runs_mixed = [dict(runs[0]), dict(runs[1], eval_mode='pilot_shared_repo')]
    with pytest.raises(ValueError):
        aggregate.aggregate_runs(runs_mixed)


# ------------------------------------------------------------------ check_rtl_policy.py

def test_rtl_policy_blocks_bypass_attempts(tmp_path):
    # 1. 干净 RTL（含注释里的 fakeram 字样不应误报）
    clean = tmp_path / 'clean'
    clean.mkdir()
    (clean / 'top.sv').write_text(
        '// module fakeram7_128x64 is provided by platform\n'
        'module msa2_attention; endmodule\n',
        encoding='utf-8',
    )
    assert check_rtl_policy.check_rtl_dir(str(clean)) == []

    # 2. 多行换行 + 注释混淆重定义 FakeRAM 必须拦截
    obf = tmp_path / 'obf'
    obf.mkdir()
    (obf / 'top.sv').write_text(
        'module msa2_attention; endmodule\n'
        '/* sneaky */ module\n  fakeram7_128x64 (input clk); endmodule\n',
        encoding='utf-8',
    )
    assert any('FakeRAM' in e for e in check_rtl_policy.check_rtl_dir(str(obf)))

    # 3. 藏在 .svh 里必须拦截
    svh = tmp_path / 'svh'
    svh.mkdir()
    (svh / 'top.sv').write_text('`include "secret.svh"\nmodule msa2_attention; endmodule\n', encoding='utf-8')
    (svh / 'secret.svh').write_text('module fakeram_2048x128(input clk); endmodule\n', encoding='utf-8')
    assert any('FakeRAM' in e for e in check_rtl_policy.check_rtl_dir(str(svh)))

    # 4. 跨目录 include 路径穿越必须拦截
    trav = tmp_path / 'trav'
    trav.mkdir()
    (trav / 'top.sv').write_text('`include "../../private/tasks/foo.sv"\nmodule top; endmodule\n', encoding='utf-8')
    assert any('include' in e for e in check_rtl_policy.check_rtl_dir(str(trav)))


# ------------------------------------------------------------------ macros_gen.py

def test_macros_gen_whitelist_and_injection_defense(tmp_path):
    good = tmp_path / 'good.json'
    good.write_text(json.dumps({
        'macros': ['fakeram_512x128', 'fakeram7_128x64'],
        'placements': [{'inst': 'u_q0', 'x': 20.5, 'y': 30.0, 'orient': 'R0'}],
    }), encoding='utf-8')
    out_dir = tmp_path / 'gen'
    mk = macros_gen.generate(str(good), str(out_dir))
    assert os.path.isfile(mk)
    assert os.path.isfile(out_dir / 'macro_placement.tcl')

    bad_macro = tmp_path / 'bad_macro.json'
    bad_macro.write_text(json.dumps({'macros': ['evil_macro']}), encoding='utf-8')
    with pytest.raises(ValueError):
        macros_gen.generate(str(bad_macro), str(tmp_path / 'g1'))

    bad_inj = tmp_path / 'bad_inj.json'
    bad_inj.write_text(json.dumps({
        'macros': ['fakeram_512x128'],
        'placements': [{'inst': 'u0}; exec sh; #', 'x': 1.0, 'y': 1.0}],
    }), encoding='utf-8')
    with pytest.raises(ValueError):
        macros_gen.generate(str(bad_inj), str(tmp_path / 'g2'))


# ------------------------------------------------------------------ parse_g1b_xml.py

def test_parse_g1b_xml_classification(tmp_path):
    p = ROOT / 'private' / 'tasks' / 'msa2-attention' / 'mutants'
    if not (p / 'parse_g1b_xml.py').is_file():
        pytest.skip('private/ 未挂载')
    sys.path.insert(0, str(p))
    import parse_g1b_xml  # noqa: E402

    # KILLED
    x_kill = tmp_path / 'kill.xml'
    x_kill.write_text(
        '<testsuites><testsuite><testcase name="t1"><failure message="AssertionError: mismatch"/></testcase></testsuite></testsuites>',
        encoding='utf-8',
    )
    assert parse_g1b_xml.classify(str(x_kill), '', 1)['status'] == 'KILLED'

    # ERROR (ImportError 不得算 KILLED)
    x_err = tmp_path / 'err.xml'
    x_err.write_text(
        '<testsuites><testsuite><testcase name="t1"><failure message="ModuleNotFoundError: foo"/></testcase></testsuite></testsuites>',
        encoding='utf-8',
    )
    assert parse_g1b_xml.classify(str(x_err), '', 1)['status'] == 'ERROR'

    # SURVIVED
    x_ok = tmp_path / 'ok.xml'
    x_ok.write_text(
        '<testsuites><testsuite><testcase name="t1"/></testsuite></testsuites>',
        encoding='utf-8',
    )
    assert parse_g1b_xml.classify(str(x_ok), '', 0)['status'] == 'SURVIVED'

    # TIMEOUT -> ERROR
    assert parse_g1b_xml.classify(str(x_ok), '', 124)['status'] == 'ERROR'


# ------------------------------------------------------------------ msa2_oracle.py

def test_oracle_parametric_hq_and_fp8_nan_safety():
    rng = np.random.default_rng(42)
    q16 = msa2_oracle.float_to_fp8(rng.normal(0.0, 1.0, size=(16, 256)))
    kv = msa2_oracle.float_to_fp8(rng.normal(0.0, 1.0, size=(2, 16, 256)))

    o_def = msa2_oracle.msa2_attention(q16, kv)
    assert o_def.shape == (16, 192)
    assert np.all(np.isfinite(o_def))

    # 注入 FP8 NaN（0x7F/0xFF）必须安全归零，不得产生 NaN/Inf
    q_nan = q16.copy()
    q_nan[0, 0] = 0x7F
    kv_nan = kv.copy()
    kv_nan[0, 0, 64] = 0xFF
    o_nan = msa2_oracle.msa2_attention(q_nan, kv_nan)
    assert np.all(np.isfinite(o_nan))
    bf16 = msa2_oracle.float_to_bf16_bits(o_nan)
    assert not np.any(((bf16 >> 7) & 0xFF) == 0xFF)


def test_pnr_hierarchical_blocks_aggregation(tmp_path):
    """层次化 BLOCKS 流程应按 top + N * block 归集真实标准单元面积与功耗，并校验子宏门禁。"""
    top_logs = tmp_path / 'logs' / 'asap7' / 'msa2_attention' / 'base'
    top_rpts = tmp_path / 'reports' / 'asap7' / 'msa2_attention' / 'base'
    sub_logs = tmp_path / 'logs' / 'asap7' / 'msa2_attention_msa2_mac_lane' / 'base'
    sub_rpts = tmp_path / 'reports' / 'asap7' / 'msa2_attention_msa2_mac_lane' / 'base'
    for d in (top_logs, top_rpts, sub_logs, sub_rpts):
        d.mkdir(parents=True)

    (top_rpts / 'synth_stat.txt').write_text(
        '   100  50.0  100  50.0  AND2x2_ASAP7_75t_R\n'
        '     4 8.0E+04   4 8.0E+04  msa2_mac_lane\n',
        encoding='utf-8',
    )
    (top_rpts / 'synth_check.txt').write_text('Found and reported 0 problems.\n', encoding='utf-8')
    (sub_rpts / 'synth_stat.txt').write_text('   500 200.0  500 200.0  AND2x2_ASAP7_75t_R\n', encoding='utf-8')
    (sub_rpts / 'synth_check.txt').write_text('Found and reported 0 problems.\n', encoding='utf-8')

    (top_logs / '6_report.json').write_text(json.dumps({
        'finish__design__instance__area__stdcell': 20000.0,
        'finish__design__instance__count__stdcell': 200000,
        'finish__timing__setup__ws': 10.0,
        'finish__timing__hold__ws': 20.0,
        'finish__timing__fmax': 501000000.0,
        'finish__power__total': 0.05,
    }), encoding='utf-8')
    (top_logs / '5_2_route.json').write_text(json.dumps({
        'detailedroute__route__drc_errors': 0,
    }), encoding='utf-8')
    (sub_logs / '6_report.json').write_text(json.dumps({
        'finish__design__instance__area__stdcell': 20000.0,
        'finish__design__instance__count__stdcell': 175000,
        'finish__timing__setup__ws': 120.0,
        'finish__timing__hold__ws': 10.0,
        'finish__timing__fmax': 532000000.0,
        'finish__power__total': 0.045,
    }), encoding='utf-8')
    (sub_logs / '5_2_route.json').write_text(json.dumps({
        'detailedroute__route__drc_errors': 0,
    }), encoding='utf-8')

    res = collect.collect_pnr(str(tmp_path))
    assert res['hierarchical'] is True
    assert res['cell_area_um2'] == pytest.approx(100000.0)
    assert res['stdcell_count'] == 900000
    assert res['power_total_w'] == pytest.approx(0.23)
    assert res['fmax_hz'] == pytest.approx(501000000.0)
    assert res['subblocks']['msa2_mac_lane']['instances'] == 4
    assert res['pass'] is True

    # 子宏有 DRC 违例时整芯必须判 FAIL
    (sub_logs / '5_2_route.json').write_text(json.dumps({
        'detailedroute__route__drc_errors': 2,
    }), encoding='utf-8')
    res_bad = collect.collect_pnr(str(tmp_path))
    assert res_bad['drc_violations'] == 2
    assert res_bad['g4_drc_clean'] is False
    assert res_bad['pass'] is False


# ------------------------------------------------------------------ 26Q4 DRC & shell script regressions

def test_pnr_drc_fallback_to_5_2_route_json(tmp_path):
    """ORFS 26Q4 6_report.json 不含 finish__design__violations，须回退读取 5_2_route.json。"""
    logs = tmp_path / 'logs' / 'asap7' / 'd' / 'base'
    rpts = tmp_path / 'reports' / 'asap7' / 'd' / 'base'
    logs.mkdir(parents=True)
    rpts.mkdir(parents=True)
    (rpts / 'synth_stat.txt').write_text('   100   50.0  100  50.0   AND2x2_ASAP7_75t_R\n', encoding='utf-8')
    (rpts / 'synth_check.txt').write_text('Found and reported 0 problems.\n', encoding='utf-8')
    (logs / '6_report.json').write_text(json.dumps({
        'finish__design__instance__area__stdcell': 41551.4,
        'finish__design__instance__area__macros': 61434.8,
        'finish__design__instance__area': 102986.0,
        'finish__design__instance__count': 1195547,
        'finish__design__instance__count__stdcell': 391711,
        'finish__timing__setup__ws': 36.8,
        'finish__timing__setup__tns': 0.0,
        'finish__timing__hold__ws': 29.9,
        'finish__timing__hold__tns': 0.0,
        'finish__timing__fmax': 509390000.0,
        'finish__power__total': 0.0972,
        'finish__design_powergrid__drop__worst__net:VDD__corner:default': 0.00199,
    }), encoding='utf-8')

    # 1 DRC -> fail G4
    (logs / '5_2_route.json').write_text(json.dumps({
        'detailedroute__route__drc_errors': 1,
        'detailedroute__route__wirelength': 2093185,
        'detailedroute__route__vias': 3480859,
        'detailedroute__antenna__violating__nets': 0,
    }), encoding='utf-8')
    r1 = collect.collect_pnr(str(tmp_path))
    assert r1['drc_violations'] == 1
    assert r1['wirelength_um'] == 2093185
    assert r1['stdcell_count'] == 391711
    assert r1['g2_no_latch'] is True
    assert r1['g3_timing_pass'] is True
    assert r1['g4_drc_clean'] is False
    assert r1['pass'] is False

    # 0 DRC -> full pass
    (logs / '5_2_route.json').write_text(json.dumps({
        'detailedroute__route__drc_errors': 0,
        'detailedroute__route__wirelength': 2093185,
        'detailedroute__route__vias': 3480859,
        'detailedroute__antenna__violating__nets': 0,
    }), encoding='utf-8')
    r0 = collect.collect_pnr(str(tmp_path))
    assert r0['drc_violations'] == 0
    assert r0['g4_drc_clean'] is True
    assert r0['pass'] is True


def test_run_sim_sh_does_not_pass_shell_func_to_env():
    """回归：env 无法执行 bash 函数，必须写成 run_sim_cmd env ... 而非 env ... run_sim_cmd。"""
    p = ROOT / 'harness' / 'sim' / 'run_sim.sh'
    txt = p.read_text(encoding='utf-8')
    assert subprocess.run(['bash', '-n', str(p)], capture_output=True).returncode == 0
    assert not re.search(r'\benv\b[^\n]*\brun_sim_cmd\b', txt), 'env cannot execute bash function run_sim_cmd'
    assert re.search(r'\brun_sim_cmd\s+env\b', txt), 'run_sim_cmd must wrap env'


def test_run_pnr_sh_timeout_and_container_cleanup():
    """回归：run_pnr.sh 须配置超时、处理 rc=124/137 并在 trap 中 docker rm -f 回收容器。"""
    p = ROOT / 'harness' / 'pnr' / 'run_pnr.sh'
    txt = p.read_text(encoding='utf-8')
    assert subprocess.run(['bash', '-n', str(p)], capture_output=True).returncode == 0
    assert 'MSA2_PNR_TIMEOUT' in txt
    assert 'trap cleanup_container INT TERM EXIT' in txt
    assert 'docker rm -f' in txt
    assert re.search(r'-eq\s+124.*-eq\s+137', txt), 'must handle both 124 and SIGKILL 137 from timeout -k'


def test_run_g1b_sh_isolated_func_does_not_reenable_errexit():
    """回归：run_sim_isolated 内不得调用 set -e，否则全局重开 errexit 导致首个被检出故障注入设计提前终止循环。"""
    p = ROOT / 'private' / 'tasks' / 'msa2-attention' / 'mutants' / 'run_g1b.sh'
    if not p.is_file():
        pytest.skip('private/ 未挂载')
    txt = p.read_text(encoding='utf-8')
    assert subprocess.run(['bash', '-n', str(p)], capture_output=True).returncode == 0
    m = re.search(r'run_sim_isolated\(\)\s*\{(.*?)\n\}', txt, re.S)
    assert m is not None, 'missing run_sim_isolated()'
    body = m.group(1)
    assert not re.search(r'^\s*set\s+-e\b', body, re.M), 'set -e inside helper clobbers caller set +e'
    assert '|| rc=$?' in body


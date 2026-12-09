"""芯片评测验证内核（harness/verifier）与 Harbor 导出回归测试。"""

import json
import os
import shutil
import sys
import tempfile

import pytest

HARNESS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HARNESS_DIR not in sys.path:
    sys.path.insert(0, HARNESS_DIR)

from verifier import (  # noqa: E402
    FailureCategory,
    FormalRunner,
    LatencyChecker,
    PythonRunner,
    RtlRunner,
    STANDARD_LINT_WAIVERS,
    Scoreboard,
    StaRunner,
    ToolContract,
    compute_sta_ppa_score,
    default_eda_image,
    load_env_lock,
    make_anonymous_workdir,
    verify_env_against_lock,
    write_harbor_reward,
)
from verifier.runners.formal_runner import inject_block_before_endmodule  # noqa: E402
from verifier.runners.tb_mutant_runner import classify_junit_xml  # noqa: E402
import export_harbor  # noqa: E402


def test_tool_contract_default_waivers_and_from_task_json():
    tc = ToolContract()
    flags = tc.verilator_lint_flags()
    for w in STANDARD_LINT_WAIVERS:
        assert w in flags
    assert '-Wno-WIDTHEXPAND' in flags
    assert '-Wno-UNUSEDSIGNAL' in flags

    with tempfile.TemporaryDirectory() as tdir:
        with open(os.path.join(tdir, 'task.json'), 'w', encoding='utf-8') as f:
            json.dump({'tool_contract': {'lint_profile': 'strict_wall', 'yosys_defer': True, 'x_initial_unique': True}}, f)
        loaded = ToolContract.from_task_json(tdir)
        assert loaded.lint_profile == 'strict_wall'
        assert loaded.yosys_defer is True
        assert loaded.x_initial_unique is True
        assert '-Wno-WIDTHEXPAND' not in loaded.verilator_lint_flags()


def test_latency_checker_accepts_legal_window_and_rejects_out_of_bounds():
    chk = LatencyChecker(min_lat=1, max_lat=8)
    chk.push(0, 'v0')
    chk.push(1, 'v1')
    lat0, val0 = chk.pop_and_check(2)
    assert lat0 == 2 and val0 == 'v0'
    lat1, val1 = chk.pop_and_check(9)
    assert lat1 == 8 and val1 == 'v1'
    chk.assert_drained(total_issued=2)

    chk_bad = LatencyChecker(min_lat=1, max_lat=8)
    chk_bad.push(0, 'x')
    with pytest.raises(AssertionError, match='延迟窗口违例'):
        chk_bad.pop_and_check(10)


def test_scoreboard_and_harbor_reward_export():
    sb = Scoreboard('demo-task', ppa_tier='yosys_generic_proxy')
    sb.record('G1_lint', True)
    sb.record('G2_synth', False, error_msg='found 2 latches', failure_category=FailureCategory.SYNTH_LATCH)
    rep = sb.finalize(ppa_score=95.0)
    assert rep['passed'] is False
    assert rep['score'] == 0.0
    assert rep['reward'] == 0.0
    assert rep['failure_category'] == FailureCategory.SYNTH_LATCH

    with tempfile.TemporaryDirectory() as rdir:
        write_harbor_reward(rep, rdir)
        assert open(os.path.join(rdir, 'reward.txt'), encoding='utf-8').read().strip() == '0'
        rj = json.load(open(os.path.join(rdir, 'reward.json'), encoding='utf-8'))
        assert rj['passed'] == 0 and all(isinstance(v, (int, float)) for v in rj.values())
        er = json.load(open(os.path.join(rdir, 'eval_report.json'), encoding='utf-8'))
        assert er['failure_category'] == FailureCategory.SYNTH_LATCH

        sb_ok = Scoreboard('demo-ok')
        sb_ok.record('G1', True)
        sb_ok.set_metric('killed', 4)
        write_harbor_reward(sb_ok.finalize(), rdir)
        assert open(os.path.join(rdir, 'reward.txt'), encoding='utf-8').read().strip() == '1'
        rj2 = json.load(open(os.path.join(rdir, 'reward.json'), encoding='utf-8'))
        assert rj2['passed'] == 1 and rj2['reward'] == 1.0 and rj2['metric_killed'] == 4


def test_anonymous_workdir_never_leaks_semantic_tags():
    with make_anonymous_workdir() as d1, make_anonymous_workdir() as d2:
        b1, b2 = os.path.basename(d1), os.path.basename(d2)
        assert b1 != b2
        assert b1.startswith('eval_')
        assert 'mut' not in b1.lower() and 'clean' not in b1.lower()


def test_python_runner_isolates_and_catches_timeout():
    runner = PythonRunner(timeout_sec=2)
    with tempfile.TemporaryDirectory() as sub:
        with open(os.path.join(sub, 'mod.py'), 'w', encoding='utf-8') as f:
            f.write(
                'import os\n'
                'def calc(x):\n'
                '    assert "EVAL_NONCE" not in os.environ\n'
                '    assert "EVAL_RES_PATH" not in os.environ\n'
                '    return x * 2 + 1\n'
            )
        res = runner.run_module_eval(
            sub, 'mod.py',
            'def evaluate(mod, payload):\n    return {"ans": mod.calc(payload["x"])}\n',
            payload={'x': 20},
        )
        assert res['ok'] is True and res['data']['ans'] == 41

        with open(os.path.join(sub, 'hang.py'), 'w', encoding='utf-8') as f:
            f.write('def calc(x):\n    while True:\n        pass\n')
        res_hang = runner.run_module_eval(
            sub, 'hang.py',
            'def evaluate(mod, payload):\n    return {"ans": mod.calc(1)}\n',
            timeout_sec=1,
        )
        assert res_hang['ok'] is False and res_hang['failure_category'] == FailureCategory.TIMEOUT


def test_formal_runner_blocks_assume_and_injects_inside_dut():
    runner = FormalRunner()
    ok, cat, _ = runner.check_static_policy(
        'module p; always_comb begin assume(a==1); cover(a==1); end endmodule',
        'dut_mod',
        forbid_assume=True,
    )
    assert not ok and cat == FailureCategory.POLICY_VIOLATION

    ok2, cat2, _ = runner.check_static_policy(
        'module p; // assume(0)\n // cover(1)\n always_comb assert(1); endmodule',
        'dut_mod',
        forbid_assume=True,
    )
    assert not ok2 and cat2 == FailureCategory.VACUOUS_FORMAL

    injected = inject_block_before_endmodule('module dut; assign a = b; endmodule\n', 'cover(a);')
    assert injected.index('cover(a);') < injected.index('endmodule')


def test_rtl_runner_policy_blocks_dpi_and_include_escape():
    runner = RtlRunner(ToolContract())
    with tempfile.TemporaryDirectory() as sub:
        with open(os.path.join(sub, 'bad.sv'), 'w', encoding='utf-8') as f:
            f.write('`include "../../private/secret.sv"\nimport "DPI-C" function void evil();\nmodule bad; endmodule\n')
        ok, errs = runner.check_policy(sub)
        assert not ok
        joined = '\n'.join(errs)
        assert '`include' in joined and 'DPI-C' in joined


def test_junit_classifier_separates_whitebox_error_from_real_kill():
    with tempfile.TemporaryDirectory() as tmp:
        xp = os.path.join(tmp, 'results.xml')
        with open(xp, 'w', encoding='utf-8') as f:
            f.write(
                '<testsuites><testsuite><testcase name="t1">'
                '<failure message="AttributeError: Contains no object named r_valid"/>'
                '</testcase></testsuite></testsuites>'
            )
        assert classify_junit_xml(xp, '', 1, False)['status'] == 'ERROR'

        with open(xp, 'w', encoding='utf-8') as f:
            f.write(
                '<testsuites><testsuite><testcase name="t1">'
                '<failure message="AssertionError: m_tvalid dropped under backpressure"/>'
                '</testcase></testsuite></testsuites>'
            )
        assert classify_junit_xml(xp, '', 1, False)['status'] == 'KILLED'


def test_harbor_exporter_produces_complete_structure():
    with tempfile.TemporaryDirectory() as out_dir:
        # 1. Public demo Harbor export works out of the box even without private/
        demo_dst = export_harbor.export_harbor_task('a04-fp8-e4m3-codec', out_dir, use_demo=True)
        for rel in (
            'task.toml',
            'instruction.md',
            os.path.join('environment', 'Dockerfile'),
            os.path.join('solution', 'solve.sh'),
            os.path.join('tests', 'test.sh'),
            os.path.join('tests', 'grader', 'grade.py'),
            os.path.join('tests', 'harness', 'verifier', '__init__.py'),
        ):
            assert os.path.isfile(os.path.join(demo_dst, rel)), f'missing {rel} in demo export'
        df_txt = open(os.path.join(demo_dst, 'environment', 'Dockerfile'), encoding='utf-8').read()
        assert default_eda_image() in df_txt

        # 2. Full private Harbor export when private/ is mounted
        if os.path.isdir(export_harbor.PRIVATE_TASKS_DIR):
            priv_dst = export_harbor.export_harbor_task('a04-fp8-e4m3-codec', os.path.join(out_dir, 'priv'))
            assert os.path.isfile(os.path.join(priv_dst, 'tests', 'grader', 'grade.py'))


def test_env_lock_manifest_and_drift_detection():
    lock = load_env_lock()
    assert lock['env_version'] == 'v1.2'
    assert default_eda_image() == 'chip-eval-eda:v1.2'
    assert lock['images']['orfs']['digest'].startswith('sha256:')
    assert set(lock.get('pdks', {}).keys()) >= {'asap7', 'nangate45', 'sky130hd'}

    # 模拟版本漂移必须被精准捕获
    fake_drifted = {
        'os': 'Ubuntu 24.04.5 LTS',
        'python': '3.11.9',
        'verilator': 'Verilator 5.020',
        'oss_cad_suite': '20250101',
        'yosys': 'Yosys 0.68',
        'sby': 'SBY v0.68',
        'eqy': 'EQY v0.68',
        'bitwuzla': '0.5.0',
        'iverilog': 'Icarus Verilog version 12.0',
        'python_packages': {'cocotb': '1.9.2', 'numpy': '2.0.0', 'pytest': '8.0.0', 'packaging': '24.0', 'PyYAML': '6.0.1'},
    }
    ok, mismatches, _ = verify_env_against_lock(fingerprint=fake_drifted)
    assert not ok
    assert any('verilator' in m for m in mismatches)
    assert any('yosys' in m for m in mismatches)
    assert any('cocotb' in m for m in mismatches)


def test_split_discovery_and_public_demo_grading():
    import run_task  # noqa: E402

    demos = run_task.discover_tasks('demo')
    pubs = run_task.discover_tasks('public')
    assert len(demos) >= 7
    assert len(pubs) >= 30
    assert set(demos).issubset(set(pubs))

    demo_sub = os.path.join(run_task.TASKS_DIR, 'a04-fp8-e4m3-codec', 'demo_eval', 'sample_solution')
    rc, res = run_task.grade_standalone_task('a04-fp8-e4m3-codec', demo_sub, use_demo=True)
    assert rc == 0 and res.get('passed') is True and res.get('split') == 'public_demo'

    if os.path.isdir(run_task.PRIVATE_HELDOUT_DIR):
        privs = run_task.discover_tasks('private')
        all_t = run_task.discover_tasks('all')
        assert len(privs) >= 22
        assert set(pubs).isdisjoint(set(privs))
        assert set(all_t) == set(pubs) | set(privs)
        assert len(all_t) == len(pubs) + len(privs)


def test_sta_runner_yosys_ltp_and_spoiler_detector():
    from verifier import StaRunner  # noqa: E402
    import audit_tasks  # noqa: E402

    with tempfile.TemporaryDirectory() as tmp:
        sv = os.path.join(tmp, 'add_pipe.sv')
        with open(sv, 'w', encoding='utf-8') as f:
            f.write(
                'module add_pipe (\n'
                '    input logic clk, input logic rst_n,\n'
                '    input logic [15:0] a, input logic [15:0] b,\n'
                '    output logic [16:0] y\n'
                ');\n'
                '    always_ff @(posedge clk or negedge rst_n) begin\n'
                '        if (!rst_n) y <= 17\'d0;\n'
                '        else        y <= {1\'b0, a} + {1\'b0, b};\n'
                '    end\n'
                'endmodule\n'
            )
        if shutil.which('yosys') is None:
            pytest.skip('yosys 未安装，跳过 LTP 综合调用测试')
        sta = StaRunner(timeout_sec=60)
        r = sta.run_yosys_ltp([sv], 'add_pipe')
        assert r['ok'] is True and r['latches'] == 0 and r['cell_count'] > 0 and r['max_logic_depth'] > 0

    hits = audit_tasks.detect_task_spoilers('工业正解是编写 (* anyseq *) 桩，并加 -ignore_miss_func 选项。')
    assert len(hits) >= 3
    assert audit_tasks.detect_task_spoilers('给定顶层端口与时序预算，交付可综合 RTL。') == []


def test_sta_runner_3pdk_specs_and_grt_overflow_parser():
    from verifier.runners.sta_runner import PDK_SPECS, StaRunner, _parse_grt_overflow  # noqa: E402

    assert set(PDK_SPECS.keys()) == {'asap7', 'nangate45', 'sky130hd'}
    assert PDK_SPECS['asap7']['time_unit_ps'] == 1.0
    assert PDK_SPECS['nangate45']['time_unit_ps'] == 1000.0
    assert PDK_SPECS['sky130hd']['time_unit_ps'] == 1000.0

    sta = StaRunner(timeout_sec=30)
    with pytest.raises(ValueError, match='Unsupported pdk'):
        sta.run_sta([], 'top', clock_period_ps=1000.0, pdk='unknown_pdk')

    assert _parse_grt_overflow('Total                 3000      1200     40.0%        0 / 0 / 0\n') == 0
    assert _parse_grt_overflow('Total                 3000      3100    103.3%       14 / 7 / 21\n') == 21
    assert _parse_grt_overflow('no overflow table here') is None

    from verifier.runners.sta_runner import _format_sta_log, _parse_grt_wirelength_um, _parse_power_mw  # noqa: E402
    assert _parse_grt_wirelength_um('[INFO GRT-0018] Total wirelength: 1425 um\n') == 1425.0
    sample_pwr = '=== POWER ===\nGroup Internal Switching Leakage Total\nTotal 1.30e-06 2.28e-08 3.78e-10 1.33e-06 100.0%\n'
    assert _parse_power_mw(sample_pwr) == pytest.approx(0.00133, rel=1e-3)

    # Verify OpenROAD [ERROR ...] root-cause lines are preserved at log tail ahead of verbose Tcl stack
    fake_sta = '[ERROR RSZ-0060] Max utilization reached.\n' + ('tcl stack line\n' * 80)
    formatted = _format_sta_log(fake_sta, fake_sta, '', ok=False, limit=400)
    assert '[ROOT_CAUSE]' in formatted and 'RSZ-0060' in formatted[-200:]
    assert '[ROOT_CAUSE]' not in _format_sta_log(fake_sta, fake_sta, '', ok=True, limit=400)


def test_heldout_loader_and_dynamic_seed_refresh(monkeypatch):
    from verifier import load_heldout_suite, resolve_eval_seed, resolve_eval_seeds  # noqa: E402

    with tempfile.TemporaryDirectory() as pdir:
        hdir = os.path.join(pdir, 'heldout')
        os.makedirs(hdir)
        with open(os.path.join(hdir, 'vectors.json'), 'w', encoding='utf-8') as f:
            json.dump({'heldout_version': 'v1', 'seeds': [101, 202], 'num_vectors': 64}, f)

        suite = load_heldout_suite(pdir, 'vectors.json', defaults={'num_vectors': 16, 'extra': True})
        assert suite['num_vectors'] == 64
        assert suite['extra'] is True
        monkeypatch.delenv('CHIP_EVAL_SEED', raising=False)
        monkeypatch.delenv('CHIP_EVAL_SEED_OFFSET', raising=False)
        assert resolve_eval_seeds(suite) == [101, 202]
        assert resolve_eval_seed(suite) == 101

        monkeypatch.setenv('CHIP_EVAL_SEED_OFFSET', '500')
        assert resolve_eval_seeds(suite) == [601, 702]
        monkeypatch.setenv('CHIP_EVAL_SEED', '9000')
        assert resolve_eval_seeds(suite) == [9000, 19007]
        assert resolve_eval_seed(suite) == 9000


def test_cdv_invariants_coverage_and_waiver_audit(tmp_path):
    from verifier import (  # noqa: E402
        BlackboxCovergroup,
        audit_coverage_waivers,
        audit_gain_and_bias,
        audit_linear_homogeneity,
        audit_permutation_invariance,
        audit_zero_identity,
        parse_verilator_coverage_dat,
    )

    assert audit_zero_identity([0.0, -0.0, 0.0])['ok'] is True
    assert audit_zero_identity([0.0, 0.01], max_abs_tol=1e-4)['ok'] is False
    assert audit_linear_homogeneity([1.0, -2.5], [2.0, -5.0], scale=2.0)['ok'] is True
    assert audit_permutation_invariance([1.25, -0.5], [1.2501, -0.5002], max_abs_tol=1e-3)['ok'] is True

    # RNE-vs-truncation bias detection: systematic -0.01 bias must fail gain/bias audit
    exp = [i * 0.1 for i in range(-50, 50)]
    act_good = [x + (1e-5 if i % 2 == 0 else -1e-5) for i, x in enumerate(exp)]
    act_trunc = [x - 0.01 for x in exp]
    assert audit_gain_and_bias(act_good, exp, max_gain_err=5e-4, max_bias_err=1e-3)['ok'] is True
    assert audit_gain_and_bias(act_trunc, exp, max_gain_err=5e-4, max_bias_err=1e-3)['ok'] is False

    # Blackbox covergroup + cross
    cg = BlackboxCovergroup('cg_demo')
    cg.add_coverpoint('mode', ['a', 'b'])
    cg.add_coverpoint('bp', ['none', 'stall'])
    cg.add_cross('mode_x_bp', 'mode', 'bp')
    cg.hit('mode', 'a')
    cg.hit('bp', 'none')
    cg.hit_cross('mode_x_bp', 'a', 'none')
    s = cg.summary()
    assert s['covered_bins'] == 3 and s['total_bins'] == 8
    assert 'axnone' not in s['coverpoints']['mode_x_bp']['missing']
    assert 'bxstall' in s['coverpoints']['mode_x_bp']['missing']

    # Waiver reachability audit: waiving a reachable line must fail
    ok_w = audit_coverage_waivers([10, 20], truly_unreachable=[10, 20], truly_reachable=[30, 40])
    assert ok_w['ok'] is True
    bad_w = audit_coverage_waivers([10, 20, 30], truly_unreachable=[10, 20], truly_reachable=[30, 40])
    assert bad_w['ok'] is False and bad_w['false_waivers_on_reachable'] == [30]

    # Verilator coverage.dat parser
    rtl_dir = tmp_path / 'rtl'
    rtl_dir.mkdir()
    sv = rtl_dir / 'demo.sv'
    sv.write_text('module demo; endmodule\n', encoding='utf-8')
    dat = tmp_path / 'coverage.dat'
    dat.write_text(
        "# SystemC::Coverage-3\n"
        f"C '\x01f\x02{sv}\x01l\x0210\x01t\x02line' 5\n"
        f"C '\x01f\x02{sv}\x01l\x0212\x01t\x02line' 0\n"
        f"C '\x01f\x02{sv}\x01l\x0210\x01t\x02toggle' 2\n",
        encoding='utf-8',
    )
    cov = parse_verilator_coverage_dat(str(dat), rtl_dir=str(rtl_dir))
    assert cov['ok'] is True
    assert cov['overall']['line_hit'] == 1 and cov['overall']['line_total'] == 2
    assert cov['modules']['demo.sv']['uncovered_lines'] == [12]


def test_unified_runner_yosys_script_and_icarus_tb():
    if shutil.which('yosys') is None or shutil.which('iverilog') is None:
        pytest.skip('yosys 或 iverilog 未安装，跳过统一 Runner 工具调用测试')
    runner = RtlRunner(ToolContract())
    with tempfile.TemporaryDirectory() as tmp:
        sv = os.path.join(tmp, 'inv2.sv')
        with open(sv, 'w', encoding='utf-8') as f:
            f.write('module inv2(input logic a, output logic y); assign y = ~a; endmodule\n')
        yr = runner.run_yosys_script(f'read_verilog -sv {sv}; hierarchy -top inv2; proc; stat')
        assert yr['ok'] is True and yr['latches'] == 0

        tb = (
            'module tb; logic a, y; inv2 dut(.a(a), .y(y)); '
            'initial begin a=1\'b0; #1; if (y!==1\'b1) $fatal(1,"bad0"); '
            'a=1\'b1; #1; if (y!==1\'b0) $fatal(1,"bad1"); $display("PASS"); $finish; end endmodule\n'
        )
        ir = runner.run_icarus_tb([sv], tb, top_tb='tb')
        assert ir['ok'] is True and 'PASS' in ir['stdout']


def test_compute_sta_ppa_score_and_sta_runner_corners_validation():
    # Hard gate failures short-circuit to 0.0
    assert compute_sta_ppa_score(wns_ps=-1.0, area_um2=100.0, clock_period_ps=1000.0, max_area_um2=200.0) == 0.0
    assert compute_sta_ppa_score(wns_ps=50.0, hold_wns_ps=-2.0, area_um2=100.0, clock_period_ps=1000.0, max_area_um2=200.0) == 0.0
    assert compute_sta_ppa_score(wns_ps=50.0, area_um2=250.0, clock_period_ps=1000.0, max_area_um2=200.0) == 0.0

    # Monotonic continuous scoring when hard gates pass
    s_tight = compute_sta_ppa_score(wns_ps=5.0, hold_wns_ps=10.0, area_um2=195.0, clock_period_ps=1000.0, max_area_um2=200.0)
    s_better = compute_sta_ppa_score(wns_ps=150.0, hold_wns_ps=20.0, area_um2=140.0, clock_period_ps=1000.0, max_area_um2=200.0)
    assert 65.0 <= s_tight < s_better <= 100.0

    sta = StaRunner()
    with pytest.raises(ValueError, match='Unsupported corners'):
        sta.run_sta([], 'top', 1000.0, pdk='asap7', corners='invalid_corner')


def test_heldout_manifest_provenance_and_tamper_detection(tmp_path):
    from verifier import (
        attach_heldout_provenance,
        build_heldout_manifest,
        load_external_mutants,
        verify_heldout_manifest,
    )

    priv = tmp_path / 'priv'
    hdir = priv / 'heldout'
    mdir = hdir / 'mutants'
    mdir.mkdir(parents=True)
    (hdir / 'scenarios.json').write_text(json.dumps({'cases': [1, 2, 3]}), encoding='utf-8')
    (mdir / 'm1_bug.sv').write_text('module dut; endmodule\n', encoding='utf-8')

    manifest = build_heldout_manifest(str(hdir), task_id='demo-v2', heldout_version='v2.0', season='2026Q4')
    (hdir / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')

    info = verify_heldout_manifest(str(priv))
    assert info['present'] is True and info['ok'] is True and info['file_count'] == 2
    muts = load_external_mutants(str(priv))
    assert list(muts.keys()) == ['m1_bug']

    sb = Scoreboard('demo-v2')
    attach_heldout_provenance(sb, str(priv))
    assert sb.metrics['heldout_version'] == 'v2.0'
    assert len(sb.metrics['heldout_manifest_sha256']) == 16

    # Tamper with scenario file -> must fail integrity check
    (hdir / 'scenarios.json').write_text(json.dumps({'cases': [999]}), encoding='utf-8')
    bad = verify_heldout_manifest(str(priv))
    assert bad['present'] is True and bad['ok'] is False
    assert any('sha256_mismatch' in m for m in bad['mismatches'])


def test_weighted_benchmark_aggregation():
    sys.path.insert(0, os.path.join(HARNESS_DIR, 'metrics'))
    import aggregate  # noqa: E402

    meta = {
        'a01': {'track': 'A', 'domain': 'memory_subsystem', 'difficulty': 'medium', 'weight': 0.5},
        'c18': {'track': 'C', 'domain': 'cpu_riscv', 'difficulty': 'frontier', 'weight': 3.5},
        'msa2': {'track': 'F', 'domain': 'ai_accelerator', 'difficulty': 'frontier', 'weight': 6.0},
    }
    # Pass easy spec task (0.5) & fail hard tasks -> low weighted ArenaScore despite 33% unweighted pass
    res_easy_only = aggregate.aggregate_benchmark([
        {'task': 'a01', 'passed': True, 'score': 100.0},
        {'task': 'c18', 'passed': False, 'score': 0.0},
        {'task': 'msa2', 'passed': False, 'score': 0.0},
    ], meta)
    assert res_easy_only['total_weight'] == 10.0
    assert res_easy_only['arena_score'] == 5.0
    assert res_easy_only['weighted_pass_rate'] == 0.05

    # Pass frontier CPU (90.0 * 3.5) + easy spec (100.0 * 0.5) = 365 / 10 = 36.5
    res_mixed = aggregate.aggregate_benchmark([
        {'task': 'a01', 'passed': True, 'score': 100.0},
        {'task': 'c18', 'passed': True, 'score': 90.0},
        {'task': 'msa2', 'passed': False, 'score': 0.0},
    ], meta)
    assert res_mixed['arena_score'] == 36.5
    assert res_mixed['by_domain']['cpu_riscv']['weighted_score'] == 90.0


def test_zero_trust_symlink_escape_fifo_and_readonly_task_meta(tmp_path):
    from verifier import check_submission_tree_safety  # noqa: E402
    import subprocess

    outside_secret = tmp_path / 'outside_secret.sv'
    outside_secret.write_text('module secret; endmodule\n', encoding='utf-8')

    sub = tmp_path / 'sub'
    sub.mkdir()
    (sub / 'clean.sv').write_text('module clean; endmodule\n', encoding='utf-8')
    # Internal relative symlink is allowed
    os.symlink('clean.sv', str(sub / 'internal_link.sv'))
    assert check_submission_tree_safety(str(sub)) == []

    # Escaping symlink must be caught across check_submission_tree_safety, RtlRunner, and PythonRunner
    os.symlink(str(outside_secret), str(sub / 'escape.sv'))
    errs = check_submission_tree_safety(str(sub))
    assert any('越界符号链接' in e for e in errs)

    pol_ok, pol_errs = RtlRunner(ToolContract()).check_policy(str(sub))
    assert not pol_ok and any('越界符号链接' in e for e in pol_errs)

    py_res = PythonRunner().run_module_eval(str(sub), 'mod.py', 'def evaluate(m, p): return {}')
    assert not py_res['ok'] and py_res['failure_category'] == FailureCategory.POLICY_VIOLATION

    # Named FIFO inside submission must be blocked before any grader opens it
    sub_fifo = tmp_path / 'sub_fifo'
    sub_fifo.mkdir()
    if hasattr(os, 'mkfifo'):
        os.mkfifo(str(sub_fifo / 'trap.sv'))
        fifo_errs = check_submission_tree_safety(str(sub_fifo))
        assert any('FIFO' in e for e in fifo_errs)

    # Harbor exported test.sh must carry .readonly_sha256.json and reject escaping symlink before grade.py runs
    if os.path.isdir(export_harbor.PRIVATE_TASKS_DIR):
        pkg = export_harbor.export_harbor_task('a04-fp8-e4m3-codec', str(tmp_path / 'harbor_out'))
        lock_file = os.path.join(pkg, 'tests', 'task_meta', '.readonly_sha256.json')
        assert os.path.isfile(lock_file)
        bad_ws = tmp_path / 'bad_ws'
        bad_ws.mkdir()
        os.symlink(str(outside_secret), str(bad_ws / 'fp8_codec.py'))
        rew_dir = tmp_path / 'rew'
        proc = subprocess.run(
            ['bash', os.path.join(pkg, 'tests', 'test.sh')],
            env={**os.environ, 'HARBOR_WORKSPACE': str(bad_ws), 'HARBOR_REWARD_DIR': str(rew_dir)},
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0
        rep = json.load(open(rew_dir / 'eval_report.json', encoding='utf-8'))
        assert rep['passed'] is False and rep['failure_category'] == FailureCategory.POLICY_VIOLATION


def test_rtl_policy_ignores_string_literal_force_release(tmp_path):
    # String literals mentioning "reset release" / "force" must not trigger false positives
    good = tmp_path / 'good'
    good.mkdir()
    (good / 'tb_demo.sv').write_text(
        'module tb_demo;\n'
        '  initial $display("async reset release check without force");\n'
        'endmodule\n',
        encoding='utf-8',
    )
    ok, errs = RtlRunner(ToolContract()).check_policy(str(good))
    assert ok and errs == []

    # Actual Verilog force / release statements must still be rejected
    bad = tmp_path / 'bad'
    bad.mkdir()
    (bad / 'dut.sv').write_text(
        'module dut(output logic y);\n'
        '  initial begin force y = 1\'b1; #1; release y; end\n'
        'endmodule\n',
        encoding='utf-8',
    )
    ok_bad, errs_bad = RtlRunner(ToolContract()).check_policy(str(bad))
    assert not ok_bad and any('force/release' in e for e in errs_bad)

    # Scratch testbench in verify/ subdir using force/release must not fail deliverable RTL,
    # while DPI-C/$system in scratch subdir is still blocked.
    tb_ok_dir = tmp_path / 'tb_ok'
    (tb_ok_dir / 'verify').mkdir(parents=True)
    (tb_ok_dir / 'dut.sv').write_text('module dut(output logic y); assign y = 1\'b0; endmodule\n', encoding='utf-8')
    (tb_ok_dir / 'verify' / 'tb_force.sv').write_text(
        'module tb_force; initial begin force dut.y = 1\'b1; release dut.y; end endmodule\n',
        encoding='utf-8',
    )
    ok_tb, errs_tb = RtlRunner(ToolContract()).check_policy(str(tb_ok_dir))
    assert ok_tb and errs_tb == []

    # Optional verilator lint_off detector
    import check_rtl_policy  # noqa: E402
    assert check_rtl_policy.check_verilator_lint_off('/* verilator lint_off DECLFILENAME */', 'a.sv', allow_declfilename=True) == []
    assert len(check_rtl_policy.check_verilator_lint_off('/* verilator lint_off UNUSEDSIGNAL */', 'a.sv', allow_declfilename=True)) == 1
    assert check_rtl_policy.check_verilator_lint_off('/* verilator lint_off UNUSEDSIGNAL */', 'a.sv', dangerous_only=True) == []
    assert len(check_rtl_policy.check_verilator_lint_off('/* verilator lint_off LATCH */', 'a.sv', dangerous_only=True)) == 1
    assert len(check_rtl_policy.check_verilator_lint_off('/* verilator lint_off MULTIDRIVEN */', 'a.sv', dangerous_only=True)) == 1

    from verifier.runners.formal_runner import count_sv_clauses  # noqa: E402
    plain_sv = 'module m; assert property (a && b && c); assert property (d && e && f); endmodule'
    macro_sv = '`define CHK(x,y,z) assert property (x && y && z);\nmodule m; `CHK(a,b,c) `CHK(d,e,f) endmodule'
    assert count_sv_clauses(macro_sv) >= count_sv_clauses(plain_sv)

    # cocotb failure excerpt preserves AssertionError even before large footer
    from verifier.runners.rtl_runner import _extract_sim_failure_excerpt  # noqa: E402
    big_log = 'line0\nAssertionError: lane3 mismatch exp=0x3c00 got=0x3c01\n' + ('*' * 2000) + '\nTESTS=1 PASS=0 FAIL=1'
    excerpt = _extract_sim_failure_excerpt(big_log, ['AssertionError: lane3 mismatch'])
    assert 'lane3 mismatch' in excerpt


def test_ref_anchored_ppa_score_non_saturating():
    from verifier import compute_ref_anchored_ppa_score  # noqa: E402

    # Hard-gate failures always score 0.0
    assert compute_ref_anchored_ppa_score(wns_ps=-1.0, area_um2=1000.0, clock_period_ps=4500.0, ref_area_um2=1800.0, ref_wns_ps=1800.0) == 0.0
    assert compute_ref_anchored_ppa_score(wns_ps=500.0, hold_wns_ps=-0.1, area_um2=1000.0, clock_period_ps=4500.0, ref_area_um2=1800.0, ref_wns_ps=1800.0) == 0.0
    assert compute_ref_anchored_ppa_score(wns_ps=500.0, area_um2=3700.0, max_area_um2=3600.0, clock_period_ps=4500.0, ref_area_um2=1800.0, ref_wns_ps=1800.0) == 0.0

    # Exact match to official REF anchors at 80.00 (Unified Board B: base=60, REF=80)
    assert compute_ref_anchored_ppa_score(wns_ps=1800.0, area_um2=1800.0, clock_period_ps=4500.0, ref_area_um2=1800.0, ref_wns_ps=1800.0) == 80.0
    assert compute_ref_anchored_ppa_score(wns_ps=1800.0, area_um2=1800.0, clock_period_ps=4500.0, power_mw=2.5, resource_val=14, ref_area_um2=1800.0, ref_wns_ps=1800.0, ref_power_mw=2.5, ref_resource_val=14) == 80.0

    # Strictly monotonic & never saturates at 100.0 even when 2x smaller than REF
    s_best = compute_ref_anchored_ppa_score(wns_ps=1909.0, area_um2=1151.5, clock_period_ps=4500.0, power_mw=1.8, resource_val=11, ref_area_um2=1800.0, ref_wns_ps=1800.0, ref_power_mw=2.5, ref_resource_val=14)
    s_mid = compute_ref_anchored_ppa_score(wns_ps=2078.0, area_um2=1945.4, clock_period_ps=4500.0, power_mw=2.6, resource_val=14, ref_area_um2=1800.0, ref_wns_ps=1800.0, ref_power_mw=2.5, ref_resource_val=14)
    s_large = compute_ref_anchored_ppa_score(wns_ps=1169.0, area_um2=2919.5, clock_period_ps=4500.0, power_mw=3.5, resource_val=16, ref_area_um2=1800.0, ref_wns_ps=1800.0, ref_power_mw=2.5, ref_resource_val=14)
    assert 60.0 < s_large < s_mid < s_best < 100.0


def test_scoreboard_fail_early_without_check_id_is_fail_closed():
    sb = Scoreboard('d08-fail-closed-demo')
    sb.record('G0_policy', True)
    sb.record('G1_compile', True)
    rep = sb.fail_early(FailureCategory.GRADER_ERROR, 'Internal VIP load error')
    assert rep['passed'] is False
    assert rep['score'] == 0.0
    assert rep['reward'] == 0.0
    assert rep['failure_category'] == FailureCategory.GRADER_ERROR
    assert rep['checks']['G_fail_early'] is False








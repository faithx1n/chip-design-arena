"""Unit tests for the 4-mechanism leaderboard reporting engine."""

from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'harness', 'metrics'))

import leaderboard as lb  # noqa: E402


def _make_catalog():
    return {
        't_core_1': {'task_id': 't_core_1', 'split': 'public', 'difficulty': 'easy', 'weight': 1.0, 'task_kind': 'from_scratch'},
        't_core_2': {'task_id': 't_core_2', 'split': 'public_demo', 'difficulty': 'medium', 'weight': 2.0, 'task_kind': 'refactor'},
        't_frontier_pub': {'task_id': 't_frontier_pub', 'split': 'public', 'difficulty': 'hard', 'weight': 3.0, 'task_kind': 'refactor'},
        't_priv_core': {'task_id': 't_priv_core', 'split': 'private_heldout', 'difficulty': 'medium', 'weight': 2.0, 'task_kind': 'debug'},
        't_priv_front': {
            'task_id': 't_priv_front',
            'split': 'private_heldout',
            'difficulty': 'hard',
            'weight': 3.0,
            'base_snapshot': 'demo_hw/v1.0',
            'task_kind': 'debug',
        },
    }


def test_classify_four_slices():
    cat = _make_catalog()
    assert lb.classify_task_slices('t_core_1', cat['t_core_1']) == ['overall', 'core']
    assert lb.classify_task_slices('t_frontier_pub', cat['t_frontier_pub']) == ['overall', 'frontier_subsystem']
    assert lb.classify_task_slices('t_priv_core', cat['t_priv_core']) == ['overall', 'private_heldout']
    assert lb.classify_task_slices('t_priv_front', cat['t_priv_front']) == [
        'overall',
        'frontier_subsystem',
        'private_heldout',
    ]


def test_pareto_multitrial_pass_pow_k_and_attribution(tmp_path):
    cat = _make_catalog()
    records = []

    # Model A + Harness X: cheap, passes core reliably (3/3), fails frontier (0/3)
    for k in range(3):
        records.extend([
            {'task_id': 't_core_1', 'trial_id': f'r{k}', 'model': 'ModelA', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': True, 'failure_category': 'pass', 'cost_usd': 0.1, 'duration_sec': 60.0},
            {'task_id': 't_core_2', 'trial_id': f'r{k}', 'model': 'ModelA', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': True, 'failure_category': 'pass', 'cost_usd': 0.1, 'duration_sec': 70.0},
            {'task_id': 't_frontier_pub', 'trial_id': f'r{k}', 'model': 'ModelA', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': False, 'failure_category': 'ppa_miss', 'cost_usd': 0.2, 'duration_sec': 200.0},
            {'task_id': 't_priv_front', 'trial_id': f'r{k}', 'model': 'ModelA', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': False, 'failure_category': 'timeout', 'cost_usd': 0.2, 'duration_sec': 1800.0},
        ])

    # Model B + Harness Y: higher cost, passes core (3/3) and 1 frontier (2/3 -> pass@3=1, pass^3=0)
    for k in range(3):
        records.extend([
            {'task_id': 't_core_1', 'trial_id': f'r{k}', 'model': 'ModelB', 'agent_harness': 'HarnessY', 'agent_version': '2.0', 'passed': True, 'failure_category': 'pass', 'cost_usd': 0.5, 'duration_sec': 100.0},
            {'task_id': 't_core_2', 'trial_id': f'r{k}', 'model': 'ModelB', 'agent_harness': 'HarnessY', 'agent_version': '2.0', 'passed': True, 'failure_category': 'pass', 'cost_usd': 0.5, 'duration_sec': 110.0},
            {'task_id': 't_frontier_pub', 'trial_id': f'r{k}', 'model': 'ModelB', 'agent_harness': 'HarnessY', 'agent_version': '2.0', 'passed': (k < 2), 'failure_category': 'pass' if k < 2 else 'formal_cex', 'cost_usd': 0.8, 'duration_sec': 300.0},
            {'task_id': 't_priv_front', 'trial_id': f'r{k}', 'model': 'ModelB', 'agent_harness': 'HarnessY', 'agent_version': '2.0', 'passed': True, 'failure_category': 'pass', 'cost_usd': 1.0, 'duration_sec': 400.0},
        ])

    # Model C + Harness X: dominated (more expensive and lower accuracy than ModelB)
    for k in range(3):
        records.extend([
            {'task_id': 't_core_1', 'trial_id': f'r{k}', 'model': 'ModelC', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': True, 'failure_category': 'pass', 'cost_usd': 2.0, 'duration_sec': 500.0},
            {'task_id': 't_core_2', 'trial_id': f'r{k}', 'model': 'ModelC', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': False, 'failure_category': 'lint_error', 'cost_usd': 2.0, 'duration_sec': 500.0},
            {'task_id': 't_frontier_pub', 'trial_id': f'r{k}', 'model': 'ModelC', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': False, 'failure_category': 'func_mismatch', 'cost_usd': 2.0, 'duration_sec': 500.0},
            {'task_id': 't_priv_front', 'trial_id': f'r{k}', 'model': 'ModelC', 'agent_harness': 'HarnessX', 'agent_version': '1.0', 'passed': False, 'failure_category': 'func_mismatch', 'cost_usd': 2.0, 'duration_sec': 500.0},
        ])

    report = lb.build_leaderboard(records, catalog=cat)
    assert report['canary_guid'].startswith('chip-design-arena:')
    assert len(report['entries']) == 3

    by_id = {e['entry_id']: e for e in report['entries']}
    ea = by_id['ModelA + HarnessX (1.0)']
    eb = by_id['ModelB + HarnessY (2.0)']
    ec = by_id['ModelC + HarnessX (1.0)']

    # Ranking & stratification
    assert eb['rank'] == 1
    assert ea['slices']['core']['pass_rate'] == 1.0
    assert ea['slices']['frontier_subsystem']['pass_rate'] == 0.0
    assert eb['slices']['private_heldout']['pass_rate'] == 1.0

    # pass@k vs pass^k on ModelB (t_frontier_pub passed 2/3 trials)
    assert eb['slices']['overall']['pass_at_k'] == 1.0
    assert eb['slices']['overall']['pass_pow_k'] == 0.75
    assert eb['slices']['overall']['trial_std'] is not None

    # Pareto frontier: ModelA (cheapest) and ModelB (highest pass) are Pareto-optimal; ModelC is dominated
    assert ea['pareto_cost_optimal'] is True
    assert eb['pareto_cost_optimal'] is True
    assert ec['pareto_cost_optimal'] is False

    # Failure attribution buckets
    assert ea['failure_counts']['ppa'] == 3
    assert ea['failure_counts']['timeout'] == 3
    assert eb['failure_counts']['formal'] == 1
    assert ec['failure_counts']['lint'] == 3
    assert ec['failure_counts']['func'] == 6

    # Bundle output (JSON + Markdown + 3 SVGs)
    paths = lb.write_leaderboard_bundle(report, str(tmp_path))
    for k, p in paths.items():
        assert os.path.isfile(p), f'Missing output artifact {k}: {p}'
    assert '<svg' in open(paths['pareto_cost_svg'], encoding='utf-8').read()
    assert '<svg' in open(paths['failure_attribution_svg'], encoding='utf-8').read()
    md = open(paths['markdown'], encoding='utf-8').read()
    assert report['canary_guid'] in md
    assert 'Frontier Subsystem' in md


def test_harbor_trial_ingestion(tmp_path):
    trial_dir = tmp_path / 'trial_e15'
    (trial_dir / 'verifier').mkdir(parents=True)
    with open(trial_dir / 'result.json', 'w', encoding='utf-8') as f:
        json.dump({
            'task_name': 'e15-asap7-mac-sta-timing-closure',
            'trial_name': 'e15__abc',
            'started_at': '2026-12-07T10:00:00Z',
            'finished_at': '2026-12-07T10:05:00Z',
            'config': {'agent': {'name': 'mcode', 'model_name': 'test-model', 'version': '0.1'}},
            'agent_result': {'cost_usd': 0.42},
            'verifier_result': {'rewards': {'passed': 0, 'reward': 0.0}},
        }, f)
    with open(trial_dir / 'verifier' / 'eval_result.json', 'w', encoding='utf-8') as f:
        json.dump({'passed': False, 'failure_category': 'ppa_miss'}, f)

    recs = lb.load_records_from_path(str(tmp_path))
    assert len(recs) == 1
    assert recs[0]['model'] == 'test-model'
    assert recs[0]['agent_harness'] == 'mcode'
    assert recs[0]['passed'] is False
    assert recs[0]['failure_category'] == 'ppa_miss'
    assert recs[0]['cost_usd'] == 0.42
    assert recs[0]['duration_sec'] == 300.0


def test_strict_timeout_policy_scores_zero(tmp_path):
    trial_dir = tmp_path / 'trial_to'
    trial_dir.mkdir(parents=True)
    with open(trial_dir / 'result.json', 'w', encoding='utf-8') as f:
        json.dump({
            'task_name': 'f13-fa3-mac-softmax-pingpong',
            'trial_name': 'f13__to',
            'config': {'agent': {'name': 'mcode', 'model_name': 'test-model'}},
            'exception_info': {'exception_type': 'AgentTimeoutError'},
            'verifier_result': {'rewards': {'passed': 1, 'reward': 1.0, 'score': 100.0}},
        }, f)
    # Default Harbor / Terminal-Bench standard: saved & verified deliverable at cutoff counts
    default_recs = lb.load_records_from_path(str(tmp_path))
    assert default_recs[0]['passed'] is True
    assert default_recs[0]['score'] == 100.0
    strict_recs = lb.load_records_from_path(str(tmp_path), strict_timeout=True)
    assert strict_recs[0]['passed'] is False
    assert strict_recs[0]['failure_category'] == 'timeout'
    lenient_recs = lb.load_records_from_path(str(tmp_path), strict_timeout=False)
    assert lenient_recs[0]['passed'] is True


def test_tech_slices_3pdk_and_grt():
    cat = {
        't_sky': {'task_id': 't_sky', 'split': 'public', 'constraints': {'pdk': 'sky130hd', 'sta_mode': 'synth_sta'}},
        't_ng45': {'task_id': 't_ng45', 'split': 'public', 'constraints': {'pdk': 'nangate45', 'sta_mode': 'synth_sta'}},
        't_a7_grt': {'task_id': 't_a7_grt', 'split': 'public', 'constraints': {'pdk': 'asap7', 'sta_mode': 'global_route_sta'}},
    }
    assert lb.classify_tech_slices(cat['t_sky']) == ['sky130hd']
    assert lb.classify_tech_slices(cat['t_ng45']) == ['nangate45']
    assert lb.classify_tech_slices(cat['t_a7_grt']) == ['asap7', 'global_route_sta']

    recs = [
        {'task_id': 't_sky', 'trial_id': 'r0', 'model': 'M', 'agent_harness': 'H', 'passed': True, 'failure_category': 'pass'},
        {'task_id': 't_ng45', 'trial_id': 'r0', 'model': 'M', 'agent_harness': 'H', 'passed': True, 'failure_category': 'pass'},
        {'task_id': 't_a7_grt', 'trial_id': 'r0', 'model': 'M', 'agent_harness': 'H', 'passed': False, 'failure_category': 'ppa_miss'},
    ]
    rep = lb.build_leaderboard(recs, catalog=cat)
    ts = rep['entries'][0]['tech_slices']
    assert ts['sky130hd']['pass_rate'] == 1.0
    assert ts['nangate45']['pass_rate'] == 1.0
    assert ts['asap7']['pass_rate'] == 0.0
    assert ts['global_route_sta']['pass_rate'] == 0.0
    md = lb.render_markdown_report(rep)
    assert 'Sky130 (130nm)' in md and 'GRT-STA (Routed RC)' in md


def test_weighted_arena_score_ranking():
    cat = {
        't_spec_easy': {'task_id': 't_spec_easy', 'split': 'public', 'difficulty': 'medium', 'weight': 0.5},
        't_spec_2': {'task_id': 't_spec_2', 'split': 'public', 'difficulty': 'medium', 'weight': 0.5},
        't_front_hw': {'task_id': 't_front_hw', 'split': 'private_heldout', 'difficulty': 'frontier', 'weight': 3.5},
    }
    recs = [
        # EasyBot passes 2/3 tasks (66.7% raw), both weight 0.5 -> weighted 1.0 / 4.5 = 22.22
        {'task_id': 't_spec_easy', 'trial_id': 'r0', 'model': 'EasyBot', 'agent_harness': 'H', 'passed': True, 'score': 100.0, 'failure_category': 'pass'},
        {'task_id': 't_spec_2', 'trial_id': 'r0', 'model': 'EasyBot', 'agent_harness': 'H', 'passed': True, 'score': 100.0, 'failure_category': 'pass'},
        {'task_id': 't_front_hw', 'trial_id': 'r0', 'model': 'EasyBot', 'agent_harness': 'H', 'passed': False, 'score': 0.0, 'failure_category': 'ppa_miss'},
        # ChipAce passes 1/3 tasks (33.3% raw), frontier weight 3.5 @ PPA score 90.0 -> 315 / 4.5 = 70.00
        {'task_id': 't_spec_easy', 'trial_id': 'r0', 'model': 'ChipAce', 'agent_harness': 'H', 'passed': False, 'score': 0.0, 'failure_category': 'func_mismatch'},
        {'task_id': 't_spec_2', 'trial_id': 'r0', 'model': 'ChipAce', 'agent_harness': 'H', 'passed': False, 'score': 0.0, 'failure_category': 'func_mismatch'},
        {'task_id': 't_front_hw', 'trial_id': 'r0', 'model': 'ChipAce', 'agent_harness': 'H', 'passed': True, 'score': 90.0, 'failure_category': 'pass'},
    ]
    rep = lb.build_leaderboard(recs, catalog=cat)
    assert rep['entries'][0]['model'] == 'ChipAce'
    assert rep['entries'][0]['arena_score'] == 70.0
    assert rep['entries'][1]['model'] == 'EasyBot'
    assert rep['entries'][1]['arena_score'] == 22.22
    md = lb.render_markdown_report(rep)
    assert 'ArenaScore (0-100)' in md and '**70.00**' in md


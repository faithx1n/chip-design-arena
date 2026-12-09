#!/usr/bin/env python3
"""Chip Design Arena 榜单聚合与多维分析引擎（难度加权融合主榜 ArenaScore + 4 大外围机制）。

实现单一抗饱和加权总榜（Fusion Board B: ArenaScore ∈ [0, 100]）与 4 项标准化榜单外围机制：
  1. 成本 / 耗时帕累托前沿（Pass Rate vs Total Cost USD / Mean Wall-Clock Latency）与 SVG 散点图；
  2. 四切面拆层统计（Overall / Core / Frontier Subsystem / Private Held-out）；
  3. 多 Trial 稳定性与不确定度（mean ± 95% CI、pass@k、pass^k 工程可靠性）；
  4. 透明披露与防污染契约（Canary GUID、冻结版本标签、显式 Model + Agent Harness 组合、
     以及按 lint / func / formal / ppa / timeout 拆解的失败归因堆叠柱状图）。

用法示例：
  python3 harness/metrics/leaderboard.py \
      --manifest /path/to/runs_manifest.json \
      --out-dir /path/to/report_out
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import statistics
import sys
from collections import defaultdict
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CANARY_PATH = os.path.join(ROOT, 'BENCHMARK_CANARY.json')

SLICE_ORDER = ('overall', 'core', 'frontier_subsystem', 'private_heldout')
SLICE_LABELS = {
    'overall': 'Overall',
    'core': 'Core',
    'frontier_subsystem': 'Frontier Subsystem',
    'private_heldout': 'Private Held-out',
}
TECH_SLICE_ORDER = ('sky130hd', 'nangate45', 'asap7', 'global_route_sta')
TECH_SLICE_LABELS = {
    'sky130hd': 'Sky130 (130nm)',
    'nangate45': 'Nangate45 (45nm)',
    'asap7': 'ASAP7 (7nm)',
    'global_route_sta': 'GRT-STA (Routed RC)',
}

FAILURE_BUCKETS = ('lint', 'func', 'formal', 'ppa', 'timeout', 'other')
FAILURE_BUCKET_COLORS = {
    'lint': '#e07a5f',
    'func': '#3d405b',
    'formal': '#6d597a',
    'ppa': '#f2cc8f',
    'timeout': '#c1121f',
    'other': '#8d99ae',
}

_CAT_TO_BUCKET = {
    'lint_error': 'lint',
    'compile_error': 'lint',
    'synth_error': 'lint',
    'synth_latch': 'lint',
    'g2_synth_latch': 'lint',
    'func_mismatch': 'func',
    'g1_function': 'func',
    'g1b_invalid_tb': 'func',
    'g1b_test_strength': 'func',
    'mutant_escaped': 'func',
    'missing_file': 'func',
    'policy_violation': 'func',
    'formal_cex': 'formal',
    'formal_vacuous': 'formal',
    'formal_timeout': 'formal',
    'ppa_miss': 'ppa',
    'g3_timing': 'ppa',
    'g4_drc': 'ppa',
    'timeout': 'timeout',
}


def load_canary_manifest(path: str | None = None) -> dict[str, Any]:
    p = path or CANARY_PATH
    if os.path.isfile(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return {
        'benchmark_name': 'Chip Design Arena',
        'release_tag': 'unreleased',
        'canary_guid': 'unknown',
        'anti_contamination_notice': '',
    }


def map_failure_bucket(category: str | None) -> str:
    if not category:
        return 'other'
    c = str(category).strip().lower()
    if c == 'pass':
        return 'pass'
    if c in _CAT_TO_BUCKET:
        return _CAT_TO_BUCKET[c]
    if 'timeout' in c:
        return 'timeout'
    if 'formal' in c or 'cex' in c:
        return 'formal'
    if 'ppa' in c or 'timing' in c or 'area' in c or 'drc' in c:
        return 'ppa'
    if 'lint' in c or 'synth' in c or 'latch' in c or 'compile' in c:
        return 'lint'
    if 'func' in c or 'mutant' in c or 'missing' in c or 'policy' in c:
        return 'func'
    return 'other'


def load_task_catalog(root_dir: str = ROOT, include_private: bool = False) -> dict[str, dict[str, Any]]:
    """读取任务元数据目录，用于四切面（Overall / Core / Frontier / Private Held-out）归类。"""
    catalog: dict[str, dict[str, Any]] = {}
    pub_root = os.path.join(root_dir, 'tasks')
    if os.path.isdir(pub_root):
        for tid in sorted(os.listdir(pub_root)):
            tj = os.path.join(pub_root, tid, 'task.json')
            if os.path.isfile(tj):
                with open(tj, encoding='utf-8') as f:
                    meta = json.load(f)
                catalog[meta.get('task_id', tid)] = meta

    if include_private:
        priv_heldout = os.path.join(root_dir, 'private', 'heldout_tasks')
        if os.path.isdir(priv_heldout):
            for tid in sorted(os.listdir(priv_heldout)):
                tj = os.path.join(priv_heldout, tid, 'spec', 'task.json')
                if os.path.isfile(tj):
                    with open(tj, encoding='utf-8') as f:
                        meta = json.load(f)
                    meta.setdefault('split', 'private_heldout')
                    catalog[meta.get('task_id', tid)] = meta
    return catalog


def classify_task_slices(task_id: str, meta: dict[str, Any] | None = None, split_hint: str | None = None) -> list[str]:
    """返回任务所属的切面列表（总包含 overall）。"""
    meta = meta or {}
    split = str(meta.get('split') or split_hint or 'public').lower()
    diff = str(meta.get('difficulty') or '').lower()
    kind = str(meta.get('task_kind') or '').lower()
    has_snap = bool(meta.get('base_snapshot'))

    slices = ['overall']
    is_frontier = (diff in ('hard', 'frontier')) or has_snap or (kind == 'end_to_end')
    if is_frontier:
        slices.append('frontier_subsystem')
    if split == 'private_heldout':
        slices.append('private_heldout')
    elif not is_frontier:
        slices.append('core')
    return slices


def classify_tech_slices(meta: dict[str, Any] | None = None) -> list[str]:
    """返回任务所属的工艺 / 平台技术切片（Sky130 / Nangate45 / ASAP7 / GRT-STA）。"""
    meta = meta or {}
    constraints = meta.get('constraints') if isinstance(meta.get('constraints'), dict) else {}
    out: list[str] = []
    pdk = str(constraints.get('pdk') or meta.get('pdk') or '').strip().lower()
    if pdk in ('sky130hd', 'nangate45', 'asap7'):
        out.append(pdk)
    sta_mode = str(constraints.get('sta_mode') or '').strip().lower()
    if sta_mode == 'global_route_sta':
        out.append('global_route_sta')
    return out


def _parse_single_record(
    raw: dict[str, Any],
    default_meta: dict[str, Any],
    *,
    strict_timeout: bool = False,
) -> dict[str, Any] | None:
    """兼容 Harbor trial result.json 与 run_task.py EvalResult JSON，统一归一化为单条 Trial 记录。

    默认遵循 Harbor / Terminal-Bench 标准（strict_timeout=False）：对超时截断时已落盘并通过全部离线门禁的交付物正常计分；
    传入 strict_timeout=True 时，触发 AgentTimeoutError 的试验强制归零（passed=False, failure_category='timeout'）。
    """
    # Case 1: Harbor trial result.json
    if 'task_name' in raw and ('verifier_result' in raw or 'agent_result' in raw):
        task_id = str(raw['task_name'])
        vr = raw.get('verifier_result') or {}
        rewards = vr.get('rewards') or {}
        if 'passed' in rewards:
            passed = bool(float(rewards['passed']) >= 0.5)
        elif 'reward' in rewards:
            passed = bool(float(rewards['reward']) >= 0.5)
        else:
            passed = False

        exc = raw.get('exception_info')
        etype = str(exc.get('exception_type') or '') if isinstance(exc, dict) else ''
        if strict_timeout and 'Timeout' in etype:
            passed = False
            failure_cat = 'timeout'
        else:
            failure_cat = 'pass' if passed else 'unknown'
            if not passed and etype:
                failure_cat = 'timeout' if 'Timeout' in etype else etype.lower()

        if passed:
            if isinstance(rewards.get('score'), (int, float)):
                score_val = max(0.0, min(100.0, float(rewards['score'])))
            elif isinstance(rewards.get('reward'), (int, float)):
                rv = float(rewards['reward'])
                score_val = max(0.0, min(100.0, rv * 100.0 if rv <= 1.0 else rv))
            else:
                score_val = 100.0
        else:
            score_val = 0.0

        ar = raw.get('agent_result') or {}
        cost_usd = ar.get('cost_usd')
        if cost_usd is None:
            cost_usd = default_meta.get('cost_per_trial_usd')

        duration_sec = None
        st = raw.get('started_at')
        et = raw.get('finished_at')
        if isinstance(raw.get('duration_sec'), (int, float)):
            duration_sec = float(raw['duration_sec'])
        elif isinstance(st, str) and isinstance(et, str):
            try:
                from datetime import datetime
                t0 = datetime.fromisoformat(st.replace('Z', '+00:00'))
                t1 = datetime.fromisoformat(et.replace('Z', '+00:00'))
                duration_sec = max(0.0, (t1 - t0).total_seconds())
            except ValueError:
                duration_sec = None

        cfg = raw.get('config') or {}
        ag_cfg = cfg.get('agent') or {}
        model = default_meta.get('model') or ag_cfg.get('model_name') or 'unknown_model'
        harness = default_meta.get('agent_harness') or ag_cfg.get('name') or 'unknown_harness'
        harness_ver = default_meta.get('agent_version') or ag_cfg.get('version') or ''

        return {
            'task_id': task_id,
            'trial_id': str(raw.get('trial_name') or raw.get('id') or 'trial_0'),
            'model': str(model),
            'agent_harness': str(harness),
            'agent_version': str(harness_ver),
            'passed': passed,
            'score': score_val,
            'failure_category': failure_cat,
            'cost_usd': float(cost_usd) if isinstance(cost_usd, (int, float)) else None,
            'duration_sec': duration_sec,
            'split': default_meta.get('split'),
        }

    # Case 2: run_task.py EvalResult / metrics.json
    if 'task' in raw and ('passed' in raw or 'reward' in raw):
        task_id = str(raw['task'])
        passed = bool(raw['passed']) if isinstance(raw.get('passed'), bool) else bool(float(raw.get('reward', 0.0)) >= 0.5)
        failure_cat = 'pass' if passed else str(raw.get('failure_category') or 'unknown')
        raw_sc = raw.get('score')
        if isinstance(raw_sc, dict):
            raw_sc = raw_sc.get('core_score', 100.0 if passed else 0.0)
        score_val = max(0.0, min(100.0, float(raw_sc))) if (passed and isinstance(raw_sc, (int, float))) else (100.0 if passed else 0.0)
        cost_obj = raw.get('cost') if isinstance(raw.get('cost'), dict) else {}
        cost_usd = raw.get('cost_usd')
        if cost_usd is None and isinstance(cost_obj.get('cost_usd'), (int, float)):
            cost_usd = cost_obj['cost_usd']
        duration_sec = raw.get('duration_sec')
        if duration_sec is None and isinstance(cost_obj.get('wall_clock_sec'), (int, float)):
            duration_sec = cost_obj['wall_clock_sec']

        return {
            'task_id': task_id,
            'trial_id': str(raw.get('trial_id') or 'trial_0'),
            'model': str(raw.get('model') or default_meta.get('model') or 'unknown_model'),
            'agent_harness': str(raw.get('agent_harness') or default_meta.get('agent_harness') or 'unknown_harness'),
            'agent_version': str(raw.get('agent_version') or default_meta.get('agent_version') or ''),
            'passed': passed,
            'score': score_val,
            'failure_category': failure_cat,
            'cost_usd': float(cost_usd) if isinstance(cost_usd, (int, float)) else None,
            'duration_sec': float(duration_sec) if isinstance(duration_sec, (int, float)) else None,
            'split': raw.get('split') or default_meta.get('split'),
        }
    return None


def load_records_from_path(
    path: str,
    default_meta: dict[str, Any] | None = None,
    *,
    strict_timeout: bool = False,
) -> list[dict[str, Any]]:
    """从单个 JSON 文件、JSONL 或 Harbor/run_task 结果目录递归加载所有 Trial 记录。"""
    default_meta = default_meta or {}
    records: list[dict[str, Any]] = []

    if os.path.isfile(path):
        if path.endswith('.jsonl'):
            with open(path, encoding='utf-8') as f:
                for line in f:
                    if not line.strip():
                        continue
                    rec = _parse_single_record(json.loads(line), default_meta, strict_timeout=strict_timeout)
                    if rec:
                        records.append(rec)
        else:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        rec = _parse_single_record(item, default_meta, strict_timeout=strict_timeout)
                        if rec:
                            records.append(rec)
            elif isinstance(data, dict):
                rec = _parse_single_record(data, default_meta, strict_timeout=strict_timeout)
                if rec:
                    records.append(rec)
        return records

    if os.path.isdir(path):
        for base, dirs, files in os.walk(path):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__pycache__')
            # Harbor trial folder: result.json + optional verifier/eval_result.json
            if 'result.json' in files:
                rp = os.path.join(base, 'result.json')
                try:
                    raw = json.load(open(rp, encoding='utf-8'))
                except Exception:
                    continue
                if isinstance(raw, dict) and 'task_name' in raw:
                    rec = _parse_single_record(raw, default_meta, strict_timeout=strict_timeout)
                    if rec:
                        # Enrich score and failure_category from verifier/eval_report.json
                        for ev_name in ('eval_report.json', 'eval_result.json'):
                            ev_path = os.path.join(base, 'verifier', ev_name)
                            if os.path.isfile(ev_path):
                                try:
                                    ev = json.load(open(ev_path, encoding='utf-8'))
                                    if rec['passed'] and isinstance(ev.get('score'), (int, float)):
                                        rec['score'] = max(0.0, min(100.0, float(ev['score'])))
                                    if not rec['passed'] and rec['failure_category'] != 'timeout' and ev.get('failure_category'):
                                        rec['failure_category'] = str(ev['failure_category'])
                                    break
                                except Exception:
                                    pass
                        records.append(rec)
                    continue
            for fn in sorted(files):
                if fn in ('metrics.json', 'eval_result.json') and os.path.basename(base) != 'verifier':
                    fp = os.path.join(base, fn)
                    try:
                        raw = json.load(open(fp, encoding='utf-8'))
                    except Exception:
                        continue
                    if isinstance(raw, dict):
                        rec = _parse_single_record(raw, default_meta, strict_timeout=strict_timeout)
                        if rec:
                            records.append(rec)
    return records


def _wilson_ci95(p: float, n: int) -> tuple[float, float]:
    """Wilson 95% 置信区间，适用于小样本与边界比例（0% / 100%）。"""
    if n <= 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) / n) + (z * z) / (4.0 * n * n))
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def compute_pareto_frontier(points: list[dict[str, Any]], x_key: str, y_key: str = 'overall_pass_rate') -> set[str]:
    """计算最小化 x_key（成本/耗时）、最大化 y_key（通过率）的帕累托最优集合。"""
    valid = [
        p for p in points
        if isinstance(p.get(x_key), (int, float)) and isinstance(p.get(y_key), (int, float))
    ]
    frontier: set[str] = set()
    for a in valid:
        dominated = False
        for b in valid:
            if a['entry_id'] == b['entry_id']:
                continue
            if b[x_key] <= a[x_key] and b[y_key] >= a[y_key] and (b[x_key] < a[x_key] or b[y_key] > a[y_key]):
                dominated = True
                break
        if not dominated:
            frontier.add(a['entry_id'])
    return frontier


def build_leaderboard(
    records: list[dict[str, Any]],
    catalog: dict[str, dict[str, Any]] | None = None,
    canary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """汇总 Trial 记录，生成完整的 4 机制榜单数据结构。"""
    catalog = catalog if catalog is not None else load_task_catalog()
    canary = canary if canary is not None else load_canary_manifest()

    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        key = (r['model'], r['agent_harness'], r.get('agent_version', ''))
        grouped[key].append(r)

    entries: list[dict[str, Any]] = []
    for (model, harness, hver), recs in sorted(grouped.items()):
        entry_id = f'{model} + {harness}' + (f' ({hver})' if hver else '')
        by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in recs:
            by_task[r['task_id']].append(r)

        trial_counts = [len(v) for v in by_task.values()]
        min_k = min(trial_counts) if trial_counts else 0
        max_k = max(trial_counts) if trial_counts else 0

        # Four stratified slices
        slices_summary: dict[str, dict[str, Any]] = {}
        for sl in SLICE_ORDER:
            sl_tasks = []
            for tid, trecs in sorted(by_task.items()):
                tslices = classify_task_slices(tid, catalog.get(tid), trecs[0].get('split'))
                if sl in tslices:
                    sl_tasks.append((tid, trecs))
            n_tasks = len(sl_tasks)
            if n_tasks == 0:
                slices_summary[sl] = {
                    'n_tasks': 0,
                    'n_trials': 0,
                    'pass_rate': None,
                    'ci95': None,
                    'trial_std': None,
                    'pass_at_k': None,
                    'pass_pow_k': None,
                }
                continue

            task_rates = [sum(1 for t in tr if t['passed']) / len(tr) for _, tr in sl_tasks]
            mean_pr = sum(task_rates) / n_tasks
            n_trials = sum(len(tr) for _, tr in sl_tasks)
            # Multi-trial uncertainty: across-task SE if k=1 else Wilson / empirical spread
            if max_k > 1:
                k_common = min(len(tr) for _, tr in sl_tasks)
                # Compute per-trial index pass rates for trial-level std when aligned
                per_trial_scores = [
                    sum(1 for _, tr in sl_tasks if tr[j]['passed']) / n_tasks
                    for j in range(k_common)
                ]
                t_std = round(statistics.stdev(per_trial_scores), 4) if len(per_trial_scores) >= 2 else 0.0
            else:
                t_std = None

            ci_lo, ci_hi = _wilson_ci95(mean_pr, n_trials)
            pass_at_k = sum(1 for _, tr in sl_tasks if any(t['passed'] for t in tr)) / n_tasks
            pass_pow_k = sum(1 for _, tr in sl_tasks if all(t['passed'] for t in tr)) / n_tasks

            slices_summary[sl] = {
                'n_tasks': n_tasks,
                'n_trials': n_trials,
                'pass_rate': round(mean_pr, 4),
                'ci95': [ci_lo, ci_hi],
                'trial_std': t_std,
                'pass_at_k': round(pass_at_k, 4),
                'pass_pow_k': round(pass_pow_k, 4),
            }

        # Cost & latency summary
        costs = [r['cost_usd'] for r in recs if isinstance(r.get('cost_usd'), (int, float))]
        durs = [r['duration_sec'] for r in recs if isinstance(r.get('duration_sec'), (int, float))]
        total_cost = round(sum(costs), 4) if costs else None
        mean_cost = round(statistics.mean(costs), 4) if costs else None
        mean_dur = round(statistics.mean(durs), 2) if durs else None

        # Failure attribution breakdown across failing trials
        fail_counts = {b: 0 for b in FAILURE_BUCKETS}
        total_fails = 0
        for r in recs:
            if not r['passed']:
                total_fails += 1
                b = map_failure_bucket(r.get('failure_category'))
                if b not in fail_counts:
                    b = 'other'
                fail_counts[b] += 1
        fail_ratios = {
            b: round(fail_counts[b] / total_fails, 4) if total_fails > 0 else 0.0
            for b in FAILURE_BUCKETS
        }

        ov = slices_summary['overall']

        # Deduplicated Weighted Main Leaderboard Score (ArenaScore in [0, 100])
        total_w = 0.0
        weighted_score_sum = 0.0
        weighted_pass_sum = 0.0
        for tid, trecs in sorted(by_task.items()):
            tmeta = catalog.get(tid) or {}
            w = float(tmeta.get('weight', 1.0))
            if w <= 0:
                w = 1.0
            t_pass_rate = sum(1.0 for t in trecs if t['passed']) / len(trecs)
            t_mean_score = sum(
                (max(0.0, min(100.0, float(t.get('score', 100.0)))) if t['passed'] else 0.0)
                for t in trecs
            ) / len(trecs)
            total_w += w
            weighted_pass_sum += w * t_pass_rate
            weighted_score_sum += w * t_mean_score
        arena_score = round(weighted_score_sum / total_w, 2) if total_w > 0 else 0.0
        weighted_pass_rate = round(weighted_pass_sum / total_w, 4) if total_w > 0 else 0.0

        # Technology / PDK & FPGA slices (optional breakdown)
        tech_summary: dict[str, dict[str, Any]] = {}
        for tsl in TECH_SLICE_ORDER:
            tsl_tasks = [
                (tid, trecs)
                for tid, trecs in sorted(by_task.items())
                if tsl in classify_tech_slices(catalog.get(tid))
            ]
            nt = len(tsl_tasks)
            if nt == 0:
                tech_summary[tsl] = {'n_tasks': 0, 'n_trials': 0, 'pass_rate': None}
            else:
                trates = [sum(1 for t in tr if t['passed']) / len(tr) for _, tr in tsl_tasks]
                tech_summary[tsl] = {
                    'n_tasks': nt,
                    'n_trials': sum(len(tr) for _, tr in tsl_tasks),
                    'pass_rate': round(sum(trates) / nt, 4),
                }

        entries.append({
            'entry_id': entry_id,
            'model': model,
            'agent_harness': harness,
            'agent_version': hver,
            'n_tasks': ov['n_tasks'],
            'n_trials': ov['n_trials'],
            'trials_per_task_min': min_k,
            'trials_per_task_max': max_k,
            'total_weight': round(total_w, 2),
            'arena_score': arena_score,
            'weighted_pass_rate': weighted_pass_rate,
            'overall_pass_rate': ov['pass_rate'] if ov['pass_rate'] is not None else 0.0,
            'slices': slices_summary,
            'tech_slices': tech_summary,
            'total_cost_usd': total_cost,
            'mean_cost_usd': mean_cost,
            'mean_duration_sec': mean_dur,
            'failure_counts': fail_counts,
            'failure_ratios': fail_ratios,
            'total_failures': total_fails,
        })

    # Rank primarily by single weighted ArenaScore desc, then weighted_pass_rate, overall_pass_rate, frontier, cost asc
    entries.sort(
        key=lambda e: (
            -(e['arena_score'] or 0.0),
            -(e['weighted_pass_rate'] or 0.0),
            -(e['overall_pass_rate'] or 0.0),
            -(e['slices']['frontier_subsystem']['pass_rate'] or 0.0),
            e['total_cost_usd'] if e['total_cost_usd'] is not None else 1e18,
            e['entry_id'],
        )
    )

    pareto_cost = compute_pareto_frontier(entries, 'total_cost_usd', 'overall_pass_rate')
    pareto_lat = compute_pareto_frontier(entries, 'mean_duration_sec', 'overall_pass_rate')
    for idx, e in enumerate(entries, 1):
        e['rank'] = idx
        e['pareto_cost_optimal'] = e['entry_id'] in pareto_cost
        e['pareto_latency_optimal'] = e['entry_id'] in pareto_lat

    return {
        'benchmark': canary.get('benchmark_name', 'Chip Design Arena'),
        'release_tag': canary.get('release_tag', 'unreleased'),
        'canary_guid': canary.get('canary_guid', 'unknown'),
        'anti_contamination_notice': canary.get('anti_contamination_notice', ''),
        'scoring_contract': canary.get('scoring_contract', {'primary_metric': 'arena_score'}),
        'entries': entries,
    }


def render_pareto_svg(
    report: dict[str, Any],
    *,
    x_key: str,
    x_label: str,
    title: str,
    pareto_flag: str,
) -> str:
    """纯标准库生成高精度矢量 SVG 帕累托散点图（通过率 vs 成本 / 平均耗时）。"""
    w, h = 760, 440
    ml, mr, mt, mb = 74, 40, 52, 64
    pw, ph = w - ml - mr, h - mt - mb

    pts = [
        e for e in report['entries']
        if isinstance(e.get(x_key), (int, float)) and isinstance(e.get('overall_pass_rate'), (int, float))
    ]
    max_x = max((float(p[x_key]) for p in pts), default=1.0)
    max_x = max(max_x * 1.12, 1e-6)

    def sx(val: float) -> float:
        return ml + (val / max_x) * pw

    def sy(val: float) -> float:
        return mt + ph - max(0.0, min(1.0, val)) * ph

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2:.1f}" y="28" text-anchor="middle" font-family="sans-serif" font-size="16" font-weight="bold" fill="#1f2937">{html.escape(title)}</text>',
        f'<text x="{w/2:.1f}" y="44" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#6b7280">Release: {html.escape(str(report.get("release_tag", "")))} | Fail-Closed Hard-Gate Pass Rate</text>',
    ]

    # Grid + axes
    for i in range(6):
        yv = i * 0.2
        yy = sy(yv)
        lines.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml+pw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{ml-10}" y="{yy+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#4b5563">{int(yv*100)}%</text>')
    for i in range(6):
        xv = max_x * i / 5.0
        xx = sx(xv)
        lines.append(f'<line x1="{xx:.1f}" y1="{mt}" x2="{xx:.1f}" y2="{mt+ph}" stroke="#f3f4f6" stroke-width="1"/>')
        lines.append(f'<text x="{xx:.1f}" y="{mt+ph+18}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#4b5563">{xv:.1f}</text>')

    lines.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#374151" stroke-width="1.5"/>')
    lines.append(f'<line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#374151" stroke-width="1.5"/>')
    lines.append(f'<text x="{ml + pw/2:.1f}" y="{h-16}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#111827">{html.escape(x_label)}</text>')
    lines.append(f'<text x="20" y="{mt + ph/2:.1f}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#111827" transform="rotate(-90 20 {mt + ph/2:.1f})">Overall Pass Rate (%)</text>')

    # Pareto frontier polyline
    front = sorted([p for p in pts if p.get(pareto_flag)], key=lambda p: float(p[x_key]))
    if len(front) >= 2:
        poly = ' '.join(f'{sx(float(p[x_key])):.1f},{sy(float(p["overall_pass_rate"])):.1f}' for p in front)
        lines.append(f'<polyline points="{poly}" fill="none" stroke="#2563eb" stroke-width="2" stroke-dasharray="6,4"/>')

    # Points + labels
    for p in pts:
        cx = sx(float(p[x_key]))
        cy = sy(float(p['overall_pass_rate']))
        is_opt = bool(p.get(pareto_flag))
        fill = '#2563eb' if is_opt else '#6b7280'
        r = 6 if is_opt else 5
        lines.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{fill}" stroke="#ffffff" stroke-width="1.5"/>')
        lbl = f'{p["entry_id"]} ({p["overall_pass_rate"]*100:.1f}%)'
        tx = cx + 9 if cx < ml + pw * 0.72 else cx - 9
        anchor = 'start' if cx < ml + pw * 0.72 else 'end'
        lines.append(f'<text x="{tx:.1f}" y="{cy-6:.1f}" text-anchor="{anchor}" font-family="sans-serif" font-size="11" fill="#111827">{html.escape(lbl)}</text>')

    lines.append('</svg>')
    return '\n'.join(lines)


def render_failure_attribution_svg(report: dict[str, Any]) -> str:
    """纯标准库生成失败类别归因堆叠柱状图（lint / func / formal / ppa / timeout / other）。"""
    entries = report['entries']
    row_h = 34
    w = 780
    ml, mr, mt, mb = 220, 40, 74, 36
    pw = w - ml - mr
    h = max(200, mt + mb + max(1, len(entries)) * row_h)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2:.1f}" y="26" text-anchor="middle" font-family="sans-serif" font-size="16" font-weight="bold" fill="#1f2937">Failure Attribution Breakdown by Category</text>',
    ]

    # Legend
    lx = ml
    for b in FAILURE_BUCKETS:
        lines.append(f'<rect x="{lx}" y="42" width="12" height="12" fill="{FAILURE_BUCKET_COLORS[b]}"/>')
        lines.append(f'<text x="{lx+16}" y="52" font-family="sans-serif" font-size="11" fill="#374151">{b}</text>')
        lx += 82

    for idx, e in enumerate(entries):
        y = mt + idx * row_h
        lines.append(f'<text x="{ml-10}" y="{y+16}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#111827">{html.escape(e["entry_id"])}</text>')
        x_cur = float(ml)
        tf = e.get('total_failures', 0)
        if tf == 0:
            lines.append(f'<rect x="{ml}" y="{y+4}" width="{pw}" height="18" fill="#d1fae5"/>')
            lines.append(f'<text x="{ml + pw/2:.1f}" y="{y+17}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#065f46">0 failures (100% pass)</text>')
            continue
        for b in FAILURE_BUCKETS:
            ratio = float(e['failure_ratios'].get(b, 0.0))
            bw = ratio * pw
            if bw > 0.5:
                lines.append(f'<rect x="{x_cur:.1f}" y="{y+4}" width="{bw:.1f}" height="18" fill="{FAILURE_BUCKET_COLORS[b]}"/>')
                if bw >= 34:
                    lines.append(f'<text x="{x_cur + bw/2:.1f}" y="{y+17}" text-anchor="middle" font-family="sans-serif" font-size="10" fill="#ffffff">{ratio*100:.0f}%</text>')
                x_cur += bw

    lines.append('</svg>')
    return '\n'.join(lines)


def render_markdown_report(report: dict[str, Any]) -> str:
    """渲染包含 4 项外围机制的 Markdown 榜单报告。"""
    def _fmt_pct(v: float | None) -> str:
        return f'{v * 100:.1f}%' if isinstance(v, (int, float)) else '-'

    def _fmt_slice(sl: dict[str, Any]) -> str:
        if sl['n_tasks'] == 0 or sl['pass_rate'] is None:
            return '-'
        base = f'{sl["pass_rate"]*100:.1f}%'
        if sl['trial_std'] is not None:
            return f'{base} ± {sl["trial_std"]*100:.1f}%'
        return f'{base} (n={sl["n_tasks"]})'

    lines = [
        f'# {report["benchmark"]} Leaderboard (`{report["release_tag"]}`)',
        '',
        '## Transparency & Anti-Contamination Disclosure',
        '',
        f'- **Frozen Release**: `{report["release_tag"]}`',
        f'- **Canary GUID**: `{report["canary_guid"]}`',
        f'- **Scoring Contract**: Single deduplicated weighted `ArenaScore` (`0–100`) across empirical difficulty weights (`easy=1.0`, `medium=2.0`, `hard=3.0`), with strict Fail-Closed hard gates (`0.0` if any functional/formal/STA/DRC gate fails) and reference-anchored continuous scoring (`60.0 → 80.0 → 100.0`) on optimization tasks.',
        f'- **Notice**: {report.get("anti_contamination_notice", "")}',
        '',
        '## 1. Main Leaderboard (Weighted ArenaScore)',
        '',
        '| Rank | Model + Agent Harness | ArenaScore (0-100) | Weighted Pass | Raw Pass (Overall) | Frontier Subsystem | Private Held-out | Core | pass@k | pass^k | Cost ($) | Mean Time (s) | Pareto |',
        '|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|',
    ]
    for e in report['entries']:
        ov = e['slices']['overall']
        pareto_tags = []
        if e['pareto_cost_optimal']:
            pareto_tags.append('Cost')
        if e['pareto_latency_optimal']:
            pareto_tags.append('Latency')
        cost_str = f'${e["total_cost_usd"]:.2f}' if isinstance(e['total_cost_usd'], (int, float)) else '-'
        dur_str = f'{e["mean_duration_sec"]:.1f}' if isinstance(e['mean_duration_sec'], (int, float)) else '-'
        lines.append(
            f'| {e["rank"]} | `{e["entry_id"]}` '
            f'| **{e["arena_score"]:.2f}** '
            f'| {_fmt_pct(e["weighted_pass_rate"])} '
            f'| {_fmt_slice(ov)} '
            f'| {_fmt_slice(e["slices"]["frontier_subsystem"])} '
            f'| {_fmt_slice(e["slices"]["private_heldout"])} '
            f'| {_fmt_slice(e["slices"]["core"])} '
            f'| {_fmt_pct(ov["pass_at_k"])} '
            f'| {_fmt_pct(ov["pass_pow_k"])} '
            f'| {cost_str} | {dur_str} | {", ".join(pareto_tags) or "-"} |'
        )

    has_tech = any(
        any((e.get('tech_slices') or {}).get(tsl, {}).get('n_tasks', 0) > 0 for tsl in TECH_SLICE_ORDER)
        for e in report['entries']
    )
    if has_tech:
        lines.extend([
            '',
            '## 1b. Technology / Platform Breakdown (3-PDK ASIC & GRT-STA)',
            '',
            '| Model + Agent Harness | Sky130 (130nm) | Nangate45 (45nm) | ASAP7 (7nm) | GRT-STA (Routed RC) |',
            '|---|---:|---:|---:|---:|',
        ])
        for e in report['entries']:
            ts = e.get('tech_slices') or {}
            cells = []
            for tsl in TECH_SLICE_ORDER:
                info = ts.get(tsl) or {}
                if info.get('n_tasks', 0) > 0 and info.get('pass_rate') is not None:
                    cells.append(f'{info["pass_rate"]*100:.1f}% (n={info["n_tasks"]})')
                else:
                    cells.append('-')
            lines.append(f'| `{e["entry_id"]}` | ' + ' | '.join(cells) + ' |')

    lines.extend([
        '',
        '## 2. Failure Attribution Breakdown',
        '',
        '| Model + Agent Harness | Failures | lint | func | formal | ppa | timeout | other |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ])
    for e in report['entries']:
        fc = e['failure_counts']
        lines.append(
            f'| `{e["entry_id"]}` | {e["total_failures"]} '
            f'| {fc["lint"]} | {fc["func"]} | {fc["formal"]} | {fc["ppa"]} | {fc["timeout"]} | {fc["other"]} |'
        )

    lines.extend([
        '',
        '## 3. Visualizations',
        '',
        '- `pareto_cost.svg`: Overall Pass Rate vs Total Cost ($)',
        '- `pareto_latency.svg`: Overall Pass Rate vs Mean Wall-Clock Latency (s)',
        '- `failure_attribution.svg`: Stacked Failure Attribution by Category',
        '',
    ])
    return '\n'.join(lines)


def write_leaderboard_bundle(report: dict[str, Any], out_dir: str) -> dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = {
        'json': os.path.join(out_dir, 'leaderboard.json'),
        'markdown': os.path.join(out_dir, 'leaderboard.md'),
        'pareto_cost_svg': os.path.join(out_dir, 'pareto_cost.svg'),
        'pareto_latency_svg': os.path.join(out_dir, 'pareto_latency.svg'),
        'failure_attribution_svg': os.path.join(out_dir, 'failure_attribution.svg'),
    }
    with open(paths['json'], 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open(paths['markdown'], 'w', encoding='utf-8') as f:
        f.write(render_markdown_report(report))
    with open(paths['pareto_cost_svg'], 'w', encoding='utf-8') as f:
        f.write(render_pareto_svg(
            report,
            x_key='total_cost_usd',
            x_label='Total Evaluation Cost (USD)',
            title='Pass Rate vs Cost Pareto Frontier',
            pareto_flag='pareto_cost_optimal',
        ))
    with open(paths['pareto_latency_svg'], 'w', encoding='utf-8') as f:
        f.write(render_pareto_svg(
            report,
            x_key='mean_duration_sec',
            x_label='Mean Wall-Clock Duration per Task (seconds)',
            title='Pass Rate vs Latency Pareto Frontier',
            pareto_flag='pareto_latency_optimal',
        ))
    with open(paths['failure_attribution_svg'], 'w', encoding='utf-8') as f:
        f.write(render_failure_attribution_svg(report))
    return paths


def main() -> int:
    ap = argparse.ArgumentParser(description='Chip Design Arena 榜单聚合与 4 维可视化报告生成器')
    ap.add_argument('--manifest', help='运行清单 JSON（数组项含 path / model / agent_harness / agent_version）')
    ap.add_argument('--inputs', nargs='*', default=[], help='直接传入一个或多个结果目录/JSON 文件')
    ap.add_argument('--include-private', action='store_true', help='允许读取 private/heldout_tasks 元数据用于内部盲测切片归类')
    ap.add_argument('--strict-timeout', action='store_true', help='严格超时归零模式：将触发 AgentTimeoutError 的试验一律判 0（默认按 Harbor 标准对已落盘并通过全部门禁的交付物正常计分）')
    ap.add_argument('--allow-timeout-pass', action='store_true', help='已为默认行为（向后兼容保留参数）：按 Harbor 标准对超时截断时已落盘通过的交付物正常计分')
    ap.add_argument('--out-dir', required=True, help='输出报告目录（写出 leaderboard.json / .md / *.svg）')
    args = ap.parse_args()

    strict_to = bool(args.strict_timeout and not args.allow_timeout_pass)
    all_records: list[dict[str, Any]] = []
    if args.manifest:
        with open(args.manifest, encoding='utf-8') as f:
            manifest = json.load(f)
        items = manifest if isinstance(manifest, list) else manifest.get('runs', [])
        for item in items:
            p = item['path']
            defaults = {k: item.get(k) for k in ('model', 'agent_harness', 'agent_version', 'cost_per_trial_usd', 'split')}
            all_records.extend(load_records_from_path(p, defaults, strict_timeout=strict_to))
    for p in args.inputs:
        all_records.extend(load_records_from_path(p, strict_timeout=strict_to))

    catalog = load_task_catalog(ROOT, include_private=args.include_private)
    canary = load_canary_manifest(CANARY_PATH)
    report = build_leaderboard(all_records, catalog=catalog, canary=canary)
    paths = write_leaderboard_bundle(report, args.out_dir)
    print(f'已生成榜单报告 ({len(report["entries"])} 个组合) -> {paths["markdown"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

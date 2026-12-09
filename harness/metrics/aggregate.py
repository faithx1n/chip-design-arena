#!/usr/bin/env python3
"""多次运行聚合器：汇总 run_1..run_k/metrics.json，生成 summary.json。

对标 OpenAI / Anthropic / ChipAgents 多轮评测协议：
- 支持 3 次运行取 2/3（pass_2_of_3）
- 计算 pass@k（至少一次通过，能力上限）与 pass^k（全部通过，稳定性/可靠性）
- 统计门禁分层通过率、失败归因分布、中位 PPA（仅在通过门禁的运行上统计）与成本汇总。

用法：
    python3 harness/metrics/aggregate.py \
        --runs results/<task>/<model>/run_1/metrics.json ... \
        --out results/<task>/<model>/summary.json
"""

import argparse
import json
import os
import statistics
import sys


def _is_run_pass(m: dict) -> bool:
    # 兼容新旧两种任务格式：
    # 1. 端到端任务（gates.g1_function / g1b / g2_g4_physical）
    # 2. 独立赛道任务（顶层 passed: bool）
    if 'passed' in m and isinstance(m['passed'], bool):
        return m['passed']
    score = m.get('score')
    if isinstance(score, dict):
        flags = score.get('gate_flags') or {}
        if flags.get('f_i') == 1 and flags.get('t_i') in (1, None) and flags.get('g_i') == 1:
            return True
        if flags.get('f_i') == 0 or flags.get('t_i') == 0 or flags.get('g_i') == 0:
            return False
    gates = m.get('gates') or {}
    g1 = gates.get('g1_function')
    return bool(isinstance(g1, dict) and g1.get('pass') is True)


def _failure_reason(m: dict) -> str | None:
    if _is_run_pass(m):
        return None
    if isinstance(m.get('failure_category'), str):
        return m['failure_category']
    gates = m.get('gates') or {}
    g1 = gates.get('g1_function')
    if not (isinstance(g1, dict) and g1.get('pass') is True):
        return 'g1_function'
    g1b = gates.get('g1b_test_strength')
    if isinstance(g1b, dict) and g1b.get('valid_tb') is False:
        return 'g1b_invalid_tb'
    score = m.get('score') or {}
    if (score.get('gate_flags') or {}).get('t_i') == 0:
        return 'g1b_test_strength'
    pnr = gates.get('g2_g4_physical')
    if isinstance(pnr, dict):
        if not pnr.get('g2_no_latch'):
            return 'g2_synth_latch'
        if not pnr.get('g3_timing_pass'):
            return 'g3_timing'
        if not pnr.get('g4_drc_clean'):
            return 'g4_drc'
    return 'unknown'


def aggregate_runs(run_dicts: list[dict]) -> dict:
    if not run_dicts:
        raise ValueError('至少需要 1 份 run metrics.json')

    n = len(run_dicts)
    passes = [_is_run_pass(m) for m in run_dicts]
    pass_count = sum(passes)
    pass_rate = pass_count / n

    # 3 次运行取 2/3（一般化为 pass_count * 3 >= 2 * n）
    pass_majority = (pass_count * 3 >= 2 * n)
    pass_at_k = (pass_count >= 1)
    pass_pow_k = (pass_count == n)

    reasons: dict[str, int] = {}
    for m in run_dicts:
        r = _failure_reason(m)
        if r:
            reasons[r] = reasons.get(r, 0) + 1

    # 仅在通过运行上统计中位 PPA 与核心得分
    passing_runs = [m for m, ok in zip(run_dicts, passes) if ok]
    ppa_fields = ('cell_area_um2', 'macro_area_um2', 'power_total_w', 'fmax_hz')
    median_ppa = {}
    for k in ppa_fields:
        vals = []
        for m in passing_runs:
            v = ((m.get('gates') or {}).get('g2_g4_physical') or {}).get(k)
            if isinstance(v, (int, float)):
                vals.append(float(v))
        median_ppa[k] = statistics.median(vals) if vals else None

    core_scores = []
    for m in run_dicts:
        sc = m.get('score')
        if isinstance(sc, dict) and isinstance(sc.get('core_score'), (int, float)):
            core_scores.append(float(sc['core_score']))
        elif isinstance(sc, (int, float)):
            core_scores.append(float(sc))

    cost_keys = ('wall_clock_sec', 'tool_calls', 'tokens_in', 'tokens_out')
    cost_summary = {}
    for k in cost_keys:
        vals = [float(m['cost'][k]) for m in run_dicts if isinstance(m.get('cost'), dict) and isinstance(m['cost'].get(k), (int, float))]
        cost_summary[k] = {
            'mean': round(statistics.mean(vals), 3) if vals else None,
            'total': round(sum(vals), 3) if vals else None,
        }

    eval_modes = sorted({m.get('eval_mode') for m in run_dicts if m.get('eval_mode')})
    if len(eval_modes) > 1:
        raise ValueError(f'禁止混用不同 eval_mode 聚合: {eval_modes}')

    return {
        'task': run_dicts[0].get('task'),
        'model': run_dicts[0].get('model'),
        'eval_mode': eval_modes[0] if eval_modes else None,
        'n_runs': n,
        'pass_count': pass_count,
        'pass_rate': round(pass_rate, 4),
        'pass_2_of_3': pass_majority,
        'pass_at_k': pass_at_k,
        'pass_pow_k': pass_pow_k,
        'consistency': round(max(pass_count, n - pass_count) / n, 4),
        'median_core_score': round(statistics.median(core_scores), 4) if core_scores else None,
        'median_ppa_passing_only': median_ppa,
        'failure_breakdown': reasons,
        'cost_summary': cost_summary,
    }


def aggregate_benchmark(
    task_results: list[dict],
    task_metadata: dict[str, dict] | None = None,
) -> dict:
    """按任务权重聚合单次/多任务评测结果，输出单一加权总榜分（ArenaScore ∈ [0, 100]）。

    每条 task_results 支持字段：
      - task / task_id: str
      - passed: bool (或 pass_2_of_3: bool)
      - score: float (0..100，若未通过硬门禁则按 0.0 计)
      - weight (可选，优先使用 task_metadata[tid]['weight']，默认 1.0)
      - track / domain / difficulty (可选，优先从 task_metadata 补全)
    """
    if not task_results:
        raise ValueError('至少需要 1 条任务结果')

    meta_map = task_metadata or {}
    total_w = 0.0
    weighted_score_sum = 0.0
    weighted_pass_sum = 0.0
    passed_cnt = 0

    by_track: dict[str, dict] = {}
    by_domain: dict[str, dict] = {}
    by_difficulty: dict[str, dict] = {}

    def _acc(bucket: dict[str, dict], key: str, w: float, sc: float, ok: bool) -> None:
        cur = bucket.setdefault(key, {'count': 0, 'passed': 0, 'weight': 0.0, 'w_score': 0.0, 'w_pass': 0.0})
        cur['count'] += 1
        cur['passed'] += int(ok)
        cur['weight'] += w
        cur['w_score'] += w * sc
        cur['w_pass'] += w * (1.0 if ok else 0.0)

    for r in task_results:
        tid = str(r.get('task') or r.get('task_id') or '')
        m = meta_map.get(tid) or {}
        w = float(m.get('weight', r.get('weight', 1.0)))
        if w <= 0:
            raise ValueError(f'任务 {tid} 权重必须为正数: {w}')
        ok = bool(r['pass_2_of_3'] if 'pass_2_of_3' in r else _is_run_pass(r))
        raw_sc = r.get('median_core_score') if 'median_core_score' in r else r.get('score')
        if isinstance(raw_sc, dict):
            raw_sc = raw_sc.get('core_score', 100.0 if ok else 0.0)
        sc = float(raw_sc) if (ok and isinstance(raw_sc, (int, float))) else (100.0 if ok else 0.0)
        sc = max(0.0, min(100.0, sc)) if ok else 0.0

        total_w += w
        weighted_score_sum += w * sc
        weighted_pass_sum += w * (1.0 if ok else 0.0)
        passed_cnt += int(ok)

        _acc(by_track, str(m.get('track') or r.get('track') or '?'), w, sc, ok)
        _acc(by_domain, str(m.get('domain') or r.get('domain') or 'unknown'), w, sc, ok)
        _acc(by_difficulty, str(m.get('difficulty') or r.get('difficulty') or 'unknown'), w, sc, ok)

    def _finalize(bucket: dict[str, dict]) -> dict[str, dict]:
        out = {}
        for k in sorted(bucket):
            v = bucket[k]
            out[k] = {
                'count': v['count'],
                'passed': v['passed'],
                'weight': round(v['weight'], 2),
                'weighted_score': round(v['w_score'] / v['weight'], 2) if v['weight'] > 0 else 0.0,
                'weighted_pass_rate': round(v['w_pass'] / v['weight'], 4) if v['weight'] > 0 else 0.0,
            }
        return out

    n = len(task_results)
    return {
        'n_tasks': n,
        'passed_tasks': passed_cnt,
        'total_weight': round(total_w, 2),
        'arena_score': round(weighted_score_sum / total_w, 2) if total_w > 0 else 0.0,
        'weighted_pass_rate': round(weighted_pass_sum / total_w, 4) if total_w > 0 else 0.0,
        'unweighted_pass_rate': round(passed_cnt / n, 4),
        'by_track': _finalize(by_track),
        'by_domain': _finalize(by_domain),
        'by_difficulty': _finalize(by_difficulty),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description='聚合多次运行 metrics.json 或全榜加权 ArenaScore')
    ap.add_argument('--runs', nargs='+', help='单任务多轮运行的 metrics.json 路径')
    ap.add_argument('--benchmark', nargs='+', help='跨多任务的评测结果 JSON 路径（计算单一加权总榜 ArenaScore）')
    ap.add_argument('--out', required=True, help='输出 summary.json 路径')
    args = ap.parse_args()

    if args.benchmark:
        loaded = [json.load(open(p, encoding='utf-8')) for p in args.benchmark]
        # 自动从仓库 tasks/ 与 private/heldout_tasks/ 加载官方权重表
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        meta_map: dict[str, dict] = {}
        for base, sub in ((os.path.join(root, 'tasks'), ''), (os.path.join(root, 'private', 'heldout_tasks'), 'spec')):
            if not os.path.isdir(base):
                continue
            for tid in os.listdir(base):
                tj = os.path.join(base, tid, sub, 'task.json') if sub else os.path.join(base, tid, 'task.json')
                if os.path.isfile(tj):
                    meta_map[tid] = json.load(open(tj, encoding='utf-8'))
        summary = aggregate_benchmark(loaded, meta_map)
    elif args.runs:
        loaded = [json.load(open(p, encoding='utf-8')) for p in args.runs]
        summary = aggregate_runs(loaded)
    else:
        ap.error('必须指定 --runs 或 --benchmark')
        return 1

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print('写出聚合报告:', args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())

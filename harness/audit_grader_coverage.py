#!/usr/bin/env python3
"""Verifier-of-Verifier：评测集 RTL 评分器覆盖率自检工具（`harness/audit_grader_coverage.py`）。

原理（严格黑白分离）：
  - 绝不拿 Verilator 行覆盖率去卡外部模型的 RTL 提交（避免误报异构微架构 Dual-Ref）；
  - 而是拿 **评测集自己的 Grader（cocotb 测试台）去跑 `reference_solution`**，
    开启 Verilator `--coverage-line --coverage-toggle`，定量审计每个 RTL Grader
    对参考解到底打出了多少行覆盖与翻转覆盖、是否存在未触及的逻辑盲区。

用法示例：
  python3 harness/audit_grader_coverage.py --task c06-multi-frontend-synth
  python3 harness/audit_grader_coverage.py --all-rtl --out-json /tmp/vov_cov.json --out-md /tmp/vov_cov.md
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS_DIR = os.path.join(ROOT, 'harness')
if HARNESS_DIR not in sys.path:
    sys.path.insert(0, HARNESS_DIR)

from verifier import RtlRunner, ToolContract  # noqa: E402

TASKS_DIR = os.path.join(ROOT, 'tasks')
PRIVATE_TASKS_DIR = os.path.join(ROOT, 'private', 'tasks')
PRIVATE_HELDOUT_DIR = os.path.join(ROOT, 'private', 'heldout_tasks')


def _resolve_task(task_id: str) -> tuple[str, str, str]:
    pub = os.path.join(TASKS_DIR, task_id)
    if os.path.isdir(pub):
        return 'public', pub, os.path.join(PRIVATE_TASKS_DIR, task_id)
    priv = os.path.join(PRIVATE_HELDOUT_DIR, task_id)
    if os.path.isdir(os.path.join(priv, 'spec')):
        return 'private_heldout', os.path.join(priv, 'spec'), priv
    raise FileNotFoundError(f'Task not found: {task_id}')


def _find_cocotb_tb_and_top(grade_py_path: str) -> tuple[str | None, str | None, dict[str, Any]]:
    """从 grader/grade.py 提取 COCOTB_TEST/TB_CODE 文本与顶层模块名（仅适用于基于 RtlRunner.run_sim 的 RTL 题）。"""
    src = open(grade_py_path, encoding='utf-8').read()
    if '.run_sim(' not in src:
        return None, None, {}
    spec = importlib.util.spec_from_file_location('_vov_grader', grade_py_path)
    if spec is None or spec.loader is None:
        return None, None, {}
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    tb_code = None
    for attr in ('COCOTB_TEST', 'TB_CODE', 'COCOTB_TB', 'EVAL_TB'):
        val = getattr(mod, attr, None)
        if isinstance(val, str) and '@cocotb.test' in val:
            tb_code = val
            break
    if tb_code is None:
        return None, None, {}

    # Infer top module from runner.run_sim(..., '<top>', ...)
    m = re.search(r'\.run_sim\s*\([^,]+,\s*[\'"]([A-Za-z0-9_]+)[\'"]', src)
    top_mod = m.group(1) if m else None
    sim = 'icarus' if re.search(r"sim\s*=\s*['\"]icarus['\"]", src) else 'verilator'
    return tb_code, top_mod, {'sim': sim}


def audit_single_rtl_grader(task_id: str) -> dict[str, Any]:
    import subprocess
    import tempfile

    split, tdir, pdir = _resolve_task(task_id)
    gpy = os.path.join(pdir, 'grader', 'grade.py')
    rdir = os.path.join(pdir, 'reference_solution')
    if not (os.path.isfile(gpy) and os.path.isdir(rdir)):
        return {'task_id': task_id, 'status': 'SKIP', 'reason': 'missing grader or reference_solution'}

    gtxt = open(gpy, encoding='utf-8').read()
    if '.run_sim(' not in gtxt:
        return {'task_id': task_id, 'status': 'SKIP', 'reason': 'not an RtlRunner.run_sim task'}
    sv_files = [fn for fn in os.listdir(rdir) if fn.endswith(('.sv', '.v'))]
    if not sv_files:
        return {'task_id': task_id, 'status': 'SKIP', 'reason': 'no SV/V files in reference_solution'}

    with tempfile.TemporaryDirectory(prefix='vov_') as tmp:
        cov_json = os.path.join(tmp, 'vov_cov.json')
        res_json = os.path.join(tmp, 'res.json')
        env = dict(os.environ)
        env['PYTHONPATH'] = f'{HARNESS_DIR}{os.pathsep}{env.get("PYTHONPATH", "")}'.rstrip(os.pathsep)
        env['CHIP_EVAL_VOV_COV_OUT'] = cov_json
        env['CHIP_EVAL_VOV_RTL_DIR'] = os.path.abspath(rdir)
        proc = subprocess.run(
            [
                sys.executable, gpy,
                '--submission', os.path.abspath(rdir),
                '--task-dir', os.path.abspath(tdir),
                '--private-dir', os.path.abspath(pdir),
                '--out', res_json,
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=180,
        )
        if not os.path.isfile(cov_json):
            return {
                'task_id': task_id,
                'status': 'SKIP',
                'reason': 'no Verilator coverage emitted (e.g. 4-state Icarus sim)',
            }
        payload = json.load(open(cov_json, encoding='utf-8'))
        cov = payload.get('code_coverage') or {}
        top_mod = payload.get('top_module', '?')
        ov = cov.get('overall') or {}
        mods = cov.get('modules') or {}
        uncov = [
            f'{fn}:{ln}'
            for fn, st in mods.items()
            for ln in st.get('uncovered_lines', [])
        ]
        return {
            'task_id': task_id,
            'split': split,
            'top_module': top_mod,
            'status': 'OK' if proc.returncode == 0 and cov.get('ok') else 'ERR',
            'line_hit': ov.get('line_hit', 0),
            'line_total': ov.get('line_total', 0),
            'line_pct': ov.get('line_pct', 0.0),
            'toggle_hit': ov.get('toggle_hit', 0),
            'toggle_total': ov.get('toggle_total', 0),
            'toggle_pct': ov.get('toggle_pct', 0.0),
            'uncovered_sample': uncov[:12],
            'uncovered_count': len(uncov),
            'error': '' if proc.returncode == 0 else (proc.stderr or proc.stdout)[-400:],
        }


def render_vov_markdown(rows: list[dict[str, Any]]) -> str:
    ok_rows = [r for r in rows if r['status'] == 'OK']
    ok_rows.sort(key=lambda r: (r['line_pct'], r['toggle_pct'], r['task_id']))
    avg_line = sum(r['line_pct'] for r in ok_rows) / max(len(ok_rows), 1)
    avg_tog = sum(r['toggle_pct'] for r in ok_rows) / max(len(ok_rows), 1)
    lines = [
        '# Verifier-of-Verifier: RTL Grader Coverage Audit',
        '',
        f'- Audited RTL Graders: **{len(ok_rows)}**',
        f'- Mean Reference Line Coverage: **{avg_line:.2f}%**',
        f'- Mean Reference Toggle Coverage: **{avg_tog:.2f}%**',
        '',
        '| Task ID | Split | Top Module | Line Cov | Toggle Cov | Uncovered Sample |',
        '|---|---|---|---:|---:|---|',
    ]
    for r in ok_rows:
        samp = ', '.join(r['uncovered_sample'][:6]) or 'None'
        if r['uncovered_count'] > 6:
            samp += f" (+{r['uncovered_count'] - 6})"
        lines.append(
            f"| `{r['task_id']}` | `{r['split']}` | `{r['top_module']}` "
            f"| `{r['line_hit']}/{r['line_total']}` ({r['line_pct']:.2f}%) "
            f"| `{r['toggle_hit']}/{r['toggle_total']}` ({r['toggle_pct']:.2f}%) | `{samp}` |"
        )
    return '\n'.join(lines) + '\n'


def discover_all_tasks() -> list[str]:
    tids: set[str] = set()
    if os.path.isdir(TASKS_DIR):
        tids.update(d for d in os.listdir(TASKS_DIR) if os.path.isfile(os.path.join(TASKS_DIR, d, 'task.json')))
    if os.path.isdir(PRIVATE_HELDOUT_DIR):
        tids.update(d for d in os.listdir(PRIVATE_HELDOUT_DIR) if os.path.isfile(os.path.join(PRIVATE_HELDOUT_DIR, d, 'spec', 'task.json')))
    return sorted(tids)


def main() -> int:
    ap = argparse.ArgumentParser(description='Verifier-of-Verifier RTL Grader Coverage Auditor')
    ap.add_argument('--task', help='Audit a single task ID')
    ap.add_argument('--all-rtl', action='store_true', help='Audit all cocotb-Verilator RTL graders')
    ap.add_argument('--out-json', default='', help='Write JSON report path')
    ap.add_argument('--out-md', default='', help='Write Markdown report path')
    args = ap.parse_args()

    tids = [args.task] if args.task else discover_all_tasks()
    rows = []
    for tid in tids:
        row = audit_single_rtl_grader(tid)
        if args.task or row['status'] != 'SKIP':
            rows.append(row)
            if row['status'] == 'OK':
                print(
                    f"[VoV] {tid:36s} | Line={row['line_pct']:6.2f}% ({row['line_hit']}/{row['line_total']}) "
                    f"| Toggle={row['toggle_pct']:6.2f}% | Uncov={row['uncovered_count']}"
                )
            elif row['status'] == 'ERR':
                print(f"[ERR] {tid:36s} | {row.get('error', '')[:120]}")

    md = render_vov_markdown(rows)
    if args.out_json:
        with open(args.out_json, 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
    if args.out_md:
        with open(args.out_md, 'w', encoding='utf-8') as f:
            f.write(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())

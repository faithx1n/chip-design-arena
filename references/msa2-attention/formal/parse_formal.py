#!/usr/bin/env python3
"""Parse SymbiYosys work directories into concise signoff reports (JSON + Markdown).

Designed to replace committing raw SymbiYosys workdirs (*.il, *.smt2, status.sqlite,
model/, engine_0/, src/) with compact, deterministic, iteration-friendly summary reports.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import glob
import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ET


def parse_sby_meta(sby_path: str) -> dict:
    """Parse tasks, per-task mode/depth/engine from a .sby file."""
    sections: dict[str, list[str]] = {}
    cur = None
    with open(sby_path, encoding='utf-8') as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('[') and line.endswith(']'):
                cur = line[1:-1].strip()
                sections.setdefault(cur, [])
            elif cur is not None:
                sections[cur].append(line)

    tasks: list[str] = []
    for ln in sections.get('tasks', []):
        tok = ln.split()[0]
        if tok:
            tasks.append(tok)
    if not tasks:
        tasks = ['default']

    def _resolve_kv(lines: list[str], task: str) -> list[str]:
        out: list[str] = []
        for ln in lines:
            if ':' in ln:
                prefix, rest = ln.split(':', 1)
                tags = prefix.strip().split()
                if task in tags or ('~' + task not in tags and any(t.startswith('~') for t in tags)):
                    out.append(rest.strip())
            else:
                out.append(ln)
        return out

    task_meta: dict[str, dict] = {}
    for t in tasks:
        opts = _resolve_kv(sections.get('options', []), t)
        engs = _resolve_kv(sections.get('engines', []), t)
        mode = None
        depth = None
        for opt in opts:
            parts = opt.split()
            if len(parts) >= 2 and parts[0] == 'mode':
                mode = parts[1]
            elif len(parts) >= 2 and parts[0] == 'depth':
                try:
                    depth = int(parts[1])
                except ValueError:
                    depth = parts[1]
        task_meta[t] = {
            'mode': mode,
            'depth': depth,
            'engine': '; '.join(engs) if engs else None,
        }

    return {'tasks': tasks, 'task_meta': task_meta}


def _read_sqlite_props(db_path: str) -> dict[str, dict]:
    """Read per-task latest status, timestamp, and property breakdown from status.sqlite."""
    res: dict[str, dict] = {}
    if not os.path.isfile(db_path):
        return res
    try:
        con = sqlite3.connect(db_path)
        cur = con.cursor()
        rows = cur.execute('SELECT id, name, mode, created FROM task ORDER BY id').fetchall()
        for tid, tname, mode, created in rows:
            st_row = cur.execute(
                'SELECT status, created FROM task_status WHERE task=? ORDER BY id DESC LIMIT 1',
                (tid,),
            ).fetchone()
            props = cur.execute(
                """
                SELECT p.kind, COALESCE(s.status, 'UNKNOWN'), COUNT(*)
                FROM task_property p
                LEFT JOIN (
                    SELECT tps.task_property, tps.status
                    FROM task_property_status tps
                    INNER JOIN (
                        SELECT task_property, MAX(id) AS max_id
                        FROM task_property_status
                        GROUP BY task_property
                    ) latest ON tps.id = latest.max_id
                ) s ON p.id = s.task_property
                WHERE p.task = ?
                GROUP BY p.kind, COALESCE(s.status, 'UNKNOWN')
                """,
                (tid,),
            ).fetchall()
            counts = {'assert': {'total': 0, 'pass': 0}, 'cover': {'total': 0, 'pass': 0}, 'assume': {'total': 0}}
            for kind, pst, cnt in props:
                k = (kind or '').lower()
                if k == 'assert':
                    counts['assert']['total'] += cnt
                    if pst in ('PASS', 'PROVED'):
                        counts['assert']['pass'] += cnt
                elif k == 'cover':
                    counts['cover']['total'] += cnt
                    if pst in ('PASS', 'COVERED'):
                        counts['cover']['pass'] += cnt
                elif k == 'assume':
                    counts['assume']['total'] += cnt
            ts = st_row[1] if st_row else created
            res[tname] = {
                'status': st_row[0] if st_row else None,
                'mode': mode,
                'timestamp_utc': (
                    datetime.fromtimestamp(ts, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                    if isinstance(ts, (int, float))
                    else None
                ),
                'properties': counts,
            }
        con.close()
    except sqlite3.Error:
        pass
    return res


def _parse_task_dir(task_dir: str) -> dict:
    info: dict = {
        'status': 'MISSING',
        'elapsed_clock_s': None,
        'elapsed_process_s': None,
        'engine_summary': [],
    }
    if not os.path.isdir(task_dir):
        return info

    status_file = None
    for cand in ('PASS', 'FAIL', 'ERROR', 'TIMEOUT', 'UNKNOWN'):
        p = os.path.join(task_dir, cand)
        if os.path.isfile(p):
            info['status'] = cand
            status_file = p
            break

    if status_file:
        with open(status_file, encoding='utf-8', errors='replace') as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        for ln in lines:
            m_clk = re.search(r'Elapsed clock time.*?\((\d+)\)', ln)
            m_cpu = re.search(r'Elapsed process time.*?\((\d+)\)', ln)
            if m_clk:
                info['elapsed_clock_s'] = int(m_clk.group(1))
            elif m_cpu:
                info['elapsed_process_s'] = int(m_cpu.group(1))
            elif 'returned' in ln or 'Status:' in ln:
                info['engine_summary'].append(ln)

    if info['elapsed_clock_s'] is None:
        xmls = glob.glob(os.path.join(task_dir, '*.xml'))
        if xmls:
            try:
                ts = ET.parse(xmls[0]).getroot().find('testsuite')
                if ts is not None and 'time' in ts.attrib:
                    info['elapsed_clock_s'] = int(float(ts.attrib['time']))
            except Exception:
                pass
    return info


def collect_job(sby_path: str, work_dir: str) -> dict:
    job_name = os.path.splitext(os.path.basename(sby_path))[0]
    suite = 'dpv' if job_name.startswith('dpv') else ('fpv' if job_name.startswith('fpv') else 'formal')
    meta = parse_sby_meta(sby_path)
    db_info = _read_sqlite_props(os.path.join(work_dir, job_name, 'status.sqlite'))

    tasks_out: list[dict] = []
    for tname in meta['tasks']:
        tmeta = meta['task_meta'].get(tname, {})
        tdir = os.path.join(work_dir, job_name if tname == 'default' else f'{job_name}_{tname}')
        dinfo = _parse_task_dir(tdir)
        sinfo = db_info.get(tname, {})

        status = dinfo['status']
        if status == 'MISSING' and sinfo.get('status'):
            status = sinfo['status']

        mode = tmeta.get('mode') or sinfo.get('mode')
        is_cover_mode = (mode == 'cover')
        props = sinfo.get('properties') or {
            'assert': {'total': 0, 'pass': 0},
            'cover': {'total': 0, 'pass': 0},
            'assume': {'total': 0},
        }
        tasks_out.append({
            'task': tname,
            'status': status,
            'mode': mode,
            'depth': tmeta.get('depth'),
            'engine': tmeta.get('engine'),
            'elapsed_clock_s': dinfo['elapsed_clock_s'],
            'elapsed_process_s': dinfo['elapsed_process_s'],
            'asserts_passed': 0 if is_cover_mode else props['assert']['pass'],
            'asserts_total': 0 if is_cover_mode else props['assert']['total'],
            'covers_reached': props['cover']['pass'] if is_cover_mode else 0,
            'covers_total': props['cover']['total'] if is_cover_mode else 0,
            'assumes_total': props['assume']['total'],
            'engine_summary': dinfo['engine_summary'],
            'timestamp_utc': sinfo.get('timestamp_utc'),
        })

    all_pass = bool(tasks_out) and all(t['status'] == 'PASS' for t in tasks_out)
    return {
        'job': job_name,
        'suite': suite,
        'sby': os.path.basename(sby_path),
        'pass': all_pass,
        'tasks_passed': sum(1 for t in tasks_out if t['status'] == 'PASS'),
        'tasks_total': len(tasks_out),
        'tasks': tasks_out,
    }


def render_markdown(summary: dict) -> str:
    lines = [
        '# M3a 形式化验证签核报告（`references/msa2-attention`）',
        '',
        '> 由 `formal/parse_formal.py` 从 SymbiYosys 运行产物自动提取，仅保留精简签核数据；'
        '原始 `.il` / `.smt2` / `status.sqlite` / `model/` / `engine_0/` 中间目录统一输出至外部工作目录（默认 `/tmp/msa2_ref_*`），不入库。',
        '',
        '## 1. 总览摘要',
        '',
        f"- **总状态**：`{'PASS' if summary['pass'] else 'FAIL'}`（`{summary['tasks_passed']} / {summary['tasks_total']}` 个子任务全部通过）",
        f"- **覆盖套件**：{summary['jobs_total']} 个 `.sby` 任务（DPV 算术穷尽证明 + FPV 控制通路无界证明与防虚假通过 Cover）",
        f"- **总计断言 / 覆盖证人**：Assert `{summary['asserts_passed']} / {summary['asserts_total']}`，Cover `{summary['covers_reached']} / {summary['covers_total']}`",
        f"- **更新时间（UTC）**：`{summary['updated_utc']}`",
        '',
        '## 2. 分任务明细',
        '',
        '| 套件 | `.sby` 任务 | 子任务 | 模式 | 深度 | 引擎 | Assert | Cover | 耗时 (s) | 结论 |',
        '|---|---|---|---|---:|---|---:|---:|---:|---|',
    ]
    for job in summary['jobs']:
        suite_tag = job['suite'].upper()
        for t in job['tasks']:
            depth_s = str(t['depth']) if t['depth'] is not None else '∞'
            clk_s = str(t['elapsed_clock_s']) if t['elapsed_clock_s'] is not None else '-'
            a_s = f"{t['asserts_passed']}/{t['asserts_total']}" if t['asserts_total'] else '-'
            c_s = f"{t['covers_reached']}/{t['covers_total']}" if t['covers_total'] else '-'
            lines.append(
                f"| {suite_tag} | `{job['sby']}` | `{t['task']}` | `{t['mode'] or '-'}` "
                f"| `{depth_s}` | `{t['engine'] or '-'}` | `{a_s}` | `{c_s}` | `{clk_s}` | **{t['status']}** |"
            )
    lines.append('')
    return '\n'.join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description='Extract concise SymbiYosys formal verification reports.')
    ap.add_argument('--sby-dir', required=True, help='Directory containing .sby files')
    ap.add_argument('--work-dir', required=True, help='Directory containing SymbiYosys output folders')
    ap.add_argument('--sby-files', nargs='*', help='Specific .sby filenames to parse (default: all *.sby)')
    ap.add_argument('--out-json', required=True, help='Output concise formal_summary.json path')
    ap.add_argument('--out-md', required=True, help='Output concise FORMAL_REPORT.md path')
    ap.add_argument('--merge', action='store_true', help='Merge parsed jobs into existing --out-json by job name')
    args = ap.parse_args()

    sby_dir = os.path.abspath(args.sby_dir)
    work_dir = os.path.abspath(args.work_dir)
    if args.sby_files:
        sby_paths = [os.path.join(sby_dir, fn) for fn in args.sby_files]
    else:
        sby_paths = sorted(glob.glob(os.path.join(sby_dir, '*.sby')))

    jobs_by_name: dict[str, dict] = {}
    if args.merge and os.path.isfile(args.out_json):
        try:
            with open(args.out_json, encoding='utf-8') as f:
                prev = json.load(f)
            for j in prev.get('jobs') or []:
                if isinstance(j, dict) and j.get('job'):
                    jobs_by_name[j['job']] = j
        except Exception:
            pass

    for sp in sby_paths:
        if os.path.isfile(sp):
            rec = collect_job(sp, work_dir)
            jobs_by_name[rec['job']] = rec

    jobs = [jobs_by_name[k] for k in sorted(jobs_by_name)]
    all_tasks = [t for j in jobs for t in j['tasks']]
    summary = {
        'submission': 'references/msa2-attention',
        'updated_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'pass': bool(all_tasks) and all(t['status'] == 'PASS' for t in all_tasks),
        'jobs_total': len(jobs),
        'jobs_passed': sum(1 for j in jobs if j['pass']),
        'tasks_total': len(all_tasks),
        'tasks_passed': sum(1 for t in all_tasks if t['status'] == 'PASS'),
        'asserts_passed': sum(t['asserts_passed'] for t in all_tasks),
        'asserts_total': sum(t['asserts_total'] for t in all_tasks),
        'covers_reached': sum(t['covers_reached'] for t in all_tasks),
        'covers_total': sum(t['covers_total'] for t in all_tasks),
        'jobs': jobs,
    }

    os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
    with open(args.out_json, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
        f.write('\n')

    os.makedirs(os.path.dirname(os.path.abspath(args.out_md)), exist_ok=True)
    with open(args.out_md, 'w', encoding='utf-8', newline='\n') as f:
        f.write(render_markdown(summary))

    print(
        f"[FORMAL-REPORT] {summary['tasks_passed']}/{summary['tasks_total']} tasks PASS "
        f"(asserts={summary['asserts_passed']}/{summary['asserts_total']}, "
        f"covers={summary['covers_reached']}/{summary['covers_total']}) -> {args.out_json}, {args.out_md}"
    )
    return 0 if summary['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

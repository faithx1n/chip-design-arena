#!/usr/bin/env python3
"""Parse merged Verilator coverage.dat + Black-Box/White-Box func_cov.json into Markdown + JSON."""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import subprocess


def parse_verilator_dat(dat_path: str, rtl_dir: str) -> dict:
    """Parse Verilator coverage.dat directly for per-file Line, Toggle, and User coverage."""
    # Verilator coverage.dat lines look like:
    # C '\x01f\x02/path/to/file.sv\x01l\x02123\x01n\x02...\x01t\x02line\x01...' <hit_count>
    stats = collections.defaultdict(lambda: {
        'line_total': 0, 'line_hit': 0,
        'toggle_total': 0, 'toggle_hit': 0,
        'user_total': 0, 'user_hit': 0,
        'uncovered_lines': [],
    })
    rtl_abs = os.path.realpath(rtl_dir)
    rec_re = re.compile(r"^C\s+'([^']+)'\s+(\d+)\s*$")
    path_cache: dict[str, str] = {}

    with open(dat_path, encoding='utf-8', errors='replace') as f:
        for ln in f:
            m = rec_re.match(ln)
            if not m:
                continue
            meta_str, hits = m.group(1), int(m.group(2))
            # Parse \x01<key>\x02<val> pairs
            kv = {}
            for part in meta_str.split('\x01'):
                if '\x02' in part:
                    k, v = part.split('\x02', 1)
                    kv[k] = v
            fpath = kv.get('f', '')
            if not fpath:
                continue
            rpath = path_cache.get(fpath)
            if rpath is None:
                rpath = os.path.realpath(fpath) if os.path.exists(fpath) else fpath
                path_cache[fpath] = rpath
            # Only attribute RTL files under rtl_dir (exclude external FakeRAM behavioral model)
            if not rpath.startswith(rtl_abs):
                continue
            fname = os.path.basename(rpath)
            ctype = kv.get('t', '')
            lineno = int(kv.get('l', '0') or '0')
            st = stats[fname]
            if ctype == 'line':
                st['line_total'] += 1
                if hits > 0:
                    st['line_hit'] += 1
                else:
                    st['uncovered_lines'].append(lineno)
            elif ctype == 'toggle':
                st['toggle_total'] += 1
                if hits > 0:
                    st['toggle_hit'] += 1
            elif ctype == 'user':
                st['user_total'] += 1
                if hits > 0:
                    st['user_hit'] += 1

    # Deduplicate uncovered line numbers per file
    out = {}
    tot_lt = tot_lh = tot_tt = tot_th = 0
    for fname in sorted(stats.keys()):
        st = stats[fname]
        st['uncovered_lines'] = sorted(set(st['uncovered_lines']))
        st['line_pct'] = round(100.0 * st['line_hit'] / max(st['line_total'], 1), 2)
        st['toggle_pct'] = round(100.0 * st['toggle_hit'] / max(st['toggle_total'], 1), 2)
        tot_lt += st['line_total']
        tot_lh += st['line_hit']
        tot_tt += st['toggle_total']
        tot_th += st['toggle_hit']
        out[fname] = st

    return {
        'overall': {
            'line_hit': tot_lh,
            'line_total': tot_lt,
            'line_pct': round(100.0 * tot_lh / max(tot_lt, 1), 2),
            'toggle_hit': tot_th,
            'toggle_total': tot_tt,
            'toggle_pct': round(100.0 * tot_th / max(tot_tt, 1), 2),
        },
        'modules': out,
    }


def render_markdown(code_cov: dict, func_cov: dict) -> str:
    n_mods = len(code_cov['modules'])
    lines = [
        '# M2 三合一覆盖率签核报告（MSA2-V3 M4-Aligned）',
        '',
        '## 1. 总览摘要',
        '',
    ]
    ov = code_cov['overall']
    bb = func_cov.get('cg_blackbox', {})
    wb = func_cov.get('cg_whitebox', {})
    lines += [
        '| 覆盖率维度 | 命中 / 总项 | 覆盖率 | 说明 |',
        '|---|---:|---:|---|',
        f"| **Code — Line (RTL {n_mods} 模块)** | `{ov['line_hit']} / {ov['line_total']}` | **`{ov['line_pct']:.2f}%`** | Verilator `--coverage-line`（排除外部 FakeRAM 行为库） |",
        f"| **Code — Toggle (RTL {n_mods} 模块)** | `{ov['toggle_hit']} / {ov['toggle_total']}` | **`{ov['toggle_pct']:.2f}%`** | Verilator `--coverage-toggle`（含未使用/常量位，详见 Waiver） |",
        f"| **Functional — Black-Box (`cg_blackbox`)** | `{bb.get('covered_bins', 0)} / {bb.get('total_bins', 0)}` | **`{bb.get('pct', 0.0):.2f}%`** | 纯顶层端口/规格 VPlan 覆盖点 + 关键 Cross |",
    ]
    if wb:
        lines.append(
            f"| **Microarch — White-Box (`cg_whitebox`)** | `{wb.get('covered_bins', 0)} / {wb.get('total_bins', 0)}` | **`{wb.get('pct', 0.0):.2f}%`** | 非侵入式内部微架构事件观察器（`MSA2_TB_WHITEBOX=1`） |"
        )

    lines += ['', '## 2. 按模块代码覆盖率明细（Verilator）', '']
    lines += [
        '| RTL 模块 | Line 命中 / 总计 | Line % | Toggle 命中 / 总计 | Toggle % | 未命中行号 |',
        '|---|---:|---:|---:|---:|---|',
    ]
    for fname, st in code_cov['modules'].items():
        ul = ', '.join(str(x) for x in st['uncovered_lines'][:15])
        if len(st['uncovered_lines']) > 15:
            ul += f" ... (+{len(st['uncovered_lines']) - 15})"
        lines.append(
            f"| `{fname}` | `{st['line_hit']}/{st['line_total']}` | `{st['line_pct']:.2f}%` "
            f"| `{st['toggle_hit']}/{st['toggle_total']}` | `{st['toggle_pct']:.2f}%` | `{ul or 'None'}` |"
        )

    for title, cg in (('3. 黑盒功能覆盖率明细（`cg_blackbox`）', bb), ('4. 白盒微架构覆盖率明细（`cg_whitebox`）', wb)):
        if not cg:
            continue
        lines += ['', f'## {title}', '']
        lines += ['| Coverpoint / Cross | 命中 / 总桶 | 覆盖率 | 未命中桶 |', '|---|---:|---:|---|']
        for cp_name, info in cg.get('coverpoints', {}).items():
            miss = ', '.join(info.get('missing', [])) or 'None'
            lines.append(
                f"| `{cp_name}` | `{info['covered']}/{info['total']}` | `{info['pct']:.2f}%` | `{miss}` |"
            )

    return '\n'.join(lines) + '\n'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dat', required=True)
    ap.add_argument('--func-json', required=True)
    ap.add_argument('--rtl-dir', required=True)
    ap.add_argument('--annotate-dir', default='')
    ap.add_argument('--out-md', required=True)
    ap.add_argument('--out-json', required=True)
    args = ap.parse_args()

    if args.annotate_dir:
        os.makedirs(args.annotate_dir, exist_ok=True)
        subprocess.run(
            ['verilator_coverage', '--annotate', args.annotate_dir, args.dat],
            check=False,
        )

    code_cov = parse_verilator_dat(args.dat, args.rtl_dir)
    with open(args.func_json, encoding='utf-8') as f:
        func_cov = json.load(f)

    summary = {'code_coverage': code_cov, 'functional_coverage': func_cov}
    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    md = render_markdown(code_cov, func_cov)
    with open(args.out_md, 'w', encoding='utf-8') as f:
        f.write(md)

    print(md)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

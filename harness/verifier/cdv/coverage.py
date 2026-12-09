"""通用 Verilator 代码覆盖率解析器、黑盒功能覆盖收集器与 Waiver 可达性审计器。

原则（严格黑白分离）：
  - 黑盒功能覆盖（`BlackboxCovergroup`）与端口协议监视器可用于评测 RTL 提交；
  - Verilator Line/Toggle 代码覆盖率仅用于：
    1) Verifier-of-Verifier（审计评测集自身 grader 对参考解的覆盖盲区）；
    2) Track D 验证工程师 CDV 覆盖率收敛与 Waiver 审计题（给定冻结 DUT，评测验证平台质量）。
"""

from __future__ import annotations

import collections
import itertools
import os
import re
from typing import Any, Iterable

_COV_REC_RE = re.compile(r"^C\s+'([^']+)'\s+(\d+)\s*$")


def parse_verilator_coverage_dat(dat_path: str, rtl_dir: str | None = None) -> dict[str, Any]:
    """解析 Verilator 生成的 `coverage.dat`，统计按模块及全局的 Line / Toggle / User 覆盖率。"""
    if not os.path.isfile(dat_path):
        return {
            'ok': False,
            'error': f'coverage.dat 不存在: {dat_path}',
            'overall': {'line_hit': 0, 'line_total': 0, 'line_pct': 0.0, 'toggle_hit': 0, 'toggle_total': 0, 'toggle_pct': 0.0},
            'modules': {},
        }

    rtl_abs = os.path.realpath(rtl_dir) if rtl_dir else None
    stats: dict[str, dict[str, Any]] = collections.defaultdict(lambda: {
        'line_total': 0,
        'line_hit': 0,
        'toggle_total': 0,
        'toggle_hit': 0,
        'user_total': 0,
        'user_hit': 0,
        'covered_lines': [],
        'uncovered_lines': [],
    })
    path_cache: dict[str, str] = {}

    with open(dat_path, encoding='utf-8', errors='replace') as f:
        for ln in f:
            m = _COV_REC_RE.match(ln)
            if not m:
                continue
            meta_str, hits = m.group(1), int(m.group(2))
            kv: dict[str, str] = {}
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
            if rtl_abs and not rpath.startswith(rtl_abs):
                continue

            fname = os.path.basename(rpath)
            ctype = kv.get('t', '')
            lineno = int(kv.get('l', '0') or '0')
            st = stats[fname]
            if ctype == 'line':
                st['line_total'] += 1
                if hits > 0:
                    st['line_hit'] += 1
                    st['covered_lines'].append(lineno)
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

    modules: dict[str, dict[str, Any]] = {}
    tot_lt = tot_lh = tot_tt = tot_th = 0
    for fname in sorted(stats.keys()):
        st = stats[fname]
        cov_set = set(st['covered_lines'])
        uncov_set = set(st['uncovered_lines']) - cov_set
        st['covered_lines'] = sorted(cov_set)
        st['uncovered_lines'] = sorted(uncov_set)
        st['line_pct'] = round(100.0 * st['line_hit'] / max(st['line_total'], 1), 2)
        st['toggle_pct'] = round(100.0 * st['toggle_hit'] / max(st['toggle_total'], 1), 2)
        tot_lt += st['line_total']
        tot_lh += st['line_hit']
        tot_tt += st['toggle_total']
        tot_th += st['toggle_hit']
        modules[fname] = st

    return {
        'ok': True,
        'overall': {
            'line_hit': tot_lh,
            'line_total': tot_lt,
            'line_pct': round(100.0 * tot_lh / max(tot_lt, 1), 2),
            'toggle_hit': tot_th,
            'toggle_total': tot_tt,
            'toggle_pct': round(100.0 * tot_th / max(tot_tt, 1), 2),
        },
        'modules': modules,
    }


class BlackboxCovergroup:
    """纯黑盒 VPlan 功能覆盖与交叉覆盖收集器（仅基于顶层激励与响应采样）。"""

    def __init__(self, name: str = 'cg_blackbox') -> None:
        self.name = name
        self._bins: dict[str, list[str]] = {}
        self._hits: dict[str, dict[str, int]] = {}

    def add_coverpoint(self, cp_name: str, bins: Iterable[str]) -> None:
        b_list = [str(b) for b in bins]
        self._bins[cp_name] = b_list
        self._hits[cp_name] = {b: 0 for b in b_list}

    def add_cross(self, cross_name: str, cp_a: str, cp_b: str, *, sep: str = 'x') -> None:
        bins = [f'{a}{sep}{b}' for a, b in itertools.product(self._bins[cp_a], self._bins[cp_b])]
        self.add_coverpoint(cross_name, bins)

    def hit(self, cp_name: str, bin_name: str) -> None:
        b = str(bin_name)
        if cp_name in self._hits and b in self._hits[cp_name]:
            self._hits[cp_name][b] += 1

    def hit_cross(self, cross_name: str, val_a: str, val_b: str, *, sep: str = 'x') -> None:
        self.hit(cross_name, f'{val_a}{sep}{val_b}')

    def summary(self) -> dict[str, Any]:
        tot = cov = 0
        cps: dict[str, Any] = {}
        for cp_name, b_list in self._bins.items():
            hmap = self._hits[cp_name]
            c = sum(1 for b in b_list if hmap[b] > 0)
            t = len(b_list)
            tot += t
            cov += c
            cps[cp_name] = {
                'covered': c,
                'total': t,
                'pct': round(100.0 * c / max(t, 1), 2),
                'missing': [b for b in b_list if hmap[b] == 0],
            }
        return {
            'name': self.name,
            'covered_bins': cov,
            'total_bins': tot,
            'pct': round(100.0 * cov / max(tot, 1), 2),
            'coverpoints': cps,
        }


def audit_coverage_waivers(
    submitted_waivers: Iterable[int],
    *,
    truly_unreachable: Iterable[int],
    truly_reachable: Iterable[int],
) -> dict[str, Any]:
    """审计覆盖率 Waiver 清单：严禁将真可达分支放进 waiver，同时不得遗漏真不可达防卫行。"""
    waived = {int(x) for x in submitted_waivers}
    unreach = {int(x) for x in truly_unreachable}
    reach = {int(x) for x in truly_reachable}

    false_waivers = sorted(waived & reach)
    missing_waivers = sorted(unreach - waived)
    extra_unknown = sorted(waived - unreach - reach)
    ok = (len(false_waivers) == 0) and (len(missing_waivers) == 0) and (len(extra_unknown) == 0)
    return {
        'ok': ok,
        'false_waivers_on_reachable': false_waivers,
        'missing_unreachable_waivers': missing_waivers,
        'unknown_waived_lines': extra_unknown,
        'valid_waived': sorted(waived & unreach),
    }


def render_coverage_markdown(code_cov: dict[str, Any], func_cov: dict[str, Any] | None = None) -> str:
    """将 Verilator 代码覆盖与黑盒功能覆盖渲染为结构化 Markdown 摘要。"""
    ov = code_cov.get('overall') or {}
    lines = [
        '# CDV Coverage Report',
        '',
        '| Dimension | Hit / Total | Coverage |',
        '|---|---:|---:|',
        f"| Code Line | `{ov.get('line_hit', 0)} / {ov.get('line_total', 0)}` | `{ov.get('line_pct', 0.0):.2f}%` |",
        f"| Code Toggle | `{ov.get('toggle_hit', 0)} / {ov.get('toggle_total', 0)}` | `{ov.get('toggle_pct', 0.0):.2f}%` |",
    ]
    if func_cov:
        lines.append(
            f"| Functional ({func_cov.get('name', 'blackbox')}) "
            f"| `{func_cov.get('covered_bins', 0)} / {func_cov.get('total_bins', 0)}` "
            f"| `{func_cov.get('pct', 0.0):.2f}%` |"
        )
    mods = code_cov.get('modules') or {}
    if mods:
        lines += ['', '| Module | Line | Toggle | Uncovered Lines |', '|---|---:|---:|---|']
        for fn, st in mods.items():
            ul = ', '.join(str(x) for x in st.get('uncovered_lines', [])[:15]) or 'None'
            lines.append(
                f"| `{fn}` | `{st['line_hit']}/{st['line_total']}` ({st['line_pct']:.2f}%) "
                f"| `{st['toggle_hit']}/{st['toggle_total']}` ({st['toggle_pct']:.2f}%) | `{ul}` |"
            )
    return '\n'.join(lines) + '\n'

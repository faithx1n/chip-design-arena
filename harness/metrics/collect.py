"""指标收集与客观算分：汇总 sim / g1b / pnr / fpga 与成本指纹，写出 metrics.json。

用法：
    python3 harness/metrics/collect.py --task <design_id> --model <model_name> \
        --sim <sim_out_dir> --g1b <g1b_out_dir> --pnr <pnr_out_dir> \
        --grading-config <config.json> --eval-mode clean_sandbox \
        --out results/<design_id>/<model_name>/run_1/metrics.json

修复与增强：
1. 修复 Yosys 0.68 synth_stat.txt（数量在前、单元名在后）与旧版格式双兼容的 latch 识别，
   并检查 synth_check.txt（0 problems），不再误把无统计信息的 1_synth.log 当成 0 latch；
2. 修复 sim FAIL (TIMEOUT ...) 漏匹配问题，优先读 sim_summary.json 并兼容 summary.txt；
3. 按 grading/config.json 实现硬门禁乘积算分（区分自动化 Core 分与可选 G5 上板分）；
4. 补齐完整可复现指纹（orfs_image_digest、verilator_version、cocotb_version、git_commit、
   eval_mode、spec_version、heldout_version）与可选成本遥测（--cost-json）。
"""

import argparse
import json
import os
import re
import subprocess
from datetime import datetime, timezone


def _read(path: str) -> str:
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def _read_json(path: str):
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _cmd_out(cmd: list[str], timeout: int = 10) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if r.returncode == 0:
            s = r.stdout.strip()
            return s.splitlines()[0].strip() if s else None
    except Exception:
        pass
    return None


def _orfs_image(pnr_dir: str | None) -> str | None:
    if pnr_dir:
        meta = _read_json(os.path.join(pnr_dir, 'pnr_meta.json'))
        if isinstance(meta, dict) and meta.get('orfs_image'):
            return meta['orfs_image']
    try:
        out = subprocess.run(
            ['docker', 'images', '--digests', '--format', '{{.Repository}}@{{.Digest}} {{.Tag}}'],
            capture_output=True, text=True, timeout=15,
        ).stdout
        for line in out.splitlines():
            if line.startswith('openroad/orfs@sha256:'):
                return line.split()[0]
    except Exception:
        pass
    return None


def collect_fingerprint(pnr_dir: str | None, heldout_version: str | None,
                        eval_mode: str, spec_version: str | None) -> dict:
    return {
        'timestamp_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'eval_mode': eval_mode,
        'spec_version': spec_version,
        'heldout_version': heldout_version,
        'orfs_image': _orfs_image(pnr_dir),
        'verilator_version': _cmd_out(['verilator', '--version']),
        'cocotb_version': _cmd_out(['cocotb-config', '--version']),
        'yosys_version': _cmd_out(['yosys', '-V']),
        'git_commit': _cmd_out(['git', 'rev-parse', '--short', 'HEAD']),
    }


def collect_sim(sim_dir: str | None) -> dict | None:
    if not sim_dir or not os.path.isdir(sim_dir):
        return None

    cases: dict[str, str] = {}
    details: dict[str, str] = {}

    sim_json = _read_json(os.path.join(sim_dir, 'sim_summary.json'))
    if isinstance(sim_json, dict) and isinstance(sim_json.get('cases'), list):
        for item in sim_json['cases']:
            name = item.get('name')
            status = item.get('status')
            if name and status:
                cases[name] = status
                if item.get('detail'):
                    details[name] = item['detail']
    else:
        summary = _read(os.path.join(sim_dir, 'summary.txt'))
        # 兼容 "name PASS"、"name FAIL"、"name FAIL (TIMEOUT 300s)"
        for m in re.finditer(r'^(\S+)\s+(PASS|FAIL)(?:\s+(.*))?$', summary, re.M):
            name, st, extra = m.group(1), m.group(2), (m.group(3) or '').strip()
            if st == 'FAIL' and 'TIMEOUT' in extra.upper():
                cases[name] = 'TIMEOUT'
            else:
                cases[name] = st
            if extra:
                details[name] = extra

    errs = {}
    for name in cases:
        log = _read(os.path.join(sim_dir, name, 'sim.log'))
        # 取最后一次指标日志（背靠背双查询场景可包含 q1 与 q2_b2b，取全量列表并汇总最差值）
        matches = list(re.finditer(
            r'max_abs=([\d.eE+-]+)\s+max_rel=([\d.eE+-]+)(?:\s+rmse=([\d.eE+-]+))?(?:\s+gain_err=([\d.eE+-]+))?(?:\s+exceed=(\d+))?',
            log,
        ))
        cycs = [int(c) for c in re.findall(r'响应周期数\s+(\d+)', log)]
        if matches or cycs:
            entry = {}
            if matches:
                entry['max_abs'] = max(float(m.group(1)) for m in matches)
                entry['max_rel'] = max(float(m.group(2)) for m in matches)
                rmses = [float(m.group(3)) for m in matches if m.group(3) is not None]
                gains = [float(m.group(4)) for m in matches if m.group(4) is not None]
                excs = [int(m.group(5)) for m in matches if m.group(5) is not None]
                if rmses:
                    entry['rmse'] = max(rmses)
                if gains:
                    entry['gain_err'] = max(gains)
                if excs:
                    entry['exceed'] = sum(excs)
            entry['cycles'] = max(cycs) if cycs else None
            errs[name] = entry

    return {
        'cases': cases,
        'details': details,
        'errors': errs,
        'total': len(cases),
        'passed': sum(1 for v in cases.values() if v == 'PASS'),
        'failed': sum(1 for v in cases.values() if v != 'PASS'),
        'pass': (bool(cases) and all(v == 'PASS' for v in cases.values())),
    }


# ORFS 把最终指标写在 logs/<platform>/<design>/base/6_report.json
PNR_KEYS = {
    'cell_area_um2': 'finish__design__instance__area__stdcell',
    'macro_area_um2': 'finish__design__instance__area__macros',
    'instance_area_um2': 'finish__design__instance__area',
    'instance_count': 'finish__design__instance__count',
    'setup_ws_ps': 'finish__timing__setup__ws',
    'setup_tns_ps': 'finish__timing__setup__tns',
    'hold_ws_ps': 'finish__timing__hold__ws',
    'hold_tns_ps': 'finish__timing__hold__tns',
    'fmax_hz': 'finish__timing__fmax',
    'power_total_w': 'finish__power__total',
    'setup_violations': 'finish__timing__drv__setup_violation_count',
    'hold_violations': 'finish__timing__drv__hold_violation_count',
    'drc_violations': 'finish__design__violations',
}

# Yosys 0.68 4-col synth_stat.txt 格式:
#   "   123   45.6    123   45.6   DLLx1_ASAP7_75t_R" 或 "   12   -   12   -   $_DLATCH_P_"
LATCH_4COL_RE = re.compile(
    r'^\s*(\d+)\s+\S+\s+\S+\s+\S+\s+(?:\$_?d?latch\S*|DLL\w*)\b',
    re.I | re.M,
)
# Yosys 0.71 2-col stat 格式（无子模块时）:
#   "    12   $_DLATCH_P_" 或 "    8   DLLx1_ASAP7_75t_R"
LATCH_2COL_RE = re.compile(
    r'^\s*(\d+)\s+(?:\$_?d?latch\S*|DLL\w*)\b',
    re.I | re.M,
)
# 旧版 Yosys stat 格式（单元名在前）:
#   "   $_DLATCH_P_   12" 或 "   DLLx1_ASAP7_75t_R   4"
LATCH_OLD_FMT_RE = re.compile(
    r'^\s*(?:\$_?d?latch\S*|DLL\w*)\s+(\d+)\b',
    re.I | re.M,
)


def parse_yosys_latch_count(stat_text: str) -> int:
    """从 Yosys synth_stat.txt / stat 输出文本中统计 latch 单元总数（三格式全兼容）。"""
    total = 0
    for rx in (LATCH_4COL_RE, LATCH_2COL_RE, LATCH_OLD_FMT_RE):
        for m in rx.finditer(stat_text):
            total += int(m.group(1))
    return total


def _check_yosys_synth(pnr_dir: str) -> tuple[int | None, int | None]:
    """检查 synth_stat.txt（优先）/ 1_1_yosys.rpt 的 latch 数，以及 synth_check.txt 问题数。

    注意：不读取 OpenROAD 的 1_synth.log（不含 Yosys cell stat，否则会误判为 0 latch）。
    """
    stat_candidates = []
    check_problems = None
    for base, _dirs, files in os.walk(pnr_dir):
        for fn in files:
            full = os.path.join(base, fn)
            if fn in ('synth_stat.txt', '1_1_yosys.rpt'):
                stat_candidates.append((0 if fn == 'synth_stat.txt' else 1, full))
            elif fn == 'synth_check.txt':
                txt = _read(full)
                m = re.search(r'Found and reported\s+(\d+)\s+problems', txt)
                if m:
                    check_problems = int(m.group(1))

    if not stat_candidates:
        return (None, check_problems)

    # 只选最高优先级的统计文件，避免对同一设计的多个副本重复累加
    stat_candidates.sort(key=lambda x: x[0])
    txt = _read(stat_candidates[0][1])
    if not txt.strip():
        return (None, check_problems)
    return (parse_yosys_latch_count(txt), check_problems)


def collect_g1b(g1b_dir: str | None) -> dict | None:
    if not g1b_dir or not os.path.isdir(g1b_dir):
        return None
    return _read_json(os.path.join(g1b_dir, 'g1b_summary.json'))


def _parse_block_instance_count(stat_text: str, block_name: str) -> int:
    """从顶层 Yosys synth_stat.txt 解析层次化子宏实例数量（默认 1）。"""
    esc = re.escape(block_name)
    patterns = (
        re.compile(rf'^\s*(\d+)\s+\S+\s+\S+\s+\S+\s+{esc}\b', re.M),
        re.compile(rf'^\s*(\d+)\s+{esc}\b', re.M),
        re.compile(rf'^\s*{esc}\s+(\d+)\b', re.M),
    )
    for rx in patterns:
        m = rx.search(stat_text)
        if m:
            return int(m.group(1))
    return 1


def _collect_single_pnr_dir(report_path: str, pnr_root: str) -> dict | None:
    raw = _read_json(report_path)
    if not isinstance(raw, dict):
        return None
    out = {k: raw.get(v) for k, v in PNR_KEYS.items()}
    out['stdcell_count'] = raw.get('finish__design__instance__count__stdcell')
    out['ir_drop_worst_v'] = raw.get('finish__design_powergrid__drop__worst__net:VDD__corner:default')

    # ORFS 26Q4 把布线 DRC / 线长 / 通孔数写在同目录的 5_2_route.json 中（6_report.json 不含 finish__design__violations）
    route_raw = _read_json(os.path.join(os.path.dirname(report_path), '5_2_route.json'))
    if isinstance(route_raw, dict):
        if out.get('drc_violations') is None:
            out['drc_violations'] = route_raw.get('detailedroute__route__drc_errors')
        out['wirelength_um'] = route_raw.get('detailedroute__route__wirelength')
        out['via_count'] = route_raw.get('detailedroute__route__vias')
        out['antenna_violations'] = route_raw.get('detailedroute__antenna__violating__nets')

    out['completed'] = True
    # 对应 reports/<platform>/<design>/<variant> 目录（若不存在则回退扫描整个 pnr_root）
    rel_log_dir = os.path.relpath(os.path.dirname(report_path), pnr_root)
    parts = rel_log_dir.split(os.sep)
    rpt_dir = None
    if len(parts) >= 2 and parts[0] == 'logs':
        cand = os.path.join(pnr_root, 'reports', *parts[1:])
        if os.path.isdir(cand):
            rpt_dir = cand
    latch_count, check_problems = _check_yosys_synth(rpt_dir if rpt_dir else pnr_root)
    out['latch_count'] = latch_count
    out['synth_check_problems'] = check_problems
    out['g2_no_latch'] = (
        latch_count == 0 and (check_problems in (None, 0))
    ) if latch_count is not None else False

    setup_ws = out.get('setup_ws_ps')
    hold_ws = out.get('hold_ws_ps')
    drc = out.get('drc_violations')
    out['g3_timing_pass'] = (
        setup_ws is not None and hold_ws is not None and setup_ws >= 0 and hold_ws >= 0
    )
    out['g4_drc_clean'] = (drc == 0) if drc is not None else False
    out['pass'] = bool(out['g2_no_latch'] and out['g3_timing_pass'] and out['g4_drc_clean'])
    out['report'] = os.path.relpath(report_path, pnr_root)
    out['raw_key_count'] = len(raw)
    out['_rpt_dir'] = rpt_dir
    return out


def collect_pnr(pnr_dir: str | None) -> dict | None:
    if not pnr_dir or not os.path.isdir(pnr_dir):
        return None
    scan_root = os.path.join(pnr_dir, 'logs')
    if not os.path.isdir(scan_root):
        scan_root = pnr_dir
    report_paths = []
    for base, _dirs, files in os.walk(scan_root):
        if '6_report.json' in files:
            report_paths.append(os.path.join(base, '6_report.json'))
    report_paths.sort()
    if not report_paths:
        # 即使未跑完 6_final，也返回已合成的 latch 检查，方便失败归因
        latch_count, check_problems = _check_yosys_synth(pnr_dir)
        return {
            'completed': False,
            'latch_count': latch_count,
            'synth_check_problems': check_problems,
            'g2_no_latch': (latch_count == 0 and (check_problems in (None, 0))) if latch_count is not None else False,
            'g3_timing_pass': False,
            'g4_drc_clean': False,
            'pass': False,
        }

    # 扁平单报告（常规流程）
    if len(report_paths) == 1:
        res = _collect_single_pnr_dir(report_paths[0], pnr_dir)
        if res is not None:
            res.pop('_rpt_dir', None)
        return res

    # 层次化 BLOCKS 流程：识别顶层报告与硬化子宏报告（logs/<platform>/<top>_<block>/...）
    meta = _read_json(os.path.join(pnr_dir, 'pnr_meta.json'))
    meta_design = meta.get('design_name') if isinstance(meta, dict) else None

    def _design_name_of(rp: str) -> str:
        rel = os.path.relpath(rp, pnr_dir).split(os.sep)
        # logs/<platform>/<design>/<variant>/6_report.json
        if len(rel) >= 4 and rel[0] == 'logs':
            return rel[2]
        return os.path.basename(os.path.dirname(rp))

    by_name = {rp: _design_name_of(rp) for rp in report_paths}
    top_rp = None
    if meta_design:
        for rp, dn in by_name.items():
            if dn == meta_design:
                top_rp = rp
                break
    if top_rp is None:
        top_rp = min(report_paths, key=lambda rp: (len(by_name[rp]), rp))
    top_name = by_name[top_rp]

    out = _collect_single_pnr_dir(top_rp, pnr_dir)
    if out is None:
        return None
    top_rpt_dir = out.pop('_rpt_dir', None)
    top_stat_txt = ''
    if top_rpt_dir and os.path.isfile(os.path.join(top_rpt_dir, 'synth_stat.txt')):
        top_stat_txt = _read(os.path.join(top_rpt_dir, 'synth_stat.txt'))

    subblocks = {}
    prefix = top_name + '_'
    for rp in report_paths:
        if rp == top_rp:
            continue
        dn = by_name[rp]
        if not dn.startswith(prefix):
            continue
        blk_name = dn[len(prefix):]
        sub = _collect_single_pnr_dir(rp, pnr_dir)
        if sub is None:
            continue
        sub.pop('_rpt_dir', None)
        inst_cnt = _parse_block_instance_count(top_stat_txt, blk_name) if top_stat_txt else 1
        subblocks[blk_name] = {
            'instances': inst_cnt,
            'cell_area_um2': sub.get('cell_area_um2'),
            'stdcell_count': sub.get('stdcell_count'),
            'power_total_w': sub.get('power_total_w'),
            'fmax_hz': sub.get('fmax_hz'),
            'setup_ws_ps': sub.get('setup_ws_ps'),
            'hold_ws_ps': sub.get('hold_ws_ps'),
            'drc_violations': sub.get('drc_violations'),
            'latch_count': sub.get('latch_count'),
            'g2_no_latch': sub.get('g2_no_latch'),
            'g3_timing_pass': sub.get('g3_timing_pass'),
            'g4_drc_clean': sub.get('g4_drc_clean'),
            'pass': sub.get('pass'),
        }

    if subblocks:
        out['hierarchical'] = True
        out['top_cell_area_um2'] = out.get('cell_area_um2')
        out['top_power_total_w'] = out.get('power_total_w')
        out['subblocks'] = subblocks

        total_cell_area = float(out['cell_area_um2'] or 0.0)
        total_stdcell_cnt = int(out['stdcell_count'] or 0)
        total_power = float(out['power_total_w'] or 0.0)
        total_drc = int(out['drc_violations'] or 0) if out.get('drc_violations') is not None else None
        total_latch = int(out['latch_count'] or 0) if out.get('latch_count') is not None else None
        min_fmax = out.get('fmax_hz')

        for sb in subblocks.values():
            n = sb['instances']
            if sb['cell_area_um2'] is not None:
                total_cell_area += n * float(sb['cell_area_um2'])
            if sb['stdcell_count'] is not None:
                total_stdcell_cnt += n * int(sb['stdcell_count'])
            if sb['power_total_w'] is not None:
                total_power += n * float(sb['power_total_w'])
            if total_drc is not None and sb['drc_violations'] is not None:
                total_drc += int(sb['drc_violations'])
            elif sb['drc_violations'] is None:
                total_drc = None
            if total_latch is not None and sb['latch_count'] is not None:
                total_latch += int(sb['latch_count'])
            elif sb['latch_count'] is None:
                total_latch = None
            if sb['fmax_hz'] is not None and (min_fmax is None or sb['fmax_hz'] < min_fmax):
                min_fmax = sb['fmax_hz']

        out['cell_area_um2'] = round(total_cell_area, 3)
        out['stdcell_count'] = total_stdcell_cnt
        out['power_total_w'] = round(total_power, 6)
        out['drc_violations'] = total_drc
        out['latch_count'] = total_latch
        out['fmax_hz'] = min_fmax
        out['g2_no_latch'] = bool(out['g2_no_latch'] and all(sb['g2_no_latch'] for sb in subblocks.values()))
        out['g3_timing_pass'] = bool(out['g3_timing_pass'] and all(sb['g3_timing_pass'] for sb in subblocks.values()))
        out['g4_drc_clean'] = bool(out['g4_drc_clean'] and all(sb['g4_drc_clean'] for sb in subblocks.values()))
        out['pass'] = bool(out['g2_no_latch'] and out['g3_timing_pass'] and out['g4_drc_clean'])

    return out


def compute_score(gates: dict, grading_cfg: dict | None) -> dict:
    """按 docs/methodology.md §3.1 硬门禁一票否决原则计算端到端任务乘积得分。

    返回：
      - gate_flags: {f_i, t_i, g_i, b_i}
      - ppa_score:  0..100（若配置未校准为 null 则返回 None）
      - core_score: f_i * t_i * g_i * ppa_score（全自动容器化可复现分）
      - full_score: core_score * b_i（含 FPGA G5 上板分）
    """
    g1 = gates.get('g1_function')
    g1b = gates.get('g1b_test_strength')
    pnr = gates.get('g2_g4_physical')
    g5 = gates.get('g5_board')

    f_i = 1 if (isinstance(g1, dict) and g1.get('pass') is True) else 0

    kill_thresh = None
    if isinstance(grading_cfg, dict):
        kt = grading_cfg.get('g1b_kill_threshold')
        if isinstance(kt, dict):
            kill_thresh = kt.get('value')
        elif isinstance(kt, (int, float)):
            kill_thresh = kt

    if isinstance(g1b, dict) and g1b.get('valid_tb') is True:
        kr = float(g1b.get('kill_rate', 0.0))
        if kill_thresh is not None:
            t_i = 1 if kr >= float(kill_thresh) else 0
        else:
            t_i = None  # 阈值尚未校准
    elif g1b is None:
        t_i = 0
    else:
        t_i = 0

    g_i = 1 if (isinstance(pnr, dict) and pnr.get('pass') is True) else 0
    b_i = 1 if (isinstance(g5, dict) and g5.get('pass') is True) else (None if g5 is None else 0)

    ppa_score = None
    ppa_detail = None
    if isinstance(grading_cfg, dict) and isinstance(pnr, dict) and pnr.get('completed'):
        ppa_cfg = grading_cfg.get('ppa') or {}
        a_ref = ppa_cfg.get('area_um2')
        p_ref = ppa_cfg.get('power_mw')
        f_ref = ppa_cfg.get('fmax_mhz')
        weights = ppa_cfg.get('weights') or {'area': 0.4, 'power': 0.3, 'timing': 0.3}
        if a_ref and p_ref and f_ref:
            a_act = pnr.get('cell_area_um2')
            p_act = (pnr.get('power_total_w') * 1000.0) if pnr.get('power_total_w') is not None else None
            f_act = (pnr.get('fmax_hz') / 1e6) if pnr.get('fmax_hz') is not None else None
            if a_act and p_act and f_act:
                s_area = min(1.0, float(a_ref) / float(a_act))
                s_power = min(1.0, float(p_ref) / float(p_act))
                s_timing = min(1.0, float(f_act) / float(f_ref))
                w_sum = float(weights['area']) + float(weights['power']) + float(weights['timing'])
                ppa_score = 100.0 * (
                    float(weights['area']) * s_area
                    + float(weights['power']) * s_power
                    + float(weights['timing']) * s_timing
                ) / w_sum
                ppa_detail = {
                    'area_ratio': round(s_area, 4),
                    'power_ratio': round(s_power, 4),
                    'timing_ratio': round(s_timing, 4),
                }

    # 硬门禁任一明确失败则直接 0 分；若门禁全过但阈值未校准，则显式标 pending_calibration
    if f_i == 0 or t_i == 0 or g_i == 0:
        core_score = 0.0
    elif t_i is None or ppa_score is None:
        core_score = None
    else:
        core_score = round(f_i * t_i * g_i * ppa_score, 4)

    if core_score == 0.0 or b_i == 0:
        full_score = 0.0
    elif core_score is None or b_i is None:
        full_score = None
    else:
        full_score = round(core_score * b_i, 4)

    return {
        'gate_flags': {'f_i': f_i, 't_i': t_i, 'g_i': g_i, 'b_i': b_i},
        'g1b_kill_threshold': kill_thresh,
        'ppa_score': round(ppa_score, 4) if ppa_score is not None else None,
        'ppa_detail': ppa_detail,
        'core_score': core_score,
        'full_score': full_score,
        'calibrated': (kill_thresh is not None and ppa_score is not None),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--task', required=True)
    ap.add_argument('--model', required=True)
    ap.add_argument('--sim')
    ap.add_argument('--g1b')
    ap.add_argument('--pnr')
    ap.add_argument('--fpga')
    ap.add_argument('--grading-config', help='grading/config.json 路径')
    ap.add_argument('--cost-json', help='可选成本遥测 JSON（wall_clock_sec/tool_calls/tokens_in/tokens_out）')
    ap.add_argument('--eval-mode', default='pilot_shared_repo',
                    choices=['pilot_shared_repo', 'clean_sandbox'])
    ap.add_argument('--spec-version', default=None)
    ap.add_argument('--heldout-version', default=None)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    grading_cfg = _read_json(args.grading_config) if args.grading_config else None
    heldout_ver = args.heldout_version or (
        grading_cfg.get('heldout_version') if isinstance(grading_cfg, dict) else None
    )

    gates = {
        'g1_function': collect_sim(args.sim),
        'g1b_test_strength': collect_g1b(args.g1b),
        'g2_g4_physical': collect_pnr(args.pnr),
        'g5_board': _read_json(args.fpga) if args.fpga else None,
    }
    score_block = compute_score(gates, grading_cfg)
    fp = collect_fingerprint(args.pnr, heldout_ver, args.eval_mode, args.spec_version)

    out = {
        'task': args.task,
        'model': args.model,
        'eval_mode': args.eval_mode,
        'heldout_version': heldout_ver,
        'orfs_image': fp['orfs_image'],
        'fingerprint': fp,
        'gates': gates,
        'score': score_block,
        'cost': _read_json(args.cost_json) if args.cost_json else None,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print('写出', args.out)


if __name__ == '__main__':
    main()

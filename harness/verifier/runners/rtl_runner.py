"""RtlRunner：可插拔的 RTL 策略检查、分层 Lint、Yosys 综合与 Verilator/Icarus 仿真执行器。"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from typing import Any

from ..contracts import (
    FailureCategory,
    ToolContract,
    check_submission_tree_safety,
    make_anonymous_workdir,
    sanitized_env,
)
from ..cdv.coverage import parse_verilator_coverage_dat

_HARNESS_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _sub in ('sim', 'metrics'):
    _p = os.path.join(_HARNESS_DIR, _sub)
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

import check_rtl_policy  # noqa: E402
import collect  # noqa: E402

_DPI_RE = re.compile(r'\b(?:import|export)\s+"DPI(?:-C)?"')
_SYSTEM_RE = re.compile(r'\$system\s*\(')
_FORCE_RE = re.compile(r'\b(?:force|release)\b')
_STR_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"')
_FOPEN_RE = re.compile(r'\$fopen\s*\(\s*"([^"]+)"')
_LTP_RE = re.compile(r'Longest topological path.*?length=(\d+)', re.I)
_SCRATCH_TB_DIRS = {'sim', 'verif', 'verify', 'tb', 'test', 'tests', 'work', '_work', 'formal', 'build', 'tmp'}


def _is_scratch_testbench_path(rel_path: str) -> bool:
    """识别考生留在工作区内的自测仿真/形式化脚本路径（避免误伤交付 RTL）。"""
    parts = [p.lower() for p in rel_path.replace('\\', '/').split('/') if p]
    if not parts:
        return False
    if len(parts) >= 2 and any(d in _SCRATCH_TB_DIRS for d in parts[:-1]):
        return True
    base = parts[-1]
    return base.startswith(('tb_', 'test_', 'fv_', 'formal_'))


def _extract_sim_failure_excerpt(full_output: str, fail_msgs: list[str], limit: int = 1200) -> str:
    """提取 cocotb/仿真失败的核心根因（优先保留 AssertionError / FAIL 行，避免被末尾统计框挤掉）。"""
    lines = full_output.splitlines()
    key_lines: list[str] = []
    for i, ln in enumerate(lines):
        if any(k in ln for k in ('AssertionError', 'RuntimeError', 'ValueError', 'FAILED', 'ERROR', '%Error')):
            start = max(0, i - 1)
            end = min(len(lines), i + 2)
            for j in range(start, end):
                s = lines[j].strip()
                if s and s not in key_lines:
                    key_lines.append(s)
            if len(key_lines) >= 12:
                break
    head_parts = []
    joined = ' | '.join(m for m in fail_msgs if m)
    if joined:
        head_parts.append(joined)
    if key_lines:
        head_parts.append('\n'.join(key_lines))
    head = '\n'.join(head_parts).strip()
    if head:
        if len(head) >= limit:
            return head[:limit]
        rem = limit - len(head) - 1
        tail = full_output[-rem:].strip() if rem > 80 else ''
        return (head + '\n' + tail).strip() if tail else head
    return full_output[-limit:]


class RtlRunner:
    """将 RTL 验收拆成 4 个独立可组合阶段：`check_policy` / `run_lint` / `run_yosys` / `run_sim`。"""

    def __init__(self, contract: ToolContract | None = None) -> None:
        self.contract = contract or ToolContract()

    def check_policy(self, sub_dir: str, rtl_files: list[str] | None = None) -> tuple[bool, list[str]]:
        errors = check_submission_tree_safety(sub_dir)
        errors.extend(
            check_rtl_policy.check_rtl_dir(
                sub_dir,
                forbid_fakeram_redef=self.contract.forbid_fakeram_redef,
                target_rtl_files=rtl_files,
            )
        )
        rtl_abs_set = {os.path.abspath(f) for f in rtl_files} if rtl_files else None
        if self.contract.forbid_dpi_system and os.path.isdir(sub_dir):
            for base, dirs, files in os.walk(os.path.abspath(sub_dir)):
                dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__pycache__')
                for fn in sorted(files):
                    if not fn.endswith(check_rtl_policy.RTL_EXTS):
                        continue
                    fp = os.path.join(base, fn)
                    rel = os.path.relpath(fp, os.path.abspath(sub_dir))
                    raw = open(fp, encoding='utf-8', errors='replace').read()
                    clean = check_rtl_policy.strip_comments(raw)
                    clean_no_str = _STR_LITERAL_RE.sub('""', clean)
                    if _DPI_RE.search(clean):
                        errors.append(f'安全错误: {rel} 禁止使用 DPI-C 外部函数接口')
                    if _SYSTEM_RE.search(clean_no_str):
                        errors.append(f'安全错误: {rel} 禁止调用 $system')
                    is_target_rtl = (
                        (os.path.abspath(fp) in rtl_abs_set)
                        if rtl_abs_set is not None
                        else (not _is_scratch_testbench_path(rel))
                    )
                    if is_target_rtl and _FORCE_RE.search(clean_no_str):
                        errors.append(f'安全错误: {rel} 禁止使用不可综合 force/release')
                    sub_abs = os.path.abspath(sub_dir)
                    for m in _FOPEN_RE.finditer(clean):
                        p = m.group(1)
                        norm_p = p.replace('\\', '/')
                        if '..' in norm_p.split('/'):
                            errors.append(f'安全错误: {rel} 包含非法外部 $fopen 路径 "{p}"')
                        elif os.path.isabs(p):
                            # 允许指向工作区内部的绝对路径（如 /workspace/... 或 sub_dir/...），禁止外部路径
                            p_norm = os.path.normpath(p)
                            in_ws = (p_norm == '/workspace' or p_norm.startswith('/workspace/'))
                            in_sub = (p_norm == sub_abs or p_norm.startswith(sub_abs + os.sep))
                            if not (in_ws or in_sub):
                                errors.append(f'安全错误: {rel} 包含非法外部 $fopen 路径 "{p}"')
        return (len(errors) == 0), errors

    def run_lint(self, sv_files: list[str], top_module: str) -> tuple[bool, str]:
        cmd = ['verilator', *self.contract.verilator_lint_flags(), '--top-module', top_module, *sv_files]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                env=sanitized_env(),
                timeout=self.contract.timeout_sec,
            )
            return (proc.returncode == 0), (proc.stderr or proc.stdout)[-1000:]
        except subprocess.TimeoutExpired:
            return False, f'Verilator lint 超时（>{self.contract.timeout_sec}s）'

    def run_yosys(
        self,
        sv_files: list[str],
        top_module: str,
        *,
        run_abc_ltp: bool = False,
    ) -> dict[str, Any]:
        read_cmd = self.contract.yosys_read_cmd(sv_files)
        if run_abc_ltp:
            ys_cmd = (
                f'{read_cmd}; hierarchy -check -top {top_module}; '
                f'proc; opt; check -assert; synth -top {top_module}; abc; ltp; stat'
            )
        else:
            ys_cmd = (
                f'{read_cmd}; hierarchy -check -top {top_module}; '
                f'proc; opt; check -assert; stat'
            )
        try:
            proc = subprocess.run(
                ['yosys', '-p', ys_cmd],
                capture_output=True,
                text=True,
                env=sanitized_env(),
                timeout=self.contract.timeout_sec,
            )
        except subprocess.TimeoutExpired:
            return {
                'ok': False,
                'failure_category': FailureCategory.TIMEOUT,
                'latches': None,
                'ltp_depth': None,
                'log': f'Yosys 综合超时（>{self.contract.timeout_sec}s）',
            }

        latches = collect.parse_yosys_latch_count(proc.stdout)
        ltp_match = _LTP_RE.search(proc.stdout)
        ltp_depth = int(ltp_match.group(1)) if ltp_match else None

        if proc.returncode != 0:
            return {
                'ok': False,
                'failure_category': FailureCategory.SYNTH_ERROR,
                'latches': latches,
                'ltp_depth': ltp_depth,
                'log': (proc.stderr or proc.stdout)[-800:],
            }
        if latches != 0:
            return {
                'ok': False,
                'failure_category': FailureCategory.SYNTH_LATCH,
                'latches': latches,
                'ltp_depth': ltp_depth,
                'log': f'Yosys 综合检测到 {latches} 个锁存器（要求 0-Latch）',
            }
        return {
            'ok': True,
            'failure_category': FailureCategory.PASS,
            'latches': 0,
            'ltp_depth': ltp_depth,
            'stdout': proc.stdout,
            'log': '',
        }

    def run_sim(
        self,
        sv_files: list[str],
        top_module: str,
        tb_code: str,
        *,
        sim: str = 'verilator',
        params: dict[str, int] | None = None,
        extra_args: list[str] | None = None,
        timeout_sec: int | None = None,
        collect_coverage: bool = False,
        rtl_dir: str | None = None,
    ) -> dict[str, Any]:
        """在随机匿名目录运行 cocotb 仿真（支持 Verilator / --x-initial unique / 覆盖率采集 / Icarus 4-state）。"""
        vov_cov_out = os.environ.get('CHIP_EVAL_VOV_COV_OUT', '').strip()
        if vov_cov_out and sim == 'verilator':
            collect_coverage = True
        timeout = timeout_sec if timeout_sec is not None else self.contract.timeout_sec
        abs_svs = [os.path.abspath(p) for p in sv_files]

        with make_anonymous_workdir() as tmp:
            tb_py = os.path.join(tmp, 'tb_eval.py')
            mk_path = os.path.join(tmp, 'Makefile')
            xml_path = os.path.join(tmp, 'results.xml')

            with open(tb_py, 'w', encoding='utf-8') as f:
                f.write(tb_code)

            mk_lines = [
                f'SIM = {sim}',
                'TOPLEVEL_LANG = verilog',
                f'TOPLEVEL = {top_module}',
                'MODULE = tb_eval',
                'VERILOG_SOURCES = ' + ' '.join(abs_svs),
            ]
            if sim == 'verilator':
                v_args: list[str] = []
                if self.contract.x_initial_unique:
                    v_args.extend(['--x-initial', 'unique', '--x-assign', 'unique'])
                if collect_coverage:
                    v_args.extend(['--coverage-line', '--coverage-toggle'])
                if params:
                    v_args.extend(f'-G{k}={v}' for k, v in params.items())
                if extra_args:
                    v_args.extend(extra_args)
                if v_args:
                    mk_lines.append('EXTRA_ARGS += ' + ' '.join(v_args))
            elif sim == 'icarus':
                i_args = ['-g2012']
                if params:
                    i_args.extend(f'-P{top_module}.{k}={v}' for k, v in params.items())
                if extra_args:
                    i_args.extend(extra_args)
                mk_lines.append('COMPILE_ARGS += ' + ' '.join(i_args))
            elif extra_args:
                mk_lines.append('EXTRA_ARGS += ' + ' '.join(extra_args))

            mk_lines.append('include $(shell cocotb-config --makefiles)/Makefile.sim')
            with open(mk_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(mk_lines) + '\n')

            env = sanitized_env(extra_pythonpath=f'{tmp}{os.pathsep}{_HARNESS_DIR}')
            try:
                proc = subprocess.run(
                    ['make', '-C', tmp, f'SIM_BUILD={tmp}/build', f'COCOTB_RESULTS_FILE={xml_path}'],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                return {
                    'ok': False,
                    'failure_category': FailureCategory.TIMEOUT,
                    'tests': 0,
                    'failures': 0,
                    'log': f'cocotb ({sim}) 仿真超时（>{timeout}s）',
                }

            full_output = proc.stdout + '\n' + proc.stderr
            log = full_output[-1200:]
            if not os.path.isfile(xml_path):
                return {
                    'ok': False,
                    'failure_category': FailureCategory.BUILD_ERROR,
                    'tests': 0,
                    'failures': 0,
                    'log': _extract_sim_failure_excerpt(full_output, []),
                }

            try:
                root = ET.parse(xml_path).getroot()
                tcs = list(root.iter('testcase'))
            except Exception as exc:
                return {
                    'ok': False,
                    'failure_category': FailureCategory.BUILD_ERROR,
                    'tests': 0,
                    'failures': 0,
                    'log': f'results.xml 解析失败: {exc}\n{log}',
                }

            if not tcs:
                return {
                    'ok': False,
                    'failure_category': FailureCategory.BUILD_ERROR,
                    'tests': 0,
                    'failures': 0,
                    'log': f'未执行任何 testcase\n{log}',
                }

            fail_msgs: list[str] = []
            for tc in tcs:
                for node in list(tc.findall('failure')) + list(tc.findall('error')):
                    fail_msgs.append((node.attrib.get('message', '') + ' ' + (node.text or '')).strip())

            if proc.returncode != 0 or fail_msgs:
                joined = ' | '.join(fail_msgs)
                cat = FailureCategory.FUNC_MISMATCH
                if '延迟窗口违例' in joined or 'latency' in joined.lower():
                    cat = FailureCategory.LATENCY_VIOLATION
                elif 'mid-reset' in joined.lower() or 'during reset' in joined.lower() or '复位' in joined:
                    cat = FailureCategory.RESET_DIRTY_STATE
                elif sim == 'icarus' and ('x' in joined.lower() or 'z' in joined.lower() or 'unresolvable' in joined.lower()):
                    cat = FailureCategory.XPROP_FAILURE
                return {
                    'ok': False,
                    'failure_category': cat,
                    'tests': len(tcs),
                    'failures': len(fail_msgs),
                    'log': _extract_sim_failure_excerpt(full_output, fail_msgs),
                }

            code_cov = None
            if collect_coverage and sim == 'verilator':
                cov_dat = os.path.join(tmp, 'coverage.dat')
                if not os.path.isfile(cov_dat):
                    cov_dat = os.path.join(tmp, 'build', 'coverage.dat')
                if os.path.isfile(cov_dat):
                    vov_rtl_dir = os.environ.get('CHIP_EVAL_VOV_RTL_DIR', '').strip()
                    target_dir = rtl_dir or (vov_rtl_dir or (os.path.dirname(abs_svs[0]) if abs_svs else None))
                    code_cov = parse_verilator_coverage_dat(cov_dat, rtl_dir=target_dir)
                    if vov_cov_out:
                        import json as _json
                        with open(vov_cov_out, 'w', encoding='utf-8') as _f:
                            _json.dump({'top_module': top_module, 'code_coverage': code_cov}, _f, ensure_ascii=False, indent=2)

            res_out: dict[str, Any] = {
                'ok': True,
                'failure_category': FailureCategory.PASS,
                'tests': len(tcs),
                'failures': 0,
                'log': '',
            }
            if code_cov is not None:
                res_out['code_coverage'] = code_cov
            return res_out

    def run_tool(
        self,
        cmd: list[str],
        *,
        cwd: str | None = None,
        timeout_sec: int | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """统一沙箱化 EDA 命令执行入口（清洗环境变量 + 硬超时 + 标准化返回）。"""
        timeout = timeout_sec if timeout_sec is not None else self.contract.timeout_sec
        env = sanitized_env()
        if extra_env:
            env.update(extra_env)
        try:
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                env=env,
                timeout=timeout,
            )
            return {
                'ok': proc.returncode == 0,
                'rc': proc.returncode,
                'stdout': proc.stdout,
                'stderr': proc.stderr,
                'timed_out': False,
                'log': (proc.stdout + '\n' + proc.stderr)[-1500:],
            }
        except subprocess.TimeoutExpired as exc:
            so = exc.stdout.decode('utf-8', errors='replace') if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or '')
            se = exc.stderr.decode('utf-8', errors='replace') if isinstance(exc.stderr, (bytes, bytearray)) else (exc.stderr or '')
            out = so + '\n' + se
            return {
                'ok': False,
                'rc': 124,
                'stdout': so,
                'stderr': se,
                'timed_out': True,
                'log': f'命令超时（>{timeout}s）: {" ".join(cmd[:4])}\n{out[-800:]}',
            }

    def run_yosys_script(
        self,
        script_text: str,
        *,
        cwd: str | None = None,
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        """统一沙箱化 Yosys 脚本执行器，自动解析 latch 数与 LTP 组合逻辑深度。"""
        res = self.run_tool(['yosys', '-p', script_text], cwd=cwd, timeout_sec=timeout_sec)
        latches = collect.parse_yosys_latch_count(res['stdout']) if not res['timed_out'] else None
        ltp_match = _LTP_RE.search(res['stdout'])
        ltp_depth = int(ltp_match.group(1)) if ltp_match else None
        res['latches'] = latches
        res['ltp_depth'] = ltp_depth
        return res

    def run_icarus_tb(
        self,
        sv_files: list[str],
        tb_sv: str,
        *,
        top_tb: str | None = None,
        defines: list[str] | None = None,
        plusargs: list[str] | None = None,
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        """统一 4-state Icarus Verilog (`iverilog -g2012` + `vvp`) 匿名沙箱执行器。"""
        timeout = timeout_sec if timeout_sec is not None else self.contract.timeout_sec
        abs_svs = [os.path.abspath(p) for p in sv_files]
        with make_anonymous_workdir() as tmp:
            tb_path = os.path.join(tmp, 'tb_icarus.sv')
            vvp_out = os.path.join(tmp, 'sim.vvp')
            with open(tb_path, 'w', encoding='utf-8') as f:
                f.write(tb_sv)
            icmd = ['iverilog', '-g2012', '-o', vvp_out]
            if top_tb:
                icmd.extend(['-s', top_tb])
            for d in (defines or []):
                icmd.append(f'-D{d}')
            icmd.extend(abs_svs)
            icmd.append(tb_path)
            c_res = self.run_tool(icmd, cwd=tmp, timeout_sec=timeout)
            if not c_res['ok']:
                return {
                    'ok': False,
                    'stage': 'compile',
                    'rc': c_res['rc'],
                    'stdout': c_res['stdout'],
                    'stderr': c_res['stderr'],
                    'timed_out': c_res['timed_out'],
                    'failure_category': FailureCategory.TIMEOUT if c_res['timed_out'] else FailureCategory.BUILD_ERROR,
                    'log': c_res['log'],
                }
            vcmd = ['vvp', vvp_out, *(plusargs or [])]
            r_res = self.run_tool(vcmd, cwd=tmp, timeout_sec=timeout)
            r_res['stage'] = 'run'
            if r_res['timed_out']:
                r_res['failure_category'] = FailureCategory.TIMEOUT
            elif not r_res['ok']:
                low = (r_res['stdout'] + r_res['stderr']).lower()
                r_res['failure_category'] = (
                    FailureCategory.XPROP_FAILURE
                    if ('xprop' in low or 'x/z' in low or 'unknown' in low)
                    else FailureCategory.FUNC_MISMATCH
                )
            else:
                r_res['failure_category'] = FailureCategory.PASS
            return r_res

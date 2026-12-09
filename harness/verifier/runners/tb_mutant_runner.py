"""TbMutantRunner：面向黑盒验证平台题（Track D）的匿名隔离与 JUnit XML 故障注入检出判定执行器。"""

from __future__ import annotations

import os
import subprocess
import xml.etree.ElementTree as ET
from typing import Any

from ..contracts import (
    FailureCategory,
    check_submission_tree_safety,
    make_anonymous_workdir,
    sanitized_env,
)
from ..cdv.coverage import parse_verilator_coverage_dat
from ..scoreboard import Scoreboard


FRAMEWORK_ERROR_MARKERS = (
    'ModuleNotFoundError',
    'ImportError',
    'SyntaxError',
    'AttributeError',
    'Contains no object named',
    'NameError',
    'TypeError',
)


def classify_junit_xml(xml_path: str, log_text: str, exit_code: int, timed_out: bool) -> dict[str, Any]:
    """严格区分 SURVIVED / KILLED / ERROR / BUILD_FAIL（白盒探测失败等框架错误永不算检出）。"""
    if timed_out:
        return {'status': 'ERROR', 'tests': 0, 'failures': 0, 'errors': 1, 'detail': 'simulation timed out'}
    if '%Error' in log_text and not os.path.isfile(xml_path):
        return {'status': 'BUILD_FAIL', 'tests': 0, 'failures': 0, 'errors': 0, 'detail': 'verilator build error'}
    if not os.path.isfile(xml_path):
        return {'status': 'BUILD_FAIL', 'tests': 0, 'failures': 0, 'errors': 0, 'detail': 'missing results.xml'}
    try:
        root = ET.parse(xml_path).getroot()
    except Exception as exc:
        return {'status': 'BUILD_FAIL', 'tests': 0, 'failures': 0, 'errors': 0, 'detail': f'invalid xml: {exc}'}

    testcases = list(root.iter('testcase'))
    if not testcases:
        return {'status': 'ERROR', 'tests': 0, 'failures': 0, 'errors': 1, 'detail': 'zero testcases executed'}

    failures = 0
    errors = 0
    for tc in testcases:
        errors += len(list(tc.findall('error')))
        for fl in tc.findall('failure'):
            msg = (fl.attrib.get('message', '') + ' ' + (fl.text or ''))
            if any(m in msg for m in FRAMEWORK_ERROR_MARKERS):
                errors += 1
            else:
                failures += 1

    if errors > 0:
        return {
            'status': 'ERROR',
            'tests': len(testcases),
            'failures': failures,
            'errors': errors,
            'detail': 'framework/whitebox/runtime error (not counted as kill)',
        }
    if failures > 0:
        return {
            'status': 'KILLED',
            'tests': len(testcases),
            'failures': failures,
            'errors': 0,
            'detail': 'assertion failure killed mutant',
        }
    if exit_code != 0:
        return {
            'status': 'ERROR',
            'tests': len(testcases),
            'failures': 0,
            'errors': 1,
            'detail': f'non-zero rc={exit_code} without testcase failure',
        }
    return {'status': 'SURVIVED', 'tests': len(testcases), 'failures': 0, 'errors': 0, 'detail': 'all tests passed'}


class TbMutantRunner:
    """匿名随机目录 + 清洗环境 + JUnit XML 检出判定执行器。"""

    def __init__(self, timeout_sec: int = 90, sim: str = 'verilator') -> None:
        self.timeout_sec = timeout_sec
        self.sim = sim

    def run_single_dut(
        self,
        tb_dir: str,
        tb_module: str,
        top_module: str,
        dut_filename: str,
        dut_sv_text: str,
        *,
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        timeout = timeout_sec if timeout_sec is not None else self.timeout_sec
        with make_anonymous_workdir() as tmp:
            sv_path = os.path.join(tmp, dut_filename)
            xml_path = os.path.join(tmp, 'results.xml')
            mk_path = os.path.join(tmp, 'Makefile')
            with open(sv_path, 'w', encoding='utf-8') as f:
                f.write(dut_sv_text)
            with open(mk_path, 'w', encoding='utf-8') as f:
                f.write(
                    f'SIM = {self.sim}\n'
                    'TOPLEVEL_LANG = verilog\n'
                    f'TOPLEVEL = {top_module}\n'
                    f'MODULE = {tb_module}\n'
                    f'VERILOG_SOURCES = {sv_path}\n'
                    'include $(shell cocotb-config --makefiles)/Makefile.sim\n'
                )
            env = sanitized_env(extra_pythonpath=os.path.abspath(tb_dir))
            timed_out = False
            try:
                proc = subprocess.run(
                    ['make', '-C', tmp, f'SIM_BUILD={tmp}/build', f'COCOTB_RESULTS_FILE={xml_path}'],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=timeout,
                )
                rc = proc.returncode
                log = proc.stdout + '\n' + proc.stderr
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                rc = 124
                so = exc.stdout.decode('utf-8', errors='replace') if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or '')
                se = exc.stderr.decode('utf-8', errors='replace') if isinstance(exc.stderr, (bytes, bytearray)) else (exc.stderr or '')
                log = so + '\n' + se

            res = classify_junit_xml(xml_path, log, rc, timed_out)
            if res['status'] in ('BUILD_FAIL', 'ERROR'):
                res['log_tail'] = log[-600:]
            return res

    def grade_tb_task(
        self,
        *,
        task_id: str,
        sub_dir: str,
        tb_file: str,
        tb_module: str,
        top_module: str,
        dut_filename: str,
        clean_dut_sv: str,
        mutants: dict[str, str],
        ref_clean_sim_sec: float | None = None,
        ref_tb_sloc: int | None = None,
    ) -> dict[str, Any]:
        import time
        from ..scoreboard import compute_ref_anchored_ppa_score
        sb = Scoreboard(task_id)
        tree_errs = check_submission_tree_safety(sub_dir)
        if tree_errs:
            return sb.fail_early(FailureCategory.POLICY_VIOLATION, '; '.join(tree_errs), 'G2-0_submission_safety')
        tb_path = os.path.join(sub_dir, tb_file)
        if not os.path.isfile(tb_path):
            return sb.fail_early(FailureCategory.MISSING_FILE, f'缺少 {tb_file}', 'G2-0_file_present')

        t0_sim = time.monotonic()
        clean_res = self.run_single_dut(sub_dir, tb_module, top_module, dut_filename, clean_dut_sv)
        clean_sim_sec = round(max(0.05, time.monotonic() - t0_sim), 3)
        sb.record(
            'G2-1_clean_sanity_pass',
            clean_res['status'] == 'SURVIVED',
            error_msg=f'G2-1 clean DUT 失败: {clean_res}',
            failure_category=(
                FailureCategory.BUILD_ERROR
                if clean_res['status'] == 'BUILD_FAIL'
                else FailureCategory.FUNC_MISMATCH
            ),
            detail=clean_res,
        )

        killed = 0
        mut_details: dict[str, Any] = {}
        for mname, msv in mutants.items():
            mres = self.run_single_dut(sub_dir, tb_module, top_module, dut_filename, msv)
            mut_details[mname] = mres
            if mres['status'] == 'KILLED':
                killed += 1
            else:
                sb.errors.append(f'G2-2/{mname} 未检出 (status={mres["status"]}): {mres.get("detail")}')

        sb.record(
            f'G2-2_mutants_{len(mutants)}_of_{len(mutants)}_killed',
            killed == len(mutants),
            failure_category=FailureCategory.MUTANT_ESCAPED,
            detail=mut_details,
        )
        tb_raw = open(tb_path, encoding='utf-8', errors='replace').read()
        tb_sloc = sum(1 for ln in tb_raw.splitlines() if ln.strip() and not ln.lstrip().startswith('#'))
        sb.set_metric('killed', killed)
        sb.set_metric('total_mutants', len(mutants))
        sb.set_metric('clean_sim_sec', clean_sim_sec)
        sb.set_metric('tb_sloc', tb_sloc)
        if ref_clean_sim_sec is not None or ref_tb_sloc is not None:
            eff_score = compute_ref_anchored_ppa_score(
                latency_cycles=clean_sim_sec if ref_clean_sim_sec is not None else None,
                ref_latency_cycles=ref_clean_sim_sec,
                resource_val=float(tb_sloc) if ref_tb_sloc is not None else None,
                ref_resource_val=float(ref_tb_sloc) if ref_tb_sloc is not None else None,
            )
            return sb.finalize(ppa_score=eff_score)
        return sb.finalize()

    def run_tb_with_coverage(
        self,
        tb_dir: str,
        tb_module: str,
        top_module: str,
        dut_files: dict[str, str],
        *,
        extra_verilator_args: list[str] | None = None,
        extra_env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        """在匿名沙箱中运行候选 cocotb 验证平台并采集 Verilator Line/Toggle 覆盖率。"""
        timeout = timeout_sec if timeout_sec is not None else self.timeout_sec
        with make_anonymous_workdir() as tmp:
            rtl_dir = os.path.join(tmp, 'rtl')
            os.makedirs(rtl_dir, exist_ok=True)
            sv_paths: list[str] = []
            for fname, src in dut_files.items():
                fp = os.path.join(rtl_dir, fname)
                os.makedirs(os.path.dirname(fp), exist_ok=True)
                with open(fp, 'w', encoding='utf-8') as f:
                    f.write(src)
                sv_paths.append(fp)

            xml_path = os.path.join(tmp, 'results.xml')
            mk_path = os.path.join(tmp, 'Makefile')
            v_args = ['--coverage-line', '--coverage-toggle', *(extra_verilator_args or [])]
            with open(mk_path, 'w', encoding='utf-8') as f:
                f.write(
                    f'SIM = {self.sim}\n'
                    'TOPLEVEL_LANG = verilog\n'
                    f'TOPLEVEL = {top_module}\n'
                    f'MODULE = {tb_module}\n'
                    'VERILOG_SOURCES = ' + ' '.join(sv_paths) + '\n'
                    'EXTRA_ARGS += ' + ' '.join(v_args) + '\n'
                    'include $(shell cocotb-config --makefiles)/Makefile.sim\n'
                )
            harness_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            env = sanitized_env(extra_pythonpath=f'{os.path.abspath(tb_dir)}{os.pathsep}{harness_dir}')
            if extra_env:
                env.update(extra_env)

            timed_out = False
            try:
                proc = subprocess.run(
                    ['make', '-C', tmp, f'SIM_BUILD={tmp}/build', f'COCOTB_RESULTS_FILE={xml_path}'],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=timeout,
                )
                rc = proc.returncode
                log = proc.stdout + '\n' + proc.stderr
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                rc = 124
                so = exc.stdout.decode('utf-8', errors='replace') if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or '')
                se = exc.stderr.decode('utf-8', errors='replace') if isinstance(exc.stderr, (bytes, bytearray)) else (exc.stderr or '')
                log = so + '\n' + se

            res = classify_junit_xml(xml_path, log, rc, timed_out)
            cov_dat = os.path.join(tmp, 'coverage.dat')
            if not os.path.isfile(cov_dat):
                cov_dat = os.path.join(tmp, 'build', 'coverage.dat')
            res['code_coverage'] = parse_verilator_coverage_dat(cov_dat, rtl_dir=rtl_dir)
            if res['status'] in ('BUILD_FAIL', 'ERROR'):
                res['log_tail'] = log[-800:]
            else:
                res['log_tail'] = log[-400:]
            return res

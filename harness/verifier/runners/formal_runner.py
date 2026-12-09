"""FormalRunner：可插拔的 SymbiYosys 形式化验证执行器。

关键设计：
1. 拆为可自由组合的独立阶段：`check_static_policy` / `run_sby` / `run_dut_witness_cover` / `run_mutants`；
2. 组合 DPV 支持 `forbid_assume=True` 硬禁 `assume`；
3. 时序 FPV 防过度 `assume` 采用 **被测模块（DUT）侧直接注入 cover 证人**：
   证人写在 `dut_sv` 模块自身的 `endmodule` 之前（`ifdef FORMAL），直接观测真实 DUT 端口
   （如 `m_tvalid && !m_tready`），**完全不依赖候选代码里的任何实例名或内部信号名**（不要求叫 `u_dut`）！
4. 故障注入检出判定严格要求日志输出 `DONE (FAIL`，不把超时或工具错误误算为检出。
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Any

from ..contracts import (
    FailureCategory,
    check_submission_tree_safety,
    make_anonymous_workdir,
    sanitized_env,
)
from ..scoreboard import Scoreboard, compute_ref_anchored_ppa_score

_BLOCK_COMMENT_RE = re.compile(r'/\*.*?\*/', re.S)
_LINE_COMMENT_RE = re.compile(r'//[^\n]*')
_ASSUME_RE = re.compile(r'\bassume\b')
_COVER_STMT_RE = re.compile(r'\bcover\s*(?:\(|property\b)')
_ENDMODULE_RE = re.compile(r'\bendmodule\b')


def strip_sv_comments(text: str) -> str:
    text = _BLOCK_COMMENT_RE.sub(' ', text)
    text = _LINE_COMMENT_RE.sub(' ', text)
    return text


def _raw_clause_tokens(clean_sv: str) -> int:
    return (
        clean_sv.count(';')
        + clean_sv.count('&&')
        + clean_sv.count('||')
        + clean_sv.count('?')
        + len(re.findall(r'\b(?:if|else|case|endproperty|endmodule)\b', clean_sv))
    )


def count_sv_clauses(prop_src: str) -> int:
    """统计 SystemVerilog 形式化属性语法子句数（自动按调用次数展开 `define 宏防折叠刷分）。"""
    clean = strip_sv_comments(prop_src)
    # 合并 `define 的反斜杠续行
    folded = re.sub(r'\\\r?\n', ' ', clean)
    macros: list[tuple[str, str]] = []
    kept_lines: list[str] = []
    for ln in folded.splitlines():
        m = re.match(r'^\s*`define\s+([A-Za-z_]\w*)(?:\([^)]*\))?(.*)$', ln)
        if m:
            macros.append((m.group(1), m.group(2) or ''))
        else:
            kept_lines.append(ln)
    rest = '\n'.join(kept_lines)
    total = _raw_clause_tokens(rest)
    for name, body in macros:
        uses = len(re.findall(rf'`{re.escape(name)}\b', rest))
        body_cost = max(1, _raw_clause_tokens(body))
        total += max(1, uses) * body_cost + 1
    return max(1, total)


def inject_block_before_endmodule(sv_src: str, block: str) -> str:
    """在指定 SystemVerilog 模块的最后一个 endmodule 之前插入代码段。"""
    matches = list(_ENDMODULE_RE.finditer(sv_src))
    if not matches:
        return sv_src + '\n' + block + '\n'
    last = matches[-1]
    return sv_src[:last.start()] + '\n' + block + '\n' + sv_src[last.start():]


class FormalRunner:
    """SymbiYosys 形式化验证执行器（支持组合阶段调用或一键标准流水线）。"""

    def __init__(self, engine: str = 'smtbmc bitwuzla', timeout_sec: int = 60) -> None:
        self.engine = engine
        self.timeout_sec = timeout_sec

    def check_static_policy(
        self,
        prop_src: str,
        dut_module: str,
        *,
        forbid_assume: bool = False,
        require_cover: bool = True,
    ) -> tuple[bool, str, str]:
        clean = strip_sv_comments(prop_src)
        if re.search(rf'\bmodule\s+{re.escape(dut_module)}\b', clean):
            return (
                False,
                FailureCategory.POLICY_VIOLATION,
                f'安全违例：属性文件不得重定义被测模块 {dut_module}',
            )
        if forbid_assume and _ASSUME_RE.search(clean):
            return (
                False,
                FailureCategory.POLICY_VIOLATION,
                '安全违例：组合数据通路 DPV 严禁使用 assume 语句（必须覆盖全输入空间）',
            )
        if require_cover and not _COVER_STMT_RE.search(clean):
            return (
                False,
                FailureCategory.VACUOUS_FORMAL,
                '防虚假通过失败：缺少有效的 cover(...) 或 cover property 语句',
            )
        return True, FailureCategory.PASS, ''

    def run_sby(
        self,
        tmp: str,
        run_tag: str,
        *,
        mode: str,
        depth: int,
        dut_sv: str,
        prop_sv: str,
        top_module: str,
    ) -> dict[str, Any]:
        dut_base = os.path.basename(dut_sv)
        prop_base = os.path.basename(prop_sv)
        sby_text = (
            f'[tasks]\n{mode}\n\n'
            f'[options]\nmode {mode}\ndepth {depth}\n\n'
            f'[engines]\n{self.engine}\n\n'
            f'[script]\nread -formal {dut_base} {prop_base}\n'
            f'prep -top {top_module}\n\n'
            f'[files]\n{dut_sv}\n{prop_sv}\n'
        )
        sby_path = os.path.join(tmp, f'{run_tag}_{mode}.sby')
        with open(sby_path, 'w', encoding='utf-8') as f:
            f.write(sby_text)

        try:
            proc = subprocess.run(
                ['sby', '-f', sby_path],
                cwd=tmp,
                capture_output=True,
                text=True,
                env=sanitized_env(),
                timeout=self.timeout_sec,
            )
            out = proc.stdout + '\n' + proc.stderr
            if proc.returncode == 0 and 'DONE (PASS' in proc.stdout:
                status = 'PASS'
            elif 'DONE (FAIL' in proc.stdout:
                status = 'FAIL'
            else:
                status = 'ERROR'
            return {'status': status, 'rc': proc.returncode, 'tail': out[-600:]}
        except subprocess.TimeoutExpired:
            return {'status': 'TIMEOUT', 'rc': 124, 'tail': f'sby 超时（>{self.timeout_sec}s）'}

    def run_dut_witness_cover(
        self,
        tmp: str,
        *,
        dut_sv_path: str,
        prop_sv_path: str,
        top_module: str,
        dut_witness_block: str,
        depth: int,
    ) -> dict[str, Any]:
        """在被测模块（DUT）源码自身内部注入 `ifdef FORMAL cover 证人，零实例名依赖。"""
        dut_src = open(dut_sv_path, encoding='utf-8').read()
        wrapped = (
            '\n`ifdef FORMAL\n'
            + dut_witness_block.strip()
            + '\n`endif\n'
        )
        dut_with_witness = os.path.join(tmp, os.path.basename(dut_sv_path))
        with open(dut_with_witness, 'w', encoding='utf-8') as f:
            f.write(inject_block_before_endmodule(dut_src, wrapped))
        return self.run_sby(
            tmp,
            'witness',
            mode='cover',
            depth=depth,
            dut_sv=dut_with_witness,
            prop_sv=prop_sv_path,
            top_module=top_module,
        )

    def grade_sby_task(
        self,
        *,
        task_id: str,
        sub_dir: str,
        prop_filename: str,
        dut_sv_path: str,
        dut_module: str,
        top_module: str,
        mutants: dict[str, tuple[str, str]],
        mode: str = 'prove',
        depth: int = 1,
        cover_depth: int | None = None,
        forbid_assume: bool = False,
        dut_witness_block: str | None = None,
        ref_prove_sec: float | None = None,
        ref_prop_sloc: int | None = None,
    ) -> dict[str, Any]:
        """标准 SymbiYosys 评分流水线（由上述独立阶段组合而成）。"""
        sb = Scoreboard(task_id)
        tree_errs = check_submission_tree_safety(sub_dir)
        if tree_errs:
            return sb.fail_early(FailureCategory.POLICY_VIOLATION, '; '.join(tree_errs), 'G3-0_submission_safety')
        prop_sv = os.path.join(sub_dir, prop_filename)
        if not os.path.isfile(prop_sv):
            return sb.fail_early(FailureCategory.MISSING_FILE, f'缺少 {prop_filename}', 'G3-0_file_present')

        prop_src = open(prop_sv, encoding='utf-8', errors='replace').read()
        pol_ok, pol_cat, pol_err = self.check_static_policy(
            prop_src, dut_module, forbid_assume=forbid_assume, require_cover=True
        )
        if not pol_ok:
            return sb.fail_early(pol_cat, pol_err, 'G3-0_static_policy')

        clean_dut_src = open(dut_sv_path, encoding='utf-8').read()
        dut_base = os.path.basename(dut_sv_path)
        c_depth = cover_depth if cover_depth is not None else depth

        killed = 0
        t0_prove = time.monotonic()
        with make_anonymous_workdir() as tmp:
            r_prove = self.run_sby(
                tmp, 'r0', mode=mode, depth=depth,
                dut_sv=dut_sv_path, prop_sv=prop_sv, top_module=top_module,
            )
            prove_sec = round(max(0.05, time.monotonic() - t0_prove), 3)
            sb.record(
                'G3-1_clean_prove',
                r_prove['status'] == 'PASS',
                error_msg=f"Clean {mode} 失败 ({r_prove['status']}): {r_prove['tail']}",
                failure_category=(
                    FailureCategory.TIMEOUT if r_prove['status'] == 'TIMEOUT' else FailureCategory.FUNC_MISMATCH
                ),
            )

            r_cover = self.run_sby(
                tmp, 'r1', mode='cover', depth=c_depth,
                dut_sv=dut_sv_path, prop_sv=prop_sv, top_module=top_module,
            )
            sb.record(
                'G3-2_clean_cover',
                r_cover['status'] == 'PASS',
                error_msg=f"Clean cover 不可达 ({r_cover['status']}): {r_cover['tail']}",
                failure_category=FailureCategory.VACUOUS_FORMAL,
            )

            if dut_witness_block:
                r_wit = self.run_dut_witness_cover(
                    tmp,
                    dut_sv_path=dut_sv_path,
                    prop_sv_path=prop_sv,
                    top_module=top_module,
                    dut_witness_block=dut_witness_block,
                    depth=c_depth,
                )
                sb.record(
                    'G3-2b_dut_witness_cover',
                    r_wit['status'] == 'PASS',
                    error_msg=(
                        f"被测模块侧强制 cover 证人不可达 ({r_wit['status']})，"
                        f"疑似过度 assume 封锁了合法协议场景: {r_wit['tail']}"
                    ),
                    failure_category=FailureCategory.VACUOUS_FORMAL,
                )

            for idx, (mname, (old, new)) in enumerate(mutants.items()):
                if clean_dut_src.count(old) != 1:
                    return sb.fail_early(
                        FailureCategory.GRADER_ERROR,
                        f'故障注入模板失效: {mname} (count={clean_dut_src.count(old)})',
                    )
                msv = os.path.join(tmp, dut_base)
                with open(msv, 'w', encoding='utf-8') as f:
                    f.write(clean_dut_src.replace(old, new))
                r_mut = self.run_sby(
                    tmp, f'm{idx}', mode=mode, depth=depth,
                    dut_sv=msv, prop_sv=prop_sv, top_module=top_module,
                )
                caught = (r_mut['status'] == 'FAIL')
                if caught:
                    killed += 1
                sb.record(
                    f'G3-3_kill_{mname}',
                    caught,
                    error_msg=f"故障注入设计 {mname} 逃逸形式化证明（预期 DONE (FAIL)，实测 {r_mut['status']}）",
                    failure_category=(
                        FailureCategory.TIMEOUT if r_mut['status'] == 'TIMEOUT' else FailureCategory.MUTANT_ESCAPED
                    ),
                )

        clean_no_cmt = strip_sv_comments(prop_src)
        prop_sloc = sum(1 for ln in clean_no_cmt.splitlines() if ln.strip())
        assume_cnt = len(_ASSUME_RE.findall(clean_no_cmt))
        sb.set_metric('mutants_killed', f'{killed}/{len(mutants)}')
        sb.set_metric('prove_wall_sec', prove_sec)
        sb.set_metric('prop_sloc', prop_sloc)
        sb.set_metric('assume_count', assume_cnt)
        if ref_prove_sec is not None or ref_prop_sloc is not None:
            eff_score = compute_ref_anchored_ppa_score(
                latency_cycles=prove_sec if ref_prove_sec is not None else None,
                ref_latency_cycles=ref_prove_sec,
                resource_val=float(prop_sloc) if ref_prop_sloc is not None else None,
                ref_resource_val=float(ref_prop_sloc) if ref_prop_sloc is not None else None,
            )
            return sb.finalize(ppa_score=eff_score)
        return sb.finalize()

    def run_sby_config(
        self,
        sby_text: str,
        files_map: dict[str, str] | None = None,
        *,
        cwd: str | None = None,
        sby_name: str = 'run.sby',
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        """统一沙箱化自定义 SymbiYosys (`.sby`) 配置执行器（支持任意多文件/任务配置）。"""
        timeout = timeout_sec if timeout_sec is not None else self.timeout_sec

        def _exec(work: str) -> dict[str, Any]:
            for rel, content in (files_map or {}).items():
                dst = os.path.join(work, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, 'w', encoding='utf-8') as f:
                    f.write(content)
            sby_path = os.path.join(work, sby_name)
            with open(sby_path, 'w', encoding='utf-8') as f:
                f.write(sby_text)
            try:
                proc = subprocess.run(
                    ['sby', '-f', sby_name],
                    cwd=work,
                    capture_output=True,
                    text=True,
                    env=sanitized_env(),
                    timeout=timeout,
                )
                out = proc.stdout + '\n' + proc.stderr
                if proc.returncode == 0 and 'DONE (PASS' in proc.stdout:
                    status = 'PASS'
                elif 'DONE (FAIL' in proc.stdout:
                    status = 'FAIL'
                else:
                    status = 'ERROR'
                return {
                    'ok': status == 'PASS',
                    'status': status,
                    'rc': proc.returncode,
                    'stdout': proc.stdout,
                    'stderr': proc.stderr,
                    'tail': out[-1000:],
                }
            except subprocess.TimeoutExpired as exc:
                so = exc.stdout.decode('utf-8', errors='replace') if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or '')
                se = exc.stderr.decode('utf-8', errors='replace') if isinstance(exc.stderr, (bytes, bytearray)) else (exc.stderr or '')
                out = so + '\n' + se
                return {
                    'ok': False,
                    'status': 'TIMEOUT',
                    'rc': 124,
                    'stdout': so,
                    'stderr': se,
                    'tail': f'sby 超时（>{timeout}s）\n{out[-600:]}',
                }

        if cwd is not None:
            return _exec(cwd)
        with make_anonymous_workdir() as tmp:
            return _exec(tmp)

    def run_eqy_config(
        self,
        eqy_text: str,
        files_map: dict[str, str] | None = None,
        *,
        cwd: str | None = None,
        eqy_name: str = 'lec.eqy',
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        """统一沙箱化 EQY 逻辑等价性检查执行器。"""
        timeout = timeout_sec if timeout_sec is not None else self.timeout_sec

        def _exec(work: str) -> dict[str, Any]:
            for rel, content in (files_map or {}).items():
                dst = os.path.join(work, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, 'w', encoding='utf-8') as f:
                    f.write(content)
            eqy_path = os.path.join(work, eqy_name)
            with open(eqy_path, 'w', encoding='utf-8') as f:
                f.write(eqy_text)
            try:
                proc = subprocess.run(
                    ['eqy', '-f', eqy_name],
                    cwd=work,
                    capture_output=True,
                    text=True,
                    env=sanitized_env(),
                    timeout=timeout,
                )
                out = proc.stdout + '\n' + proc.stderr
                if proc.returncode == 0 and ('PASS' in proc.stdout or 'Successfully proved' in out):
                    status = 'PASS'
                elif proc.returncode != 0 and ('FAIL' in out or 'Failed' in out):
                    status = 'FAIL'
                else:
                    status = 'PASS' if proc.returncode == 0 else 'ERROR'
                return {
                    'ok': proc.returncode == 0,
                    'status': status,
                    'rc': proc.returncode,
                    'stdout': proc.stdout,
                    'stderr': proc.stderr,
                    'tail': out[-1000:],
                }
            except subprocess.TimeoutExpired as exc:
                so = exc.stdout.decode('utf-8', errors='replace') if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or '')
                se = exc.stderr.decode('utf-8', errors='replace') if isinstance(exc.stderr, (bytes, bytearray)) else (exc.stderr or '')
                out = so + '\n' + se
                return {
                    'ok': False,
                    'status': 'TIMEOUT',
                    'rc': 124,
                    'stdout': so,
                    'stderr': se,
                    'tail': f'eqy 超时（>{timeout}s）\n{out[-600:]}',
                }

        if cwd is not None:
            return _exec(cwd)
        with make_anonymous_workdir() as tmp:
            return _exec(tmp)

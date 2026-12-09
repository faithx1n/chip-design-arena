"""PythonRunner：面向 Python 算法/架构建模题的子进程隔离与硬超时执行器。"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
from typing import Any

from ..contracts import (
    FailureCategory,
    check_submission_tree_safety,
    make_anonymous_workdir,
    sanitized_env,
)


_WRAPPER_CODE = r"""
import importlib.util
import json
import os
import sys
import traceback

def _eval_main():
    nonce = os.environ.pop('EVAL_NONCE')
    res_path = os.environ.pop('EVAL_RES_PATH')
    harness_path = os.environ.pop('EVAL_HARNESS_PATH')
    payload_path = os.environ.pop('EVAL_PAYLOAD_PATH')
    sub_dir = os.environ.pop('EVAL_SUB_DIR')
    mod_file = os.environ.pop('EVAL_MOD_FILE')
    mod_name = os.environ.pop('EVAL_MOD_NAME')

    with open(payload_path, encoding='utf-8') as f:
        payload = json.load(f)
    with open(harness_path, encoding='utf-8') as f:
        harness_src = f.read()

    sys.path = [p for p in sys.path if 'private' not in p.replace('\\', '/').split('/')]
    if sub_dir not in sys.path:
        sys.path.insert(0, sub_dir)

    out = {'nonce': nonce, 'ok': False, 'failure_category': 'build_error', 'error': '', 'data': None}
    try:
        target = os.path.join(sub_dir, mod_file)
        spec = importlib.util.spec_from_file_location(mod_name, target)
        if spec is None or spec.loader is None:
            raise ImportError(f'无法创建模块 spec: {target}')
        cand_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cand_mod)
    except Exception as exc:
        out['failure_category'] = 'build_error'
        out['error'] = f'候选模块加载失败: {exc}\n{traceback.format_exc()[-800:]}'
        with open(res_path, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False)
        return

    try:
        ns = {'__name__': '_eval_harness'}
        exec(compile(harness_src, '<eval_harness>', 'exec'), ns)
        fn = ns.get('evaluate')
        if not callable(fn):
            raise RuntimeError('eval_code 必须定义 evaluate(mod, payload) -> dict')
        data = fn(cand_mod, payload)
        out['ok'] = True
        out['failure_category'] = 'pass'
        out['data'] = data
    except Exception as exc:
        out['failure_category'] = 'func_mismatch'
        out['error'] = f'执行评测逻辑异常: {exc}\n{traceback.format_exc()[-1000:]}'

    with open(res_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)

if __name__ == '__main__':
    _eval_main()
"""


class PythonRunner:
    """独立子进程隔离执行候选 Python 提交模块（配合 --container 可升级为容器级强隔离）。"""

    def __init__(self, timeout_sec: int = 30) -> None:
        self.timeout_sec = timeout_sec

    def run_module_eval(
        self,
        sub_dir: str,
        module_file: str,
        eval_code: str,
        *,
        payload: dict[str, Any] | None = None,
        module_name: str = 'candidate_mod',
        timeout_sec: int | None = None,
    ) -> dict[str, Any]:
        tree_errs = check_submission_tree_safety(sub_dir)
        if tree_errs:
            return {
                'ok': False,
                'failure_category': FailureCategory.POLICY_VIOLATION,
                'error': '; '.join(tree_errs),
                'data': None,
            }
        target = os.path.join(sub_dir, module_file)
        if not os.path.isfile(target):
            return {
                'ok': False,
                'failure_category': FailureCategory.MISSING_FILE,
                'error': f'缺少提交文件: {module_file}',
                'data': None,
            }

        timeout = timeout_sec if timeout_sec is not None else self.timeout_sec
        nonce = secrets.token_hex(16)

        with make_anonymous_workdir() as ctrl_dir, make_anonymous_workdir() as work_dir:
            wrapper_py = os.path.join(ctrl_dir, 'w.py')
            harness_py = os.path.join(ctrl_dir, 'h.py')
            payload_json = os.path.join(ctrl_dir, 'p.json')
            res_json = os.path.join(ctrl_dir, 'r.json')

            with open(wrapper_py, 'w', encoding='utf-8') as f:
                f.write(_WRAPPER_CODE)
            with open(harness_py, 'w', encoding='utf-8') as f:
                f.write(eval_code)
            with open(payload_json, 'w', encoding='utf-8') as f:
                json.dump(payload or {}, f, ensure_ascii=False)

            env = sanitized_env()
            env['EVAL_NONCE'] = nonce
            env['EVAL_RES_PATH'] = res_json
            env['EVAL_HARNESS_PATH'] = harness_py
            env['EVAL_PAYLOAD_PATH'] = payload_json
            env['EVAL_SUB_DIR'] = os.path.abspath(sub_dir)
            env['EVAL_MOD_FILE'] = module_file
            env['EVAL_MOD_NAME'] = module_name

            try:
                proc = subprocess.run(
                    [sys.executable, '-I', wrapper_py],
                    cwd=work_dir,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                return {
                    'ok': False,
                    'failure_category': FailureCategory.TIMEOUT,
                    'error': f'候选 Python 代码执行超时（>{timeout}s），疑似死循环或复杂度过高',
                    'data': None,
                }

            if not os.path.isfile(res_json):
                return {
                    'ok': False,
                    'failure_category': FailureCategory.BUILD_ERROR,
                    'error': f'子进程异常退出 rc={proc.returncode}。stderr: {(proc.stderr or proc.stdout)[-800:]}',
                    'data': None,
                }

            try:
                with open(res_json, encoding='utf-8') as f:
                    raw = json.load(f)
            except Exception as exc:
                return {
                    'ok': False,
                    'failure_category': FailureCategory.GRADER_ERROR,
                    'error': f'结果 JSON 解析失败: {exc}',
                    'data': None,
                }

            if raw.get('nonce') != nonce:
                return {
                    'ok': False,
                    'failure_category': FailureCategory.POLICY_VIOLATION,
                    'error': '安全违例：结果 Nonce 校验失败',
                    'data': None,
                }

            return {
                'ok': bool(raw.get('ok')),
                'failure_category': raw.get('failure_category', FailureCategory.FUNC_MISMATCH),
                'error': raw.get('error', ''),
                'data': raw.get('data'),
            }

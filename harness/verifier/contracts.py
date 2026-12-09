"""芯片评测验证内核数据契约与公共工具（contracts.py）。"""

from __future__ import annotations

import json
import os
import stat
import tempfile
import uuid
from dataclasses import dataclass, field
from typing import Any


VERIFIER_VERSION = '2.0.0'


class FailureCategory:
    """标准化评测失败分类学枚举。"""
    PASS = 'pass'
    MISSING_FILE = 'missing_file'
    POLICY_VIOLATION = 'policy_violation'
    LINT_ERROR = 'lint_error'
    SYNTH_ERROR = 'synth_error'
    SYNTH_LATCH = 'synth_latch'
    BUILD_ERROR = 'build_error'
    TIMEOUT = 'timeout'
    FUNC_MISMATCH = 'func_mismatch'
    LATENCY_VIOLATION = 'latency_violation'
    RESET_DIRTY_STATE = 'reset_dirty_state'
    XPROP_FAILURE = 'xprop_failure'
    VACUOUS_FORMAL = 'vacuous_formal'
    MUTANT_ESCAPED = 'mutant_escaped'
    PPA_MISS = 'ppa_miss'
    GRADER_ERROR = 'grader_error'


# 默认放行的 Verilator 非功能风格告警（详见 docs/rtl_tool_contract.md）
# 致命硬件缺陷（LATCH / UNOPTFLAT / BLKSEQ / COMBDLY / CASEINCOMPLETE / WIDTHTRUNC / IMPLICIT / UNDRIVEN）始终严卡
STANDARD_LINT_WAIVERS = (
    '-Wno-DECLFILENAME',
    '-Wno-TIMESCALEMOD',
    '-Wno-UNUSEDPARAM',
    '-Wno-WIDTHEXPAND',
    '-Wno-UNUSEDSIGNAL',
)


@dataclass(frozen=True)
class ToolContract:
    """机器可读工具链契约，支持直接从 task.json 的 `tool_contract` 字段加载。"""
    lint_profile: str = 'standard'  # 'standard' | 'strict_wall'
    extra_lint_flags: tuple[str, ...] = ()
    yosys_defer: bool = False
    x_initial_unique: bool = False  # Verilator 伪 4-state 随机初值模式
    require_4state_icarus: bool = False
    forbid_fakeram_redef: bool = True
    forbid_dpi_system: bool = True
    timeout_sec: int = 120

    @classmethod
    def from_task_json(cls, task_dir: str | None) -> 'ToolContract':
        if not task_dir:
            return cls()
        tj = os.path.join(task_dir, 'task.json')
        if not os.path.isfile(tj):
            return cls()
        with open(tj, encoding='utf-8') as f:
            meta = json.load(f)
        tc: dict[str, Any] = meta.get('tool_contract') or {}
        return cls(
            lint_profile=tc.get('lint_profile', 'standard'),
            extra_lint_flags=tuple(tc.get('extra_lint_flags', ())),
            yosys_defer=bool(tc.get('yosys_defer', False)),
            x_initial_unique=bool(tc.get('x_initial_unique', False)),
            require_4state_icarus=bool(tc.get('require_4state_icarus', False)),
            forbid_fakeram_redef=bool(tc.get('forbid_fakeram_redef', True)),
            forbid_dpi_system=bool(tc.get('forbid_dpi_system', True)),
            timeout_sec=int(tc.get('timeout_sec', 120)),
        )

    def verilator_lint_flags(self) -> list[str]:
        flags = ['--lint-only', '-Wall']
        if self.lint_profile == 'standard':
            flags.extend(STANDARD_LINT_WAIVERS)
        elif self.lint_profile != 'strict_wall':
            raise ValueError(f'未知 lint_profile: {self.lint_profile!r}')
        flags.extend(self.extra_lint_flags)
        return flags

    def yosys_read_cmd(self, sv_files: list[str]) -> str:
        joined = ' '.join(sv_files)
        if self.yosys_defer:
            return f'read_verilog -defer -sv {joined}'
        return f'read_verilog -sv {joined}'


@dataclass
class TaskContract:
    """单题机器契约（从 task.json 加载并与评分器共享单一真相）。"""
    task_id: str
    top_module: str = ''
    ppa_tier: str | None = None  # None | 'yosys_generic_proxy' | 'orfs_asap7_signoff'
    min_latency: int | None = None
    max_latency: int | None = None
    tool: ToolContract = field(default_factory=ToolContract)


def make_anonymous_workdir() -> tempfile.TemporaryDirectory:
    """创建完全无语义的随机 UUID 临时目录，严禁在路径中泄露 clean/mutant/task 信息。"""
    token = uuid.uuid4().hex[:12]
    return tempfile.TemporaryDirectory(prefix=f'eval_{token}_')


def sanitized_env(extra_pythonpath: str | None = None) -> dict[str, str]:
    """构造清洗后的子进程环境变量，剔除隐藏仓库路径与敏感键。"""
    keep_keys = {
        'PATH', 'HOME', 'USER', 'LANG', 'LC_ALL', 'TERM', 'TMPDIR', 'TEMP', 'TMP',
        'VERILATOR_ROOT', 'YOSYS_DATDIR', 'COCOTB_REDUCED_LOG_FMT',
    }
    env = {k: v for k, v in os.environ.items() if k in keep_keys}
    path_parts = env.get('PATH', '/usr/local/bin:/usr/bin:/bin').split(os.pathsep)
    for p in ('/usr/local/bin', '/opt/oss-cad-suite/bin'):
        if os.path.isdir(p) and p not in path_parts:
            path_parts.append(p)
    env['PATH'] = os.pathsep.join(path_parts)
    if extra_pythonpath:
        env['PYTHONPATH'] = extra_pythonpath
    return env


def check_submission_tree_safety(sub_dir: str) -> list[str]:
    """零信任提交目录安全扫描：拦截越界符号链接（Symlink Escape）与 FIFO/Socket/设备特殊文件。"""
    errors: list[str] = []
    if not sub_dir or not os.path.exists(sub_dir):
        return [f'提交目录不存在: {sub_dir}']
    if os.path.islink(sub_dir):
        return [f'安全错误: 提交根目录不得为符号链接: {sub_dir}']
    root_real = os.path.realpath(sub_dir)

    def _inspect_entry(path: str) -> bool:
        rel = os.path.relpath(path, root_real)
        try:
            st = os.lstat(path)
        except OSError as exc:
            errors.append(f'无法检查提交文件属性 {rel}: {exc}')
            return False
        mode = st.st_mode
        if stat.S_ISLNK(mode):
            raw_link = os.readlink(path)
            cand_norm = (
                os.path.normpath(raw_link)
                if os.path.isabs(raw_link)
                else os.path.normpath(os.path.join(os.path.dirname(path), raw_link))
            )
            resolved = os.path.realpath(path)
            for target_p in (cand_norm, resolved):
                if target_p != root_real and not target_p.startswith(root_real + os.sep):
                    errors.append(f'安全错误: 提交目录包含越界符号链接 {rel} -> {raw_link}')
                    return False
            return True
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            errors.append(f'安全错误: 提交目录包含禁止的特殊文件（FIFO/Socket/Device）: {rel}')
            return False
        return True

    for base, dirs, files in os.walk(root_real, followlinks=False):
        keep_dirs: list[str] = []
        for d in sorted(dirs):
            if d == '.git' or d == '__pycache__':
                continue
            dp = os.path.join(base, d)
            if _inspect_entry(dp) and not os.path.islink(dp):
                keep_dirs.append(d)
        dirs[:] = keep_dirs
        for fn in sorted(files):
            _inspect_entry(os.path.join(base, fn))
    return errors


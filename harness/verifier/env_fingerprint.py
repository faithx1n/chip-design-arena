"""工具链环境指纹采集与锁版本校验（与 docker/env_lock.json 对齐）。"""

from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import subprocess
from typing import Any

from .contracts import sanitized_env

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DEFAULT_LOCK_CANDIDATES = (
    os.path.join(_REPO_ROOT, 'docker', 'env_lock.json'),
    '/etc/chip-eval/env_lock.json',
)

_CACHED_FP: dict[str, Any] | None = None


def resolve_lock_path(lock_path: str | None = None) -> str | None:
    if lock_path and os.path.isfile(lock_path):
        return lock_path
    for p in _DEFAULT_LOCK_CANDIDATES:
        if os.path.isfile(p):
            return p
    return None


def load_env_lock(lock_path: str | None = None) -> dict[str, Any]:
    path = resolve_lock_path(lock_path)
    if not path:
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def default_eda_image(lock_path: str | None = None) -> str:
    lock = load_env_lock(lock_path)
    eda = (lock.get('images') or {}).get('eda') or {}
    ref = eda.get('ref')
    digest = eda.get('digest')
    if ref and digest:
        name = ref.split(':')[0]
        return f'{name}@{digest}'
    return ref or 'chip-eval-eda:v1.2'


def _run_ver(cmd: list[str], first_line_only: bool = True) -> str:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            env=sanitized_env(),
            timeout=10,
        )
        out = (proc.stdout or proc.stderr or '').strip()
        if not out:
            return ''
        return out.splitlines()[0].strip() if first_line_only else out
    except Exception:
        return ''


def _read_os_pretty() -> str:
    v = _run_ver(['lsb_release', '-ds'])
    if v:
        return v
    if os.path.isfile('/etc/os-release'):
        for ln in open('/etc/os-release', encoding='utf-8', errors='replace'):
            if ln.startswith('PRETTY_NAME='):
                return ln.split('=', 1)[1].strip().strip('"')
    return platform.platform()


def _read_oss_cad_version() -> str:
    p = '/opt/oss-cad-suite/VERSION'
    if os.path.isfile(p):
        return open(p, encoding='utf-8', errors='replace').read().strip()
    return ''


def _pkg_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return ''


def collect_env_fingerprint(*, force_refresh: bool = False, lock_path: str | None = None) -> dict[str, Any]:
    """采集当前评测环境工具链指纹（进程内自动缓存，避免重复拉起子进程）。"""
    global _CACHED_FP
    if _CACHED_FP is not None and not force_refresh:
        return dict(_CACHED_FP)

    lock = load_env_lock(lock_path)
    pkgs = sorted((lock.get('python_packages') or {'cocotb': '', 'numpy': '', 'pytest': ''}).keys())

    fp: dict[str, Any] = {
        'env_lock_version': lock.get('env_version', 'unknown'),
        'in_container': (
            os.environ.get('CHIP_EVAL_IN_CONTAINER') == '1' or os.path.isfile('/.dockerenv')
        ),
        'os': _read_os_pretty(),
        'python': platform.python_version(),
        'verilator': _run_ver(['verilator', '--version']),
        'oss_cad_suite': _read_oss_cad_version(),
        'yosys': _run_ver(['yosys', '-V']),
        'sby': _run_ver(['sby', '--version']),
        'eqy': _run_ver(['eqy', '--version']),
        'bitwuzla': _run_ver(['bitwuzla', '--version']),
        'iverilog': _run_ver(['iverilog', '-V']),
        'openroad': _run_ver(['openroad', '-version']),
        'asap7_sta_ready': os.path.isfile(
            '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_AO_RVT_TT_nldm_211120.lib.gz'
        ),
        'nangate45_sta_ready': os.path.isfile(
            '/OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib'
        ),
        'sky130hd_sta_ready': os.path.isfile(
            '/OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib'
        ),
        'python_packages': {pkg: _pkg_version(pkg) for pkg in pkgs},
    }
    _CACHED_FP = fp
    return dict(fp)


def verify_env_against_lock(
    lock_path: str | None = None,
    *,
    fingerprint: dict[str, Any] | None = None,
) -> tuple[bool, list[str], dict[str, Any]]:
    """将当前环境指纹与 docker/env_lock.json 逐项比对，返回 (ok, mismatches, fp)。"""
    lock = load_env_lock(lock_path)
    if not lock:
        return False, ['未找到锁版本清单 docker/env_lock.json'], {}

    fp = fingerprint if fingerprint is not None else collect_env_fingerprint(lock_path=lock_path)
    mismatches: list[str] = []

    tools = lock.get('tools') or {}
    prefix_checks = (
        ('os', 'os_prefix'),
        ('python', 'python_prefix'),
        ('verilator', 'verilator_prefix'),
        ('yosys', 'yosys_prefix'),
        ('sby', 'sby_prefix'),
        ('eqy', 'eqy_prefix'),
        ('bitwuzla', 'bitwuzla_prefix'),
        ('iverilog', 'iverilog_prefix'),
    )
    for fp_key, lock_key in prefix_checks:
        exp_prefix = tools.get(lock_key)
        if not exp_prefix:
            continue
        actual = str(fp.get(fp_key, ''))
        if not actual.startswith(exp_prefix):
            mismatches.append(f'{fp_key}: 期望前缀 {exp_prefix!r}，实测 {actual!r}')

    exp_oss = tools.get('oss_cad_suite_version')
    if exp_oss:
        actual_oss = str(fp.get('oss_cad_suite', ''))
        if actual_oss != exp_oss:
            mismatches.append(f'oss_cad_suite: 期望 {exp_oss!r}，实测 {actual_oss!r}')

    actual_pkgs = fp.get('python_packages') or {}
    for pkg, exp_ver in (lock.get('python_packages') or {}).items():
        got_ver = str(actual_pkgs.get(pkg, ''))
        if got_ver != exp_ver:
            mismatches.append(f'python package {pkg}: 期望 {exp_ver!r}，实测 {got_ver!r}')

    return (len(mismatches) == 0), mismatches, fp

"""外置保留集（`heldout/`）加载、SHA-256 完整性校验与动态多 Seed 刷新辅助模块。

支持三类能力：
  1. 确定性场景/数据/故障注入包加载：`load_heldout_suite` / `load_external_mutants`；
  2. 真·外置保留集溯源与防篡改校验：`verify_heldout_manifest` / `attach_heldout_provenance`
     校验 `heldout/manifest.json` 中声明的全部场景文件与故障注入文件 SHA-256 哈希，并将
     `heldout_version` 与 `heldout_manifest_sha256` 写入评测报告，确保跨赛季打榜可复现；
  3. 动态 Seed 刷新：通过环境变量 `CHIP_EVAL_SEED` / `CHIP_EVAL_SEED_OFFSET` 动态偏移随机种子。
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def build_heldout_manifest(
    heldout_dir: str,
    *,
    task_id: str,
    heldout_version: str = 'v2.0',
    season: str = '2026Q4',
    description: str = '',
) -> dict[str, Any]:
    """扫描 heldout_dir 生成标准 manifest.json 内容（排除 manifest.json 自身）。"""
    files: dict[str, dict[str, Any]] = {}
    for dp, dirs, fns in os.walk(heldout_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__pycache__')
        for fn in sorted(fns):
            if fn == 'manifest.json' or fn.startswith('.'):
                continue
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, heldout_dir).replace('\\', '/')
            files[rel] = {
                'sha256': _sha256_file(fp),
                'bytes': os.path.getsize(fp),
            }
    return {
        'schema_version': '2.0',
        'task_id': task_id,
        'heldout_version': heldout_version,
        'season': season,
        'description': description,
        'file_count': len(files),
        'total_bytes': sum(v['bytes'] for v in files.values()),
        'files': files,
    }


def verify_heldout_manifest(private_dir: str) -> dict[str, Any]:
    """校验 private_dir/heldout/manifest.json 及其声明文件的 SHA-256 完整性。"""
    if not private_dir:
        return {'present': False, 'ok': False, 'error': 'private_dir is empty'}
    hdir = os.path.join(private_dir, 'heldout')
    mpath = os.path.join(hdir, 'manifest.json')
    if not os.path.isfile(mpath):
        return {'present': False, 'ok': True, 'heldout_version': 'v1', 'manifest_sha256': ''}
    try:
        manifest = json.load(open(mpath, encoding='utf-8'))
    except Exception as exc:
        return {'present': True, 'ok': False, 'error': f'manifest.json parse error: {exc}'}

    files = manifest.get('files') or {}
    mismatches: list[str] = []
    for rel, info in files.items():
        fp = os.path.join(hdir, rel)
        if not os.path.isfile(fp):
            mismatches.append(f'missing:{rel}')
            continue
        exp_sha = info.get('sha256') if isinstance(info, dict) else str(info)
        act_sha = _sha256_file(fp)
        if exp_sha and act_sha != exp_sha:
            mismatches.append(f'sha256_mismatch:{rel}')

    return {
        'present': True,
        'ok': len(mismatches) == 0 and len(files) > 0,
        'heldout_version': str(manifest.get('heldout_version', 'v2.0')),
        'season': str(manifest.get('season', '')),
        'file_count': len(files),
        'total_bytes': int(manifest.get('total_bytes', 0)),
        'manifest_sha256': _sha256_file(mpath),
        'mismatches': mismatches,
        'error': '' if not mismatches else f'heldout manifest integrity failed: {mismatches}',
    }


def attach_heldout_provenance(sb: Any, private_dir: str) -> dict[str, Any]:
    """校验外置保留集清单并将版本与 SHA-256 溯源信息写入 Scoreboard。"""
    info = verify_heldout_manifest(private_dir)
    if info.get('present'):
        sb.set_metric('heldout_version', info.get('heldout_version', 'v2.0'))
        sb.set_metric('heldout_manifest_sha256', info.get('manifest_sha256', '')[:16])
        sb.set_metric('heldout_files', info.get('file_count', 0))
    return info


def load_external_mutants(
    private_dir: str,
    subdir: str = 'mutants',
    exts: tuple[str, ...] = ('.sv', '.v'),
) -> dict[str, str]:
    """从 private_dir/heldout/<subdir>/ 加载外置隐藏故障注入源码映射 {mutant_name: source_text}。"""
    mdir = os.path.join(private_dir, 'heldout', subdir)
    out: dict[str, str] = {}
    if not os.path.isdir(mdir):
        return out
    for fn in sorted(os.listdir(mdir)):
        if any(fn.endswith(e) for e in exts):
            name = os.path.splitext(fn)[0]
            with open(os.path.join(mdir, fn), encoding='utf-8') as f:
                out[name] = f.read()
    return out


def load_heldout_suite(
    private_dir: str,
    filename: str = 'vectors.json',
    defaults: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """加载外置保留集 JSON 配置，缺失键回退至 defaults。"""
    merged: dict[str, Any] = dict(defaults or {})
    if not private_dir:
        return merged
    path = os.path.join(private_dir, 'heldout', filename)
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            merged.update(data)
    return merged


def resolve_eval_seeds(
    suite: dict[str, Any] | None = None,
    default_seeds: list[int] | tuple[int, ...] = (20261208,),
) -> list[int]:
    """解析最终评测种子列表，支持 `CHIP_EVAL_SEED` / `CHIP_EVAL_SEED_OFFSET` 动态刷新。"""
    base = list((suite or {}).get('seeds') or default_seeds)
    if not base:
        base = [20261208]
    base = [int(s) for s in base]

    override_raw = os.environ.get('CHIP_EVAL_SEED', '').strip()
    if override_raw:
        try:
            ov = int(override_raw)
            return [ov + idx * 10007 for idx in range(len(base))]
        except ValueError:
            pass

    offset_raw = os.environ.get('CHIP_EVAL_SEED_OFFSET', '').strip()
    if offset_raw:
        try:
            off = int(offset_raw)
            return [s + off for s in base]
        except ValueError:
            pass

    return base


def resolve_eval_seed(
    suite: dict[str, Any] | None = None,
    default_seed: int = 20261208,
) -> int:
    """解析单个主评测随机种子（等价于 `resolve_eval_seeds(...)[0]`）。"""
    return resolve_eval_seeds(suite, default_seeds=(default_seed,))[0]

#!/usr/bin/env python3
"""校验当前评测环境是否与 docker/env_lock.json 锁版本清单完全一致。

用法：
    python3 harness/check_env.py
    python3 harness/check_env.py --json
    python3 harness/check_env.py --lock docker/env_lock.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HARNESS_DIR = os.path.dirname(os.path.abspath(__file__))
if HARNESS_DIR not in sys.path:
    sys.path.insert(0, HARNESS_DIR)

from verifier.env_fingerprint import verify_env_against_lock  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description='校验 EDA 与 Python 工具链是否匹配 docker/env_lock.json')
    ap.add_argument('--lock', help='自定义 env_lock.json 路径')
    ap.add_argument('--json', action='store_true', help='以 JSON 格式输出环境指纹与校验结果')
    args = ap.parse_args()

    ok, mismatches, fp = verify_env_against_lock(args.lock)
    if args.json:
        print(json.dumps({'ok': ok, 'mismatches': mismatches, 'fingerprint': fp}, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    print(f"=== 芯片评测环境指纹校验 (env_lock={fp.get('env_lock_version', '?')}, in_container={fp.get('in_container')}) ===")
    for k in ('os', 'python', 'verilator', 'oss_cad_suite', 'yosys', 'sby', 'eqy', 'bitwuzla', 'iverilog', 'openroad', 'asap7_sta_ready'):
        print(f'  {k:15s}: {fp.get(k, "")}')
    print('  python_packages:', ', '.join(f'{k}=={v}' for k, v in sorted((fp.get('python_packages') or {}).items())))
    if ok:
        print('[OK] 当前环境与 docker/env_lock.json 完全一致（0 漂移）')
        return 0

    print(f'[DRIFT] 发现 {len(mismatches)} 处版本漂移：', file=sys.stderr)
    for m in mismatches:
        print(f'  - {m}', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())

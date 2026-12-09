#!/usr/bin/env python3
"""将提交方的声明式 pnr_macros.json 安全编译为受控的 ORFS 宏配置与摆放脚本。

安全目的（修复 P0-6）：
  严禁直接 `include` 提交方目录中的任意 Makefile（防止覆写 CLOCK_PERIOD / SDC_FILE
  或篡改 6_report.json）。提交方只能通过白名单 JSON 声明使用了哪些平台 FakeRAM 宏
  及可选的数值摆放坐标，由本脚本校验后在 harness 受控目录中生成 .mk 与 .tcl。

pnr_macros.json 格式：
{
  "macros": ["fakeram_512x128", "fakeram_2048x128"],
  "placements": [
    {"inst": "u_acc0", "x": 40.0, "y": 40.0, "orient": "R0"}
  ]
}
"""

import argparse
import json
import math
import os
import re
import sys

ALLOWED_ASAP7_MACROS = {
    'fakeram7_128x64',
    'fakeram7_2048x39',
    'fakeram7_256x256',
    'fakeram7_256x32',
    'fakeram7_256x34',
    'fakeram7_64x21',
    'fakeram7_64x25',
    'fakeram7_64x256',
    'fakeram7_64x28',
    'fakeram_2048x128',
    'fakeram_256x128',
    'fakeram_256x64',
    'fakeram_32x46',
    'fakeram_512x128',
    'fakeram_512x8',
    'fakeram_64x20',
    'fakeram_64x22',
}

ORIENT_MAP = {
    'N': 'R0', 'R0': 'R0',
    'W': 'R90', 'R90': 'R90',
    'S': 'R180', 'R180': 'R180',
    'E': 'R270', 'R270': 'R270',
    'FN': 'MY', 'MY': 'MY',
    'FS': 'MX', 'MX': 'MX',
    'FW': 'MXR90', 'MXR90': 'MXR90',
    'FE': 'MYR90', 'MYR90': 'MYR90',
}

INST_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_.\[\]/]*$')
PLAT_ROOT = '/OpenROAD-flow-scripts/flow/platforms/asap7'


def generate(json_path, out_dir, container_gen_dir='/harness_gen'):
    with open(json_path, encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError('pnr_macros.json 根节点必须为 JSON 对象')

    allowed_top_keys = {'macros', 'placements', 'comment'}
    unknown_keys = set(data.keys()) - allowed_top_keys
    if unknown_keys:
        raise ValueError('pnr_macros.json 包含未授权字段: %s' % sorted(unknown_keys))

    macros = data.get('macros', [])
    if not isinstance(macros, list) or not all(isinstance(m, str) for m in macros):
        raise ValueError('macros 必须为字符串列表')
    dedup_macros = []
    for m in macros:
        if m not in ALLOWED_ASAP7_MACROS:
            raise ValueError('非法宏名称 %r（不在 ASAP7 FakeRAM 白名单中）' % m)
        if m not in dedup_macros:
            dedup_macros.append(m)

    placements = data.get('placements', [])
    if not isinstance(placements, list):
        raise ValueError('placements 必须为列表')

    tcl_lines = ['# 由 harness/pnr/macros_gen.py 自动生成，禁止手改']
    seen_insts = set()
    for idx, item in enumerate(placements):
        if not isinstance(item, dict):
            raise ValueError('placements[%d] 必须为对象' % idx)
        inst = item.get('inst')
        x = item.get('x')
        y = item.get('y')
        orient = item.get('orient', 'R0')
        if not isinstance(inst, str) or not INST_RE.match(inst):
            raise ValueError('placements[%d].inst 非法: %r' % (idx, inst))
        if inst in seen_insts:
            raise ValueError('placements 中实例名重复: %r' % inst)
        seen_insts.add(inst)
        if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x < 0:
            raise ValueError('placements[%d].x 必须为非负有限数: %r' % (idx, x))
        if not isinstance(y, (int, float)) or isinstance(y, bool) or not math.isfinite(y) or y < 0:
            raise ValueError('placements[%d].y 必须为非负有限数: %r' % (idx, y))
        if not isinstance(orient, str) or orient not in ORIENT_MAP:
            raise ValueError('placements[%d].orient 非法: %r' % (idx, orient))
        # OpenROAD ODB stores SV generate-array brackets escaped as \[ / \];
        # escape raw '[' and ']' inside brace-quoted -macro_name so place_macro finds them.
        odb_inst = inst.replace('[', r'\[').replace(']', r'\]')
        tcl_lines.append(
            'place_macro -macro_name {%s} -location {%.3f %.3f} -orientation %s'
            % (odb_inst, float(x), float(y), ORIENT_MAP[orient])
        )

    os.makedirs(out_dir, exist_ok=True)
    mk_lines = ['# 由 harness/pnr/macros_gen.py 从 pnr_macros.json 安全生成']
    if dedup_macros:
        lefs = ' \\\n  '.join('%s/lef/%s.lef' % (PLAT_ROOT, m) for m in dedup_macros)
        libs = ' \\\n  '.join('%s/lib/NLDM/%s.lib' % (PLAT_ROOT, m) for m in dedup_macros)
        mk_lines.append('export ADDITIONAL_LEFS = \\\n  ' + lefs)
        mk_lines.append('export ADDITIONAL_LIBS = \\\n  ' + libs)
    if placements:
        tcl_path = os.path.join(out_dir, 'macro_placement.tcl')
        with open(tcl_path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(tcl_lines) + '\n')
        mk_lines.append('export MACRO_PLACEMENT_TCL = %s/macro_placement.tcl' % container_gen_dir)

    mk_path = os.path.join(out_dir, 'generated_macros.mk')
    with open(mk_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(mk_lines) + '\n')
    return mk_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', required=True, help='提交方的 pnr_macros.json 路径')
    ap.add_argument('--out-dir', required=True, help='受控输出目录')
    args = ap.parse_args()
    try:
        mk_path = generate(args.json, args.out_dir)
    except Exception as exc:
        print('pnr_macros.json 校验失败: %s' % exc, file=sys.stderr)
        sys.exit(1)
    print('已生成受控宏配置:', mk_path)


if __name__ == '__main__':
    main()

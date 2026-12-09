#!/usr/bin/env python3
"""RTL 安全与卫生策略检查器（供 sim / pnr harness 统一调用）。

检查项：
1. 递归扫描目录中全部 .sv / .v / .svh / .vh 文件（防 .svh + `include 绕过）；
2. 剥离单行/多行注释后，检查是否私自重定义平台 FakeRAM 宏（防多行换行/注释混淆绕过）；
3. 禁止 `include 路径穿越（..）或绝对路径引用（防读取宿主机/private 文件）；
4. 禁止在可综合 RTL 中使用 $readmemh/$readmemb 引用目录外绝对路径或 .. 路径。
"""

import argparse
import os
import re
import sys

RTL_EXTS = ('.sv', '.v', '.svh', '.vh')

BLOCK_COMMENT_RE = re.compile(r'/\*.*?\*/', re.S)
LINE_COMMENT_RE = re.compile(r'//[^\n]*')
FAKERAM_MOD_RE = re.compile(r'\bmodule\s+(?:(?:automatic|static)\s+)?(fakeram7?_\d+x\d+)\b')
INCLUDE_RE = re.compile(r'`include\s+"([^"]+)"')
READMEM_RE = re.compile(r'\$readmem[hb]\s*\(\s*"([^"]+)"')
VERILATOR_LINT_OFF_RE = re.compile(r'/\*\s*verilator\s+lint_off(?:\s+([A-Z0-9_]+))?\s*\*/|//\s*verilator\s+lint_off(?:\s+([A-Z0-9_]+))?', re.I)
DANGEROUS_VERILATOR_LINT_OFFS = {
    'ALL', 'LATCH', 'NOLATCH', 'MULTIDRIVEN', 'UNOPTFLAT',
    'BLKSEQ', 'COMBDLY', 'IMPLICIT', 'ALWCOMBORDER',
    'INFINITELOOP', 'SHORTCIRCUIT',
}
_SCRATCH_TB_DIRS = {'sim', 'verif', 'verify', 'tb', 'test', 'tests', 'work', '_work', 'formal', 'build', 'tmp'}


def _is_scratch_tb_rel(rel_path: str) -> bool:
    parts = [p.lower() for p in rel_path.replace('\\', '/').split('/') if p]
    if not parts:
        return False
    if len(parts) >= 2 and any(d in _SCRATCH_TB_DIRS for d in parts[:-1]):
        return True
    base = parts[-1]
    return base.startswith(('tb_', 'test_', 'sim_', 'check_', 'verify_')) or base.endswith(('_tb.sv', '_tb.v', '_test.sv', '_test.v'))


def check_verilator_lint_off(
    raw: str,
    rel: str,
    *,
    allow_declfilename: bool = True,
    dangerous_only: bool = False,
) -> list[str]:
    """检测源码中私自插入的 verilator lint_off 指令。"""
    errs: list[str] = []
    for m in VERILATOR_LINT_OFF_RE.finditer(raw):
        rule = (m.group(1) or m.group(2) or 'ALL').upper()
        if allow_declfilename and rule == 'DECLFILENAME':
            continue
        if dangerous_only and rule not in DANGEROUS_VERILATOR_LINT_OFFS:
            continue
        errs.append(f'安全错误: {rel} 禁止在源码中插入 verilator lint_off ({rule}) 规避静态硬件缺陷告警')
    return errs


def strip_comments(text: str) -> str:
    text = BLOCK_COMMENT_RE.sub(' ', text)
    text = LINE_COMMENT_RE.sub(' ', text)
    return text


def check_rtl_dir(
    rtl_dir: str,
    forbid_fakeram_redef: bool = True,
    forbid_verilator_lint_off: bool = False,
    forbid_dangerous_lint_off: bool = True,
    target_rtl_files: list[str] | None = None,
) -> list[str]:
    errors: list[str] = []
    rtl_abs = os.path.abspath(rtl_dir)
    if not os.path.isdir(rtl_abs):
        return [f'RTL 目录不存在: {rtl_dir}']
    target_abs_set = {os.path.abspath(f) for f in target_rtl_files} if target_rtl_files else None

    rtl_files = []
    for base, dirs, files in os.walk(rtl_abs):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__pycache__')
        for fn in sorted(files):
            if fn.endswith(RTL_EXTS):
                rtl_files.append(os.path.join(base, fn))

    if not any(f.endswith(('.sv', '.v')) for f in rtl_files):
        errors.append(f'在 {rtl_dir} 中未找到 .sv / .v 文件')
        return errors

    for fpath in rtl_files:
        rel = os.path.relpath(fpath, rtl_abs)
        is_target_rtl = (
            (os.path.abspath(fpath) in target_abs_set)
            if target_abs_set is not None
            else (not _is_scratch_tb_rel(rel))
        )
        try:
            with open(fpath, encoding='utf-8', errors='replace') as f:
                raw = f.read()
        except OSError as exc:
            errors.append(f'无法读取 {rel}: {exc}')
            continue

        clean = strip_comments(raw)

        if is_target_rtl:
            if forbid_verilator_lint_off:
                errors.extend(check_verilator_lint_off(raw, rel, allow_declfilename=True))
            elif forbid_dangerous_lint_off:
                errors.extend(check_verilator_lint_off(raw, rel, allow_declfilename=True, dangerous_only=True))

        if forbid_fakeram_redef:
            for m in FAKERAM_MOD_RE.finditer(clean):
                errors.append(
                    f'安全错误: {rel} 不得重定义平台 FakeRAM 宏 {m.group(1)}（harness 会自动挂载官方库）'
                )

        for m in INCLUDE_RE.finditer(clean):
            inc = m.group(1)
            if os.path.isabs(inc) or '..' in inc.replace('\\', '/').split('/'):
                errors.append(f'安全错误: {rel} 包含非法跨目录 `include "{inc}"')

        if is_target_rtl:
            for m in READMEM_RE.finditer(clean):
                path_arg = m.group(1)
                if os.path.isabs(path_arg) or '..' in path_arg.replace('\\', '/').split('/'):
                    errors.append(f'安全错误: {rel} 包含非法外部 $readmem 路径 "{path_arg}"')

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description='检查 RTL 目录安全与防作弊策略')
    ap.add_argument('rtl_dir', help='待检查的 RTL 目录')
    ap.add_argument('--allow-fakeram-redef', action='store_true',
                    help='允许自定义 fakeram 模块（仅用于特殊测试）')
    args = ap.parse_args()

    errs = check_rtl_dir(args.rtl_dir, forbid_fakeram_redef=not args.allow_fakeram_redef)
    if errs:
        for e in errs:
            print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

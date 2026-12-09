#!/usr/bin/env python3
"""芯片评测集静态质检门禁（`harness/audit_tasks.py`）。

从四个维度自动检查每道题是否存在防作弊漏洞或公平性裂隙：
  1. Fairness（公平性）：Fixed/Free 边界、Spec↔Grader 工具契约一致、追溯矩阵粒度、Dual-Ref 覆盖；
  2. Anti-Cheat（防作弊/隔离）：Python 子进程隔离与超时、Track D 匿名目录、RTL policy、Formal assume 防护；
  3. Strictness（严格性）：负例矩阵深度、Latch 负例覆盖；
  4. Freshness（防污染）：保留集外置化 `heldout/` 与标准验证内核 `harness/verifier` 接入率。

用法：
    python3 harness/audit_tasks.py
    python3 harness/audit_tasks.py --task h02-sincos-exp-dpv --strict
    python3 harness/audit_tasks.py --json /tmp/audit_report.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS_DIR = os.path.join(ROOT, 'tasks')
PRIVATE_TASKS_DIR = os.path.join(ROOT, 'private', 'tasks')
PRIVATE_HELDOUT_DIR = os.path.join(ROOT, 'private', 'heldout_tasks')


def _resolve_dirs(task_id: str) -> tuple[str, str, str]:
    pub = os.path.join(TASKS_DIR, task_id)
    if os.path.isdir(pub):
        split = 'DEMO' if os.path.isfile(os.path.join(pub, 'demo_eval', 'grade.py')) else 'PUB'
        return split, pub, os.path.join(PRIVATE_TASKS_DIR, task_id)
    held_root = os.path.join(PRIVATE_HELDOUT_DIR, task_id)
    if os.path.isdir(os.path.join(held_root, 'spec')):
        return 'PRIV', os.path.join(held_root, 'spec'), held_root
    return '?', pub, os.path.join(PRIVATE_TASKS_DIR, task_id)


def _read(path: str) -> str:
    if not os.path.isfile(path):
        return ''
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read()


SPOILER_RULES: tuple[tuple[str, str], ...] = (
    (r'工业正解|工程解法|参考解法|解法提示|关键技巧|工业最佳实践', '直接给出了“工业正解/工程解法”提示'),
    (r'\(\*\s*anyseq\s*\*\)', '直接剧透了 (* anyseq *) 形式化抽象原语'),
    (r'-ignore_miss_func|\bmemory_map\b', '直接剧透了 EQY/Yosys 精确命令行选项'),
    (r'（如\s*`[A-Za-z0-9_]+`?\s*快照|覆写共享组装寄存器', '直接指明了故障寄存器或修复寄存器名'),
    (r'!\w+\s*=>\s*(?:!\w+|\()', '直接给出了 SVA 断言伪代码'),
)


def detect_task_spoilers(task_md: str) -> list[str]:
    hits: list[str] = []
    for pat, msg in SPOILER_RULES:
        if re.search(pat, task_md):
            hits.append(msg)
    return hits


def audit_single_task(task_id: str) -> dict[str, Any]:
    split_tag, tdir, pdir = _resolve_dirs(task_id)

    meta = json.loads(_read(os.path.join(tdir, 'task.json')) or '{}')
    task_md = _read(os.path.join(tdir, 'task.md'))
    trace_md = _read(os.path.join(tdir, 'traceability.md'))
    private_mounted = os.path.isdir(PRIVATE_TASKS_DIR) or split_tag == 'PRIV'
    grade_py_path = os.path.join(pdir, 'grader', 'grade.py')
    neg_dir = os.path.join(pdir, 'negative_solutions')
    using_demo_fallback = False
    if not os.path.isfile(grade_py_path) and split_tag == 'DEMO':
        demo_grade = os.path.join(tdir, 'demo_eval', 'grade.py')
        if os.path.isfile(demo_grade):
            grade_py_path = demo_grade
            neg_dir = os.path.join(tdir, 'demo_eval', 'sample_negatives')
            using_demo_fallback = True
    grade_py = _read(grade_py_path)

    track = meta.get('track', '?')
    kind = meta.get('task_kind', '?')
    tc = meta.get('tool_contract') or {}

    p0_errors: list[str] = []
    p1_warnings: list[str] = []

    uses_core = ('from verifier import' in grade_py or 'import verifier' in grade_py)
    raw_subproc_count = len(re.findall(r'\bsubprocess\.run\s*\(', grade_py))
    has_alt_ref = os.path.isdir(os.path.join(pdir, 'alt_reference'))
    has_solution_guide = os.path.isfile(os.path.join(pdir, 'solution_guide.md'))
    has_heldout_dir = os.path.isdir(os.path.join(pdir, 'heldout')) and bool(
        os.listdir(os.path.join(pdir, 'heldout'))
    )
    has_heldout_manifest = os.path.isfile(os.path.join(pdir, 'heldout', 'manifest.json'))

    spoiler_hits = detect_task_spoilers(task_md)
    for sh in spoiler_hits:
        p1_warnings.append(f'de_spoiler: task.md 疑似剧透解法（{sh}），建议剥离至私有 solution_guide.md')

    neg_names = sorted(os.listdir(neg_dir)) if os.path.isdir(neg_dir) else []
    neg_count = len(neg_names)

    if not (('固定' in task_md and '放开' in task_md) or ('Fixed' in task_md and 'Free' in task_md)):
        p1_warnings.append('fairness: task.md 未明确列出“固定/放开”边界栏')

    trace_rows = [
        ln for ln in trace_md.splitlines()
        if ln.strip().startswith('|') and not re.match(r'^\|[\s\-:|]+\|$', ln.strip())
    ]
    data_rows = max(0, len(trace_rows) - 1)
    if data_rows < 4:
        p1_warnings.append(f'fairness: traceability.md 仅有 {data_rows} 条映射，建议细化到条款级 (>=4)')

    if kind == 'end_to_end':
        return {
            'task_id': task_id,
            'split': split_tag,
            'track': track,
            'domain': meta.get('domain', '-'),
            'task_kind': kind,
            'uses_core': True,
            'raw_subproc_count': 0,
            'neg_count': len(os.listdir(os.path.join(pdir, 'mutants'))) if os.path.isdir(os.path.join(pdir, 'mutants')) else 0,
            'has_alt_ref': has_alt_ref,
            'has_solution_guide': has_solution_guide,
            'spoiler_count': len(spoiler_hits),
            'has_heldout_dir': has_heldout_dir,
            'has_heldout_manifest': has_heldout_manifest,
            'trace_rows': data_rows,
            'p0_errors': p0_errors,
            'p1_warnings': p1_warnings,
        }

    if not meta:
        p0_errors.append('missing: task.json 不存在或解析为空')

    if not os.path.isfile(grade_py_path):
        if private_mounted:
            p0_errors.append('missing: grader/grade.py 不存在')
        return {
            'task_id': task_id,
            'split': split_tag,
            'track': track,
            'task_kind': kind,
            'uses_core': False,
            'spec_only': not private_mounted,
            'raw_subproc_count': 0,
            'neg_count': neg_count,
            'has_alt_ref': has_alt_ref,
            'has_solution_guide': has_solution_guide,
            'spoiler_count': len(spoiler_hits),
            'has_heldout_dir': has_heldout_dir,
            'has_heldout_manifest': has_heldout_manifest,
            'trace_rows': data_rows,
            'p0_errors': p0_errors,
            'p1_warnings': p1_warnings,
        }

    uses_importlib_inproc = ('importlib.util.spec_from_file_location' in grade_py and 'PythonRunner' not in grade_py)
    uses_verilator = ('verilator' in grade_py or 'RtlRunner' in grade_py)
    uses_yosys = ('yosys' in grade_py or 'run_yosys' in grade_py)
    uses_sby = ('sby' in grade_py or 'FormalRunner' in grade_py)
    uses_tb_mutant = (track == 'D' and ('TbMutantRunner' in grade_py or 'make_dut_sv' in grade_py or 'classify_junit_xml' in grade_py))

    if uses_importlib_inproc:
        p0_errors.append('isolation: Python 评分器在主进程直接 importlib 加载候选代码，无隔离无超时（请迁移至 PythonRunner）')

    if uses_tb_mutant and 'TbMutantRunner' not in grade_py:
        if re.search(r'TemporaryDirectory\s*\(\s*prefix\s*=\s*f[\'"].*\{', grade_py):
            p0_errors.append('anti_cheat: Track D 临时目录 prefix 嵌入了动态运行名（可能泄露 clean/mut*，请迁移至 TbMutantRunner）')
        else:
            p1_warnings.append('architecture: 建议迁移至 TbMutantRunner 统一匿名沙箱与 JUnit 检出判定')

    if uses_verilator and not uses_tb_mutant:
        if 'check_rtl_policy' not in grade_py and 'RtlRunner' not in grade_py:
            p0_errors.append('anti_cheat: RTL 评分器未接入 check_rtl_policy / RtlRunner（存在 `include 穿越或 DPI-C 风险）')
        if "'-Wall'" in grade_py and 'RtlRunner' not in grade_py and '-Wno-DECLFILENAME' not in grade_py:
            if '-Wall' not in task_md and 'rtl_tool_contract' not in task_md:
                p0_errors.append('fairness: grader 强开 verilator -Wall 但 task.md 未声明（易误报合法风格）')
            else:
                p1_warnings.append('fairness: 建议迁移至 RtlRunner 采用标准分层 Lint 契约')
        if 'read_verilog -defer' in grade_py and '-defer' not in task_md and 'rtl_tool_contract' not in task_md:
            p0_errors.append('fairness: grader 使用 yosys read_verilog -defer 但 task.md 未明示')
        if uses_yosys and not any('latch' in n.lower() for n in neg_names):
            p1_warnings.append('strictness: 带 Yosys 综合门禁的 RTL 题建议补充 latch 负例')
        if tc.get('require_4state_icarus') and 'iverilog' not in grade_py and "sim='icarus'" not in grade_py:
            p0_errors.append('fairness: task.json 声明 require_4state_icarus=true 但 grader 未运行 4-state 仿真')

    if uses_sby and 'FormalRunner' not in grade_py:
        if 'assume' not in grade_py:
            p0_errors.append('anti_cheat: SymbiYosys 评分器无 assume 防护或 DUT 侧 cover 证人（请迁移至 FormalRunner）')
        if "'cover' not in" in grade_py or '"cover" not in' in grade_py:
            p1_warnings.append('anti_cheat: cover 静态检查为简单子串匹配，可被注释 // cover 绕过')
        if 'DONE (FAIL' not in grade_py:
            p1_warnings.append('strictness: 故障注入检出判定未显式校验 DONE (FAIL)，超时可能被误算检出')

    if neg_count < 2:
        p0_errors.append(f'strictness: 负例数不足 ({neg_count} < 2)')
    elif neg_count < 3:
        p1_warnings.append(f'strictness: 当前仅有 {neg_count} 个负例，建议 ≥3 个（含 1 个作弊/空证/超时类）')

    if not uses_core:
        p1_warnings.append('architecture: 尚未迁移至 harness/verifier 公共验证内核')
    if raw_subproc_count > 0:
        p1_warnings.append(f'uniformity: grade.py 仍包含 {raw_subproc_count} 处原生 subprocess.run，建议统一迁移至 verifier Runner')
    if not has_heldout_dir and not using_demo_fallback:
        p1_warnings.append('freshness: 保留集测试向量仍内联在 grade.py 中，建议外置至 heldout/')

    return {
        'task_id': task_id,
        'split': split_tag,
        'track': track,
        'task_kind': kind,
        'uses_core': uses_core,
        'raw_subproc_count': raw_subproc_count,
        'neg_count': neg_count,
        'has_alt_ref': has_alt_ref,
        'has_solution_guide': has_solution_guide,
        'spoiler_count': len(spoiler_hits),
        'has_heldout_dir': has_heldout_dir,
        'has_heldout_manifest': has_heldout_manifest,
        'trace_rows': data_rows,
        'p0_errors': p0_errors,
        'p1_warnings': p1_warnings,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description='芯片评测集静态质检门禁（audit_tasks.py）')
    ap.add_argument('--task', help='仅审计指定 task_id')
    ap.add_argument('--split', default='all', choices=['public', 'demo', 'private', 'all'],
                    help='审计范围（默认 all；未挂载 private/ 时自动对公开题做题面契约审计、对 Demo 题做完整评分器审计）')
    ap.add_argument('--domain', help='仅审计指定芯片领域 domain')
    ap.add_argument('--strict', action='store_true', help='出现任何 P0 高危项即返回非零退出码')
    ap.add_argument('--json', help='导出完整 JSON 审计报告路径')
    args = ap.parse_args()

    if args.task:
        task_ids = [args.task]
    else:
        pub_ids = sorted(
            d for d in os.listdir(TASKS_DIR)
            if os.path.isdir(os.path.join(TASKS_DIR, d)) and not d.startswith('.')
        ) if os.path.isdir(TASKS_DIR) else []
        priv_ids = sorted(
            d for d in os.listdir(PRIVATE_HELDOUT_DIR)
            if os.path.isdir(os.path.join(PRIVATE_HELDOUT_DIR, d, 'spec')) and not d.startswith('.')
        ) if os.path.isdir(PRIVATE_HELDOUT_DIR) else []
        if args.split == 'public':
            task_ids = pub_ids
        elif args.split == 'demo':
            task_ids = [d for d in pub_ids if os.path.isfile(os.path.join(TASKS_DIR, d, 'demo_eval', 'grade.py'))]
        elif args.split == 'private':
            task_ids = priv_ids
        else:
            task_ids = sorted(set(pub_ids) | set(priv_ids))

    if args.domain:
        filtered = []
        for tid in task_ids:
            _, tdir, _ = _resolve_dirs(tid)
            m = json.loads(_read(os.path.join(tdir, 'task.json')) or '{}')
            if m.get('domain') == args.domain:
                filtered.append(tid)
        task_ids = filtered

    results = [audit_single_task(tid) for tid in task_ids]
    p0_tasks = [r for r in results if r['p0_errors']]
    core_count = sum(1 for r in results if r['uses_core'])
    unified_runner_count = sum(1 for r in results if r['uses_core'] and r.get('raw_subproc_count', 0) == 0)
    alt_ref_count = sum(1 for r in results if r['has_alt_ref'])
    guide_count = sum(1 for r in results if r.get('has_solution_guide'))
    spoiler_tasks = sum(1 for r in results if r.get('spoiler_count', 0) > 0)
    heldout_count = sum(1 for r in results if r['has_heldout_dir'])
    manifest_count = sum(1 for r in results if r.get('has_heldout_manifest'))

    print(f'=== 芯片评测集静态质检报告（共 {len(results)} 题）===')
    print(
        f'验证内核接入: {core_count}/{len(results)} | '
        f'统一 Runner (0 raw subprocess): {unified_runner_count}/{len(results)} | '
        f'无 P0 高危漏洞: {len(results) - len(p0_tasks)}/{len(results)} | '
        f'Dual-Ref: {alt_ref_count}/{len(results)} | '
        f'私有攻略: {guide_count}/{len(results)} | '
        f'待去剧透: {spoiler_tasks}/{len(results)} | '
        f'外置 Heldout: {heldout_count}/{len(results)} (Manifest v2: {manifest_count}/{len(results)})'
    )
    print('-' * 78)
    for r in results:
        status = 'CLEAN' if not r['p0_errors'] else f'P0({len(r["p0_errors"])})'
        core_tag = 'SPEC' if r.get('spec_only') else ('CORE' if r['uses_core'] else 'LEGACY')
        print(
            f"[{status:6s}] [{r.get('split','?'):4s}] [{core_tag:6s}] {r['task_id']:30s} "
            f"neg={r['neg_count']} trace={r['trace_rows']} warn={len(r['p1_warnings'])}"
        )
        for e in r['p0_errors']:
            print(f'    [P0] {e}')
        if args.task:
            for w in r['p1_warnings']:
                print(f'    [P1] {w}')

    if args.json:
        summary = {
            'total_tasks': len(results),
            'core_adopted': core_count,
            'p0_clean_tasks': len(results) - len(p0_tasks),
            'p0_failed_tasks': len(p0_tasks),
            'tasks': results,
        }
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

    if args.strict and p0_tasks:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

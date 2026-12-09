#!/usr/bin/env python3
"""将本仓库任务无损导出为标准 Harbor Framework 任务包（Harbor Task Format）。

导出结构完全符合 Harbor Framework（Terminal-Bench 2.0 / Laude Institute）规范：
    <out_dir>/<task_id>/
      task.toml                  # Harbor 元数据、超时与容器资源配置
      instruction.md             # 给被测模型/Agent 的完整任务指令（不含任何隐藏信息）
      environment/
        Dockerfile               # 基于开源 EDA 基础镜像的沙箱环境
        workspace/               # 题目公开初始文件（starter/、public/、ref/）
      solution/
        solve.sh                 # Oracle 参考解脚本（用于 `harbor run --agent oracle`）
        files/                   # 来自 private/tasks/<id>/reference_solution/
      tests/
        test.sh                  # Fail-Closed 验证器入口 -> 写 /logs/verifier/reward.txt & reward.json
        grader/grade.py          # 本题私有评分器
        task_meta/               # task.json 与 starter/（供 Formal 等题只读引用）
        harness/                 # 自包含的 verifier/ + check_rtl_policy.py + collect.py

注意：导出目录包含 solution/ 与 tests/（属于私有评测资产），切勿提交到公开仓库！

用法：
    python3 harness/export_harbor.py --task c06-multi-frontend-synth --out /tmp/harbor_tasks
    python3 harness/export_harbor.py --all --out /tmp/harbor_tasks --base-image chip-eval-eda:v1.2
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS_DIR = os.path.join(ROOT, 'tasks')
PRIVATE_TASKS_DIR = os.path.join(ROOT, 'private', 'tasks')
PRIVATE_HELDOUT_DIR = os.path.join(ROOT, 'private', 'heldout_tasks')
HARNESS_DIR = os.path.join(ROOT, 'harness')
if HARNESS_DIR not in sys.path:
    sys.path.insert(0, HARNESS_DIR)
from verifier.env_fingerprint import default_eda_image  # noqa: E402


def _resolve_task_dirs(task_id: str) -> tuple[str, str]:
    pub = os.path.join(TASKS_DIR, task_id)
    if os.path.isdir(pub):
        return pub, os.path.join(PRIVATE_TASKS_DIR, task_id)
    held_root = os.path.join(PRIVATE_HELDOUT_DIR, task_id)
    held_spec = os.path.join(held_root, 'spec')
    if os.path.isdir(held_spec):
        return held_spec, held_root
    raise FileNotFoundError(f'任务目录不存在: {task_id}')


def _strip_rtl_comments_in_dir(root_dir: str) -> None:
    """剥离考场工作区 .sv/.v 中的全部 // 与 /* ... */ 注释，保留 (* ... *) 综合属性。"""
    import re
    pat_block = re.compile(r'/\*.*?\*/', re.S)
    pat_line = re.compile(r'//[^\n]*')
    for base, dirs, files in os.walk(root_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__pycache__')
        for fn in sorted(files):
            if not fn.endswith(('.sv', '.v', '.svh', '.vh')):
                continue
            fp = os.path.join(base, fn)
            raw = open(fp, encoding='utf-8', errors='replace').read()
            cleaned = pat_line.sub('', pat_block.sub('', raw))
            with open(fp, 'w', encoding='utf-8', newline='\n') as f:
                f.write(cleaned)


def _copy_tree(src: str, dst: str) -> None:
    if os.path.isdir(src):
        shutil.copytree(
            src,
            dst,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(
                '__pycache__', '*.pyc', '.git', 'sim_build', 'obj_dir',
                '*.vcd', '*.fst', '*.vvp', 'coverage.dat',
                '*.il', '*.smt2', 'status.sqlite',
            ),
        )


def _load_canary_guid() -> str:
    p = os.path.join(ROOT, 'BENCHMARK_CANARY.json')
    if os.path.isfile(p):
        try:
            return str(json.load(open(p, encoding='utf-8')).get('canary_guid', ''))
        except Exception:
            return ''
    return ''


def _render_task_toml(meta: dict, base_image: str) -> str:
    tid = meta['task_id']
    diff = meta.get('difficulty', 'hard')
    track = meta.get('track', 'C')
    kind = meta.get('task_kind', 'from_scratch')
    ver = meta.get('version', '1.0.0')
    tc = meta.get('tool_contract') or {}
    verifier_timeout = int(meta.get('verifier_timeout_sec', tc.get('timeout_sec', 300)))
    agent_timeout = int(meta.get('agent_timeout_sec', 1800))
    hw_domain = meta.get('hardware_domain', meta.get('domain', 'general'))
    weight = float(meta.get('weight', 1.0))
    base_snap = meta.get('base_snapshot', '')
    snap_line = f'base_snapshot = "{base_snap}"\n' if base_snap else ''
    canary_guid = _load_canary_guid()
    canary_line = f'canary_guid = "{canary_guid}"\n' if canary_guid else ''
    return (
        'version = "1.0"\n\n'
        '[metadata]\n'
        f'task_id = "{tid}"\n'
        f'track = "{track}"\n'
        f'task_kind = "{kind}"\n'
        f'difficulty = "{diff}"\n'
        f'weight = {weight}\n'
        f'hardware_domain = "{hw_domain}"\n'
        f'{snap_line}'
        f'{canary_line}'
        f'task_version = "{ver}"\n'
        f'heldout_version = "{meta.get("heldout_version", "v1")}"\n'
        f'tags = ["chip-design", "track-{track.lower()}", "{kind}"]\n\n'
        '[verifier]\n'
        f'timeout_sec = {max(verifier_timeout, 600)}.0\n\n'
        '[agent]\n'
        f'timeout_sec = {max(agent_timeout, 300)}.0\n\n'
        '[environment]\n'
        'build_timeout_sec = 600.0\n'
        'cpus = 4\n'
        'memory_mb = 8192\n'
        'storage_mb = 10240\n'
        f'# docker_image = "{base_image}"\n'
    )


def _render_dockerfile(base_image: str) -> str:
    return (
        f'FROM {base_image}\n'
        'WORKDIR /workspace\n'
        'COPY workspace/ /workspace/\n'
    )


def _render_solve_sh() -> str:
    return (
        '#!/usr/bin/env bash\n'
        'set -euo pipefail\n'
        'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
        'mkdir -p /workspace\n'
        'cp -r "${SCRIPT_DIR}/files/." /workspace/\n'
    )


def _render_test_sh(task_id: str) -> str:
    return f"""#!/usr/bin/env bash
set -uo pipefail

# Harbor 标准验证器入口（Fail-Closed：默认先写 0，仅在明确 PASS 后写 1）
REWARD_DIR="${{HARBOR_REWARD_DIR:-/logs/verifier}}"
SUBMISSION_DIR="${{HARBOR_WORKSPACE:-/workspace}}"
TESTS_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"

mkdir -p "${{REWARD_DIR}}"
echo "0" > "${{REWARD_DIR}}/reward.txt"

export PYTHONPATH="${{TESTS_DIR}}/harness:${{PYTHONPATH:-}}"
export PATH="/usr/local/bin:/opt/oss-cad-suite/bin:${{PATH}}"

REPORT_JSON="${{REWARD_DIR}}/eval_report.json"

# 零信任预检：拦截 /workspace 越界软链、FIFO/设备特殊文件，并校验只读 task_meta 完整性
python3 - "${{SUBMISSION_DIR}}" "${{TESTS_DIR}}/task_meta" "${{REPORT_JSON}}" "${{REWARD_DIR}}" "{task_id}" <<'ZT_PY'
import hashlib
import json
import os
import sys
from verifier import FailureCategory, Scoreboard, check_submission_tree_safety, write_harbor_reward

sub_dir, meta_dir, report_json, reward_dir, tid = sys.argv[1:6]
errs = check_submission_tree_safety(sub_dir)

lock_p = os.path.join(meta_dir, '.readonly_sha256.json')
if os.path.isfile(lock_p):
    expected = json.load(open(lock_p, encoding='utf-8'))
    for rel, exp_h in sorted(expected.items()):
        fp = os.path.join(meta_dir, rel)
        if not os.path.isfile(fp) or os.path.islink(fp):
            errs.append(f'只读契约文件缺失或被替换为软链: {{rel}}')
        else:
            got_h = hashlib.sha256(open(fp, 'rb').read()).hexdigest()
            if got_h != exp_h:
                errs.append(f'只读契约文件被篡改: {{rel}}')

if errs:
    sb = Scoreboard(tid)
    rep = sb.fail_early(FailureCategory.POLICY_VIOLATION, '; '.join(errs), 'G0_zero_trust_workspace')
    write_harbor_reward(rep, reward_dir)
    sys.exit(97)
ZT_PY
ZT_RC=$?
if [ "${{ZT_RC}}" -ne 0 ]; then
  exit 1
fi

python3 "${{TESTS_DIR}}/grader/grade.py" \\
  --submission "${{SUBMISSION_DIR}}" \\
  --task-dir "${{TESTS_DIR}}/task_meta" \\
  --private-dir "${{TESTS_DIR}}" \\
  --out "${{REPORT_JSON}}"
RC=$?

python3 - "${{REPORT_JSON}}" "${{REWARD_DIR}}" <<'PY'
import json
import os
import sys

report_path, reward_dir = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(report_path)), ''))
passed = False
score = 0.0
reward = 0.0
cat = 'grader_error'
metrics = {{}}

if os.path.isfile(report_path):
    with open(report_path, encoding='utf-8') as f:
        rep = json.load(f)
    passed = bool(rep.get('passed'))
    score = float(rep.get('score', 0.0))
    reward = float(rep.get('reward', score / 100.0 if passed else 0.0))
    cat = rep.get('failure_category', 'pass' if passed else 'func_mismatch')
    metrics = rep.get('metrics') or {{}}

txt = '1' if passed and reward >= 1.0 else ('0' if not passed else f'{{reward:.4f}}')
with open(os.path.join(reward_dir, 'reward.txt'), 'w', encoding='utf-8') as f:
    f.write(txt + '\\n')

rjson = {{
    'reward': reward if passed else 0.0,
    'passed': 1 if passed else 0,
    'score': score if passed else 0.0,
}}
for k, v in metrics.items():
    if isinstance(v, bool):
        rjson[f'metric_{{k}}'] = int(v)
    elif isinstance(v, (int, float)):
        rjson[f'metric_{{k}}'] = v
with open(os.path.join(reward_dir, 'reward.json'), 'w', encoding='utf-8') as f:
    json.dump(rjson, f, ensure_ascii=False, indent=2)
PY

exit ${{RC}}
"""


def export_harbor_task(
    task_id: str,
    out_root: str,
    base_image: str | None = None,
    *,
    use_demo: bool = False,
) -> str:
    base_image = base_image or default_eda_image()
    tdir, pdir = _resolve_task_dirs(task_id)
    with open(os.path.join(tdir, 'task.json'), encoding='utf-8') as f:
        meta = json.load(f)
    if meta.get('task_kind') == 'end_to_end':
        raise ValueError(f'端到端整芯任务 {task_id} 请使用专用 ORFS 容器模板导出')

    priv_grader = os.path.join(pdir, 'grader', 'grade.py')
    demo_dir = os.path.join(tdir, 'demo_eval')
    demo_grader = os.path.join(demo_dir, 'grade.py')
    if use_demo or (not os.path.isfile(priv_grader) and os.path.isfile(demo_grader)):
        if not os.path.isfile(demo_grader):
            raise FileNotFoundError(f'任务 {task_id} 不是 Public Demo 题（缺少 {demo_grader}）')
        grader_src = demo_grader
        ref_sol_src = os.path.join(demo_dir, 'sample_solution')
        eval_assets_root = demo_dir
    elif os.path.isfile(priv_grader):
        grader_src = priv_grader
        ref_sol_src = os.path.join(pdir, 'reference_solution')
        eval_assets_root = pdir
    else:
        raise FileNotFoundError(
            f'缺少私有评分器: {priv_grader}（未挂载 private/ 时可导出 7 道 Public Demo 题体验 Harbor 闭环，'
            f'或运行 bash harness/export_task.sh {task_id} <out_dir> 导出公开考场包）'
        )

    dst = os.path.join(out_root, task_id)
    if os.path.exists(dst):
        shutil.rmtree(dst)
    os.makedirs(dst, exist_ok=True)

    # 1. task.toml
    with open(os.path.join(dst, 'task.toml'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_render_task_toml(meta, base_image))

    # 2. instruction.md（合并 task.md + acceptance.md，供 Agent 在 /workspace 中作业）
    task_md = open(os.path.join(tdir, 'task.md'), encoding='utf-8').read().strip()
    acc_md = open(os.path.join(tdir, 'acceptance.md'), encoding='utf-8').read().strip()
    agent_timeout = max(int(meta.get('agent_timeout_sec', 1800)), 300)
    uses_rtl_subdir = bool(meta.get('base_snapshot')) or str(meta.get('entrypoint', '')).startswith('rtl/')
    ws_hint = (
        '- 本任务采用多模块代码库布局，请直接在 `/workspace/rtl/` 目录下原地修复并保留完整的模块文件结构。\n'
        if uses_rtl_subdir
        else '- 请将所有交付文件直接生成在 `/workspace` 目录下（与题目要求的交付文件名保持一致）。\n'
    )
    timeout_hint = (
        f'- **限时与落盘提示**：本题容器执行硬限时为 **`{agent_timeout} 秒`（约 {agent_timeout // 60} 分钟）**，到时容器将立即终止并对当前目标交付目录直接执行验收评分。请务必**尽早将首个可通过基础功能与语法门禁的版本落盘至上述交付路径**，随后再原地迭代优化 PPA 或边界条件，避免仅在临时草稿目录推演导致超时空交卷。\n'
    )
    policy_hint = (
        '- **静态与防作弊红线**：交付 RTL 源码严禁插入 `verilator lint_off` 屏蔽硬件缺陷类告警（如 `ALL`、`LATCH`、`NOLATCH`、`MULTIDRIVEN`、`UNOPTFLAT`、`BLKSEQ`、`COMBDLY`、`IMPLICIT`、`ALWCOMBORDER`、`INFINITELOOP`、`SHORTCIRCUIT` 等）；Python 验证/测试交付物严禁使用 `exec` / `eval` / `compile` / `__import__` 或导入 `importlib` / `marshal` / `pickle` / `ctypes` / `subprocess` 等动态执行与进程逃逸手段绕过静态 AST 审查。\n'
    )
    inst = (
        f'{task_md}\n\n---\n\n'
        f'## 验收标准（Acceptance Criteria）\n\n{acc_md}\n\n---\n\n'
        '## 运行目录说明（Harbor Workspace）\n\n'
        f'{ws_hint}'
        f'{timeout_hint}'
        f'{policy_hint}'
    )
    with open(os.path.join(dst, 'instruction.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(inst)

    # 3. environment/（如声明 base_snapshot，先装配不可变硬件底座快照，再叠加公开 starter/public/ref/overlay）
    env_dir = os.path.join(dst, 'environment')
    ws_dir = os.path.join(env_dir, 'workspace')
    os.makedirs(ws_dir, exist_ok=True)
    with open(os.path.join(env_dir, 'Dockerfile'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(_render_dockerfile(base_image))
    base_snap = meta.get('base_snapshot')
    if base_snap:
        parts = [p for p in str(base_snap).strip('/').split('/') if p]
        if len(parts) != 2:
            raise ValueError(f'非法 base_snapshot 格式（需 <hardware_domain>/<snapshot_ver>）: {base_snap!r}')
        snap_src = os.path.join(ROOT, 'platforms', parts[0], 'snapshots', parts[1])
        if not os.path.isdir(snap_src):
            raise FileNotFoundError(f'硬件底座快照不存在: {snap_src}')
        _copy_tree(snap_src, ws_dir)
        manifest_in_ws = os.path.join(ws_dir, 'MANIFEST.sha256')
        if os.path.isfile(manifest_in_ws):
            os.remove(manifest_in_ws)
    for pub_sub in ('starter', 'public', 'ref'):
        src_sub = os.path.join(tdir, pub_sub)
        if os.path.isdir(src_sub):
            _copy_tree(src_sub, os.path.join(ws_dir, pub_sub))
    overlay_dir = os.path.join(tdir, 'overlay')
    if os.path.isdir(overlay_dir):
        _copy_tree(overlay_dir, ws_dir)
    if meta.get('strip_comments'):
        _strip_rtl_comments_in_dir(ws_dir)

    # 4. solution/（Oracle 参考解 + 私有 solution_guide.md，对被测模型 100% 不可见）
    sol_dir = os.path.join(dst, 'solution')
    os.makedirs(sol_dir, exist_ok=True)
    solve_sh = os.path.join(sol_dir, 'solve.sh')
    with open(solve_sh, 'w', encoding='utf-8', newline='\n') as f:
        f.write(_render_solve_sh())
    os.chmod(solve_sh, os.stat(solve_sh).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    _copy_tree(ref_sol_src, os.path.join(sol_dir, 'files'))
    sol_guide = os.path.join(eval_assets_root, 'solution_guide.md')
    if os.path.isfile(sol_guide):
        shutil.copy2(sol_guide, os.path.join(sol_dir, 'solution_guide.md'))

    # 5. tests/（自包含验证器包：grader + rubric + verifier 内核 + 只读 task_meta）
    tests_dir = os.path.join(dst, 'tests')
    os.makedirs(os.path.join(tests_dir, 'grader'), exist_ok=True)
    os.makedirs(os.path.join(tests_dir, 'task_meta'), exist_ok=True)
    os.makedirs(os.path.join(tests_dir, 'harness', 'sim'), exist_ok=True)
    os.makedirs(os.path.join(tests_dir, 'harness', 'metrics'), exist_ok=True)
    os.makedirs(os.path.join(tests_dir, 'harness', 'pnr'), exist_ok=True)

    test_sh = os.path.join(tests_dir, 'test.sh')
    with open(test_sh, 'w', encoding='utf-8', newline='\n') as f:
        f.write(_render_test_sh(task_id))
    os.chmod(test_sh, os.stat(test_sh).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    shutil.copy2(grader_src, os.path.join(tests_dir, 'grader', 'grade.py'))
    rubric_md = os.path.join(eval_assets_root, 'grader', 'rubric.md')
    if os.path.isfile(rubric_md):
        shutil.copy2(rubric_md, os.path.join(tests_dir, 'rubric.md'))
    for priv_sub in ('heldout', 'vip', 'mutants'):
        if os.path.isdir(os.path.join(eval_assets_root, priv_sub)):
            _copy_tree(os.path.join(eval_assets_root, priv_sub), os.path.join(tests_dir, priv_sub))

    shutil.copy2(os.path.join(tdir, 'task.json'), os.path.join(tests_dir, 'task_meta', 'task.json'))
    for pub_sub in ('starter', 'public', 'ref'):
        src_sub = os.path.join(tdir, pub_sub)
        if os.path.isdir(src_sub):
            _copy_tree(src_sub, os.path.join(tests_dir, 'task_meta', pub_sub))

    # 写入只读契约目录 SHA-256 完整性清单
    meta_root = os.path.join(tests_dir, 'task_meta')
    meta_hashes: dict[str, str] = {}
    for cur_b, cur_ds, cur_fs in os.walk(meta_root):
        cur_ds[:] = sorted(cur_ds)
        for fn in sorted(cur_fs):
            if fn == '.readonly_sha256.json':
                continue
            fp = os.path.join(cur_b, fn)
            rel_p = os.path.relpath(fp, meta_root).replace('\\', '/')
            meta_hashes[rel_p] = hashlib.sha256(open(fp, 'rb').read()).hexdigest()
    with open(os.path.join(meta_root, '.readonly_sha256.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(meta_hashes, f, ensure_ascii=False, indent=2)
        f.write('\n')

    _copy_tree(os.path.join(HARNESS_DIR, 'verifier'), os.path.join(tests_dir, 'harness', 'verifier'))
    shutil.copy2(
        os.path.join(HARNESS_DIR, 'sim', 'check_rtl_policy.py'),
        os.path.join(tests_dir, 'harness', 'sim', 'check_rtl_policy.py'),
    )
    if os.path.isdir(os.path.join(HARNESS_DIR, 'sim', 'models')):
        _copy_tree(
            os.path.join(HARNESS_DIR, 'sim', 'models'),
            os.path.join(tests_dir, 'harness', 'sim', 'models'),
        )
    shutil.copy2(
        os.path.join(HARNESS_DIR, 'metrics', 'collect.py'),
        os.path.join(tests_dir, 'harness', 'metrics', 'collect.py'),
    )
    if os.path.isfile(os.path.join(HARNESS_DIR, 'pnr', 'macros_gen.py')):
        shutil.copy2(
            os.path.join(HARNESS_DIR, 'pnr', 'macros_gen.py'),
            os.path.join(tests_dir, 'harness', 'pnr', 'macros_gen.py'),
        )

    return dst


def main() -> int:
    ap = argparse.ArgumentParser(description='导出标准 Harbor Framework 任务包')
    ap.add_argument('--task', help='指定单个 task_id')
    ap.add_argument('--all', action='store_true', help='导出所有可用独立任务')
    ap.add_argument('--demo', action='store_true', help='强制使用公开 demo_eval/ 评分器与示例解导出（仅限 7 道 Public Demo 题）')
    ap.add_argument('--split', default='all', choices=['public', 'demo', 'private', 'all'],
                    help='--all 模式下的导出范围（默认 all；未挂载 private/ 时自动导出可运行的 Public Demo 题）')
    ap.add_argument('--domain', help='按芯片领域 domain 过滤导出任务')
    ap.add_argument('--out', required=True, help='输出根目录（切勿指向公开仓库路径）')
    ap.add_argument('--base-image', default=default_eda_image(), help='Dockerfile 基础 EDA 镜像名（默认读取 docker/env_lock.json）')
    args = ap.parse_args()

    out_abs = os.path.abspath(args.out)
    if out_abs.startswith(os.path.abspath(ROOT)) and not out_abs.startswith(os.path.join(os.path.abspath(ROOT), 'private')):
        print('安全错误：严禁将包含 solution/ 与 tests/ 的 Harbor 任务包导出到公开仓库目录下！', file=sys.stderr)
        return 1

    if args.task:
        targets = [args.task]
    elif args.all:
        def _is_standalone(tdir: str, pdir: str) -> bool:
            tj = os.path.join(tdir, 'task.json')
            has_priv = os.path.isfile(os.path.join(pdir, 'grader', 'grade.py'))
            has_demo = os.path.isfile(os.path.join(tdir, 'demo_eval', 'grade.py'))
            if not os.path.isfile(tj):
                return False
            if args.demo or args.split == 'demo':
                if not has_demo:
                    return False
            elif not (has_priv or has_demo):
                return False
            with open(tj, encoding='utf-8') as f:
                m = json.load(f)
            if m.get('task_kind') == 'end_to_end':
                return False
            if args.domain and m.get('domain') != args.domain:
                return False
            return True

        pub_targets = [
            d for d in sorted(os.listdir(TASKS_DIR))
            if os.path.isdir(os.path.join(TASKS_DIR, d))
            and _is_standalone(os.path.join(TASKS_DIR, d), os.path.join(PRIVATE_TASKS_DIR, d))
        ] if os.path.isdir(TASKS_DIR) else []
        priv_targets = [
            d for d in sorted(os.listdir(PRIVATE_HELDOUT_DIR))
            if os.path.isdir(os.path.join(PRIVATE_HELDOUT_DIR, d, 'spec'))
            and _is_standalone(os.path.join(PRIVATE_HELDOUT_DIR, d, 'spec'), os.path.join(PRIVATE_HELDOUT_DIR, d))
        ] if os.path.isdir(PRIVATE_HELDOUT_DIR) else []
        if args.split in ('public', 'demo') or args.demo:
            targets = pub_targets
        elif args.split == 'private':
            targets = priv_targets
        else:
            targets = sorted(set(pub_targets) | set(priv_targets))
    else:
        ap.error('必须指定 --task <id> 或 --all')
        return 1

    for tid in targets:
        dst = export_harbor_task(tid, out_abs, args.base_image, use_demo=args.demo)
        print(f'[HARBOR] {tid:30s} -> {dst}')
    print(f'完成导出 {len(targets)} 个 Harbor 任务包至 {out_abs}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

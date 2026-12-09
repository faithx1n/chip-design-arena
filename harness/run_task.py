#!/usr/bin/env python3
"""Chip Design Arena 统一任务发现、Schema 校验、评分调度与自检引擎。

支持三层数据集切分：
  - public_demo     : 公开仓 tasks/<id>/（附 demo_eval/，无需私有仓即可一键跑通闭环）
  - public          : 公开仓 tasks/<id>/ + 私有仓 private/tasks/<id>/
  - private_heldout : 全隐藏盲测集 private/heldout_tasks/<id>/（连题面亦在私有仓）

用法：
    python3 harness/run_task.py --list [--split public|demo|private|all]
    python3 harness/run_task.py --validate [--split public|demo|private|all]
    python3 harness/run_task.py --demo-self-test [--task <task_id>]
    python3 harness/run_task.py --self-test [--split public|private|all] [--task <task_id>]
    python3 harness/run_task.py --task a04-fp8-e4m3-codec --submission /path/to/sub [--demo] [--out metrics.json]
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 确保非登录 shell 下也能找到 oss-cad-suite（追加到 PATH 末尾，避免覆盖 /usr/local/bin 的 cocotb-config / verilator）
for _tool_bin in ('/usr/local/bin', '/opt/oss-cad-suite/bin'):
    if os.path.isdir(_tool_bin) and _tool_bin not in os.environ.get('PATH', '').split(os.pathsep):
        os.environ['PATH'] = os.environ.get('PATH', '') + os.pathsep + _tool_bin

TASKS_DIR = os.path.join(ROOT, 'tasks')
PRIVATE_TASKS_DIR = os.path.join(ROOT, 'private', 'tasks')
if os.path.join(ROOT, 'harness') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'harness'))
from verifier.env_fingerprint import (  # noqa: E402
    collect_env_fingerprint,
    default_eda_image,
    verify_env_against_lock,
)
PRIVATE_HELDOUT_DIR = os.path.join(ROOT, 'private', 'heldout_tasks')

VALID_TRACKS = {'A', 'B', 'C', 'D', 'E', 'F', 'H'}
VALID_DOMAINS = {
    'ai_accelerator',
    'arithmetic_dsp',
    'memory_subsystem',
    'interconnect_streaming',
    'eda_verification',
    'cpu_riscv',
    'noc_router',
    'crypto_security',
    'codec_signal',
    'general_rtl',
}
VALID_KINDS = {
    'spec_audit', 'modeling', 'from_scratch', 'verification',
    'formal', 'pnr_closure', 'refactor', 'debug', 'end_to_end',
}
VALID_DIFFICULTIES = {'easy', 'medium', 'hard'}
DIFFICULTY_WEIGHTS = {'easy': 1.0, 'medium': 2.0, 'hard': 3.0}
VALID_SPLITS = {'public_demo', 'public', 'private_heldout'}
REQUIRED_JSON_FIELDS = {
    'task_id', 'track', 'title', 'version', 'difficulty',
    'task_kind', 'gates', 'heldout_version', 'weight', 'split',
}
REQUIRED_DOCS = ('task.json', 'task.md', 'acceptance.md', 'traceability.md')


def resolve_task_paths(task_id: str) -> tuple[str, str, str]:
    """解析任务路径，返回 (split, task_dir, private_dir)。"""
    pub_dir = os.path.join(TASKS_DIR, task_id)
    if os.path.isdir(pub_dir):
        split = 'public_demo' if os.path.isfile(os.path.join(pub_dir, 'demo_eval', 'grade.py')) else 'public'
        return split, pub_dir, os.path.join(PRIVATE_TASKS_DIR, task_id)

    held_root = os.path.join(PRIVATE_HELDOUT_DIR, task_id)
    held_spec = os.path.join(held_root, 'spec')
    if os.path.isdir(held_spec):
        return 'private_heldout', held_spec, held_root

    raise FileNotFoundError(f'找不到任务: {task_id}（检查 tasks/ 与 private/heldout_tasks/）')


def discover_tasks(split: str = 'public') -> list[str]:
    pub: list[str] = []
    if os.path.isdir(TASKS_DIR):
        for name in sorted(os.listdir(TASKS_DIR)):
            tdir = os.path.join(TASKS_DIR, name)
            if os.path.isdir(tdir) and not name.startswith('.'):
                pub.append(name)

    if split == 'demo':
        return [t for t in pub if os.path.isfile(os.path.join(TASKS_DIR, t, 'demo_eval', 'grade.py'))]
    if split == 'public':
        return pub

    priv: list[str] = []
    if os.path.isdir(PRIVATE_HELDOUT_DIR):
        for name in sorted(os.listdir(PRIVATE_HELDOUT_DIR)):
            sdir = os.path.join(PRIVATE_HELDOUT_DIR, name, 'spec')
            if os.path.isdir(sdir) and not name.startswith('.'):
                priv.append(name)

    if split == 'private':
        return priv
    if split == 'all':
        return sorted(set(pub) | set(priv))
    raise ValueError(f'未知 split: {split}')


def load_task_meta(task_id: str) -> dict:
    _, tdir, _ = resolve_task_paths(task_id)
    p = os.path.join(tdir, 'task.json')
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def validate_task(task_id: str) -> list[str]:
    errs: list[str] = []
    try:
        split, tdir, pdir = resolve_task_paths(task_id)
    except FileNotFoundError as exc:
        return [str(exc)]

    for fn in REQUIRED_DOCS:
        fp = os.path.join(tdir, fn)
        if not os.path.isfile(fp):
            errs.append(f'{task_id}: 缺少必需文件 {fn}')
    if errs:
        return errs

    try:
        meta = load_task_meta(task_id)
    except Exception as exc:
        return [f'{task_id}: task.json 解析失败: {exc}']

    missing = REQUIRED_JSON_FIELDS - set(meta.keys())
    if missing:
        errs.append(f'{task_id}: task.json 缺少字段 {sorted(missing)}')
    if meta.get('task_id') != task_id:
        errs.append(f'{task_id}: task.json 中 task_id={meta.get("task_id")!r} 与目录名不一致')
    if meta.get('track') not in VALID_TRACKS:
        errs.append(f'{task_id}: 非法 track={meta.get("track")!r}')
    if 'domain' in meta and meta['domain'] not in VALID_DOMAINS:
        errs.append(f'{task_id}: 非法 domain={meta["domain"]!r}')
    if meta.get('task_kind') not in VALID_KINDS:
        errs.append(f'{task_id}: 非法 task_kind={meta.get("task_kind")!r}')
    if meta.get('difficulty') not in VALID_DIFFICULTIES:
        errs.append(f'{task_id}: 非法 difficulty={meta.get("difficulty")!r}')
    if meta.get('split') not in VALID_SPLITS:
        errs.append(f'{task_id}: 非法 split={meta.get("split")!r}')
    elif meta.get('split') != split:
        errs.append(f'{task_id}: task.json split={meta.get("split")!r} 与实际目录切分 {split!r} 不一致')
    w = meta.get('weight')
    if not isinstance(w, (int, float)) or isinstance(w, bool) or w <= 0:
        errs.append(f'{task_id}: 非法 weight={w!r}（必须为正数）')
    elif meta.get('difficulty') in DIFFICULTY_WEIGHTS and float(w) != DIFFICULTY_WEIGHTS[meta['difficulty']]:
        errs.append(f'{task_id}: difficulty={meta["difficulty"]!r} 对应标准权重应为 {DIFFICULTY_WEIGHTS[meta["difficulty"]]}，实为 {w!r}')
    if not isinstance(meta.get('gates'), list) or not meta['gates']:
        errs.append(f'{task_id}: gates 必须为非空列表')

    starter_rel = meta.get('starter_dir')
    if starter_rel:
        if not os.path.isdir(os.path.join(tdir, starter_rel)):
            errs.append(f'{task_id}: 声明的 starter_dir={starter_rel!r} 不存在')

    # 检查不应混入公开目录的隐藏目录名
    if split != 'private_heldout':
        for forbidden in ('heldout', 'vip', 'reference_rtl', 'mutants', 'grading', 'grader'):
            if os.path.exists(os.path.join(tdir, forbidden)):
                errs.append(f'{task_id}: 安全违例！公开任务目录包含隐藏子目录 {forbidden}/')

    # 公开 Demo 题检查 demo_eval 完整性
    if split == 'public_demo':
        demo_dir = os.path.join(tdir, 'demo_eval')
        if not os.path.isfile(os.path.join(demo_dir, 'grade.py')):
            errs.append(f'{task_id}: public_demo 缺少 demo_eval/grade.py')
        if not os.path.isdir(os.path.join(demo_dir, 'sample_solution')):
            errs.append(f'{task_id}: public_demo 缺少 demo_eval/sample_solution/')
        neg_demo = os.path.join(demo_dir, 'sample_negatives')
        if not os.path.isdir(neg_demo) or not os.listdir(neg_demo):
            errs.append(f'{task_id}: public_demo 缺少 demo_eval/sample_negatives/')

    # 检查对应的私有评分器（如果 private/ 已挂载或是 private_heldout 题）
    private_mounted = os.path.isdir(PRIVATE_TASKS_DIR) or split == 'private_heldout'
    if private_mounted:
        if not os.path.isdir(pdir):
            errs.append(f'{task_id}: 私有目录不存在 {pdir}')
        elif meta.get('task_kind') != 'end_to_end':
            grader_py = os.path.join(pdir, 'grader', 'grade.py')
            ref_dir = os.path.join(pdir, 'reference_solution')
            neg_dir = os.path.join(pdir, 'negative_solutions')
            if not os.path.isfile(grader_py):
                errs.append(f'{task_id}: 缺少私有评分器 {grader_py}')
            if not os.path.isdir(ref_dir):
                errs.append(f'{task_id}: 缺少参考解目录 {ref_dir}')
            if not os.path.isdir(neg_dir) or not os.listdir(neg_dir):
                errs.append(f'{task_id}: 缺少负例/变异解目录（无法自证评分器严格性）{neg_dir}')

    return errs


def grade_standalone_task(task_id: str, submission_dir: str, out_json: str | None = None,
                          eval_mode: str = 'clean_sandbox',
                          use_container: bool = False,
                          docker_image: str | None = None,
                          harbor_reward_dir: str | None = None,
                          use_demo: bool = False) -> tuple[int, dict]:
    docker_image = docker_image or default_eda_image()
    split, tdir, pdir = resolve_task_paths(task_id)

    priv_grader = os.path.join(pdir, 'grader', 'grade.py')
    demo_dir = os.path.join(tdir, 'demo_eval')
    demo_grader = os.path.join(demo_dir, 'grade.py')

    if use_demo or (not os.path.isfile(priv_grader) and os.path.isfile(demo_grader)):
        grader_py = demo_grader
        effective_priv_dir = demo_dir
        effective_mode = 'public_demo' if eval_mode == 'clean_sandbox' else eval_mode
    elif os.path.isfile(priv_grader):
        grader_py = priv_grader
        effective_priv_dir = pdir
        effective_mode = eval_mode
    else:
        raise FileNotFoundError(f'找不到评分器: {priv_grader}（也无公开 demo_eval/grade.py）')

    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix=f'grade_{task_id}_') as tmp:
        res_path = out_json or os.path.join(tmp, 'result.json')
        os.makedirs(os.path.dirname(os.path.abspath(res_path)), exist_ok=True)
        run_env = dict(os.environ)
        harness_path = os.path.join(ROOT, 'harness')
        prev_pp = run_env.get('PYTHONPATH', '')
        if harness_path not in prev_pp.split(os.pathsep):
            run_env['PYTHONPATH'] = f'{harness_path}{os.pathsep}{prev_pp}' if prev_pp else harness_path

        if use_container:
            out_dir = os.path.dirname(os.path.abspath(res_path))
            out_name = os.path.basename(res_path)
            grader_rel = os.path.relpath(grader_py, effective_priv_dir).replace('\\', '/')
            cmd = [
                'docker', 'run', '--rm',
                '--network', 'none',
                '--memory', '8g',
                '--cpus', '4',
            ]
            if hasattr(os, 'getuid') and hasattr(os, 'getgid'):
                cmd.extend(['-u', f'{os.getuid()}:{os.getgid()}', '-e', 'HOME=/tmp'])
            cmd.extend([
                '-v', f'{os.path.abspath(submission_dir)}:/submission:ro',
                '-v', f'{os.path.abspath(tdir)}:/task:ro',
                '-v', f'{os.path.abspath(effective_priv_dir)}:/private:ro',
                '-v', f'{harness_path}:/harness:ro',
                '-v', f'{out_dir}:/out:rw',
                '-e', 'PYTHONPATH=/harness',
                docker_image,
                'python3', f'/private/{grader_rel}',
                '--submission', '/submission',
                '--task-dir', '/task',
                '--private-dir', '/private',
                '--out', f'/out/{out_name}',
            ])
        else:
            cmd = [
                sys.executable, grader_py,
                '--submission', os.path.abspath(submission_dir),
                '--task-dir', os.path.abspath(tdir),
                '--private-dir', os.path.abspath(effective_priv_dir),
                '--out', os.path.abspath(res_path),
            ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, env=run_env)
        except FileNotFoundError as exc:
            elapsed = round(time.monotonic() - t0, 3)
            data = {
                'task': task_id,
                'split': split,
                'passed': False,
                'score': 0.0,
                'reward': 0.0,
                'failure_category': 'grader_error',
                'errors': [f'容器/运行器命令不可用（Fail-Closed，绝不静默降级）: {exc}'],
                'eval_mode': 'container_sandbox' if use_container else effective_mode,
                'wall_clock_sec': elapsed,
            }
            if harbor_reward_dir:
                sys.path.insert(0, harness_path)
                from verifier import write_harbor_reward
                write_harbor_reward(data, harbor_reward_dir)
            return 1, data

        elapsed = round(time.monotonic() - t0, 3)

        if os.path.isfile(res_path):
            with open(res_path, encoding='utf-8') as f:
                data = json.load(f)
        else:
            data = {
                'task': task_id,
                'passed': False,
                'score': 0.0,
                'reward': 0.0,
                'failure_category': 'grader_error',
                'stdout': proc.stdout[-2000:],
                'stderr': proc.stderr[-2000:],
            }
        data['split'] = split
        data['eval_mode'] = 'container_sandbox' if use_container else effective_mode
        data['wall_clock_sec'] = elapsed
        if use_container:
            data['env_fingerprint'] = {
                'in_container': True,
                'docker_image': docker_image,
                'env_lock_version': collect_env_fingerprint().get('env_lock_version', 'unknown'),
            }
        else:
            data['env_fingerprint'] = collect_env_fingerprint()
        if out_json:
            with open(out_json, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        if harbor_reward_dir:
            sys.path.insert(0, harness_path)
            from verifier import write_harbor_reward
            write_harbor_reward(data, harbor_reward_dir)
        return proc.returncode, data


def run_self_test(task_ids: list[str], use_demo: bool = False) -> int:
    """芯片评测集核心纪律（ChipAgents / Anthropic）：
    对每道独立任务同时验证：
      1) reference_solution 必须 PASS（无假阴性）
      2) negative_solutions/* 中每一个故意错误解都必须 FAIL（无假阳性 / 防虚假通过）
    """
    any_err = 0
    for tid in task_ids:
        meta = load_task_meta(tid)
        if meta.get('task_kind') == 'end_to_end':
            print(f'[SKIP] {tid}（端到端整芯任务请使用对应的端到端仿真/故障注入设计/PnR 流水线自检）')
            continue
        split, tdir, pdir = resolve_task_paths(tid)
        if use_demo:
            demo_dir = os.path.join(tdir, 'demo_eval')
            ref_dir = os.path.join(demo_dir, 'sample_solution')
            neg_root = os.path.join(demo_dir, 'sample_negatives')
            alt_ref_dir = ''
        else:
            ref_dir = os.path.join(pdir, 'reference_solution')
            neg_root = os.path.join(pdir, 'negative_solutions')
            alt_ref_dir = os.path.join(pdir, 'alt_reference')

        rc, res = grade_standalone_task(tid, ref_dir, use_demo=use_demo)
        ok_ref = (rc == 0 and res.get('passed') is True)
        tag = 'DEMO-REF' if use_demo else ('PRIV-REF' if split == 'private_heldout' else 'REF ')
        print(f'[{tag:8s}] {tid:30s} -> {"PASS" if ok_ref else "FAIL"} (score={res.get("score")}, {res.get("wall_clock_sec")}s)')
        if not ok_ref:
            print('       detail:', json.dumps(res, ensure_ascii=False)[:400])
            any_err = 1

        if alt_ref_dir and os.path.isdir(alt_ref_dir):
            arc, ares = grade_standalone_task(tid, alt_ref_dir, use_demo=use_demo)
            ok_alt = (arc == 0 and ares.get('passed') is True)
            print(f'[ALT     ] {tid:30s} -> {"PASS" if ok_alt else "FAIL"} (Dual-Ref score={ares.get("score")}, {ares.get("wall_clock_sec")}s)')
            if not ok_alt:
                print('       detail:', json.dumps(ares, ensure_ascii=False)[:400])
                any_err = 1

        for neg_name in sorted(os.listdir(neg_root)):
            neg_path = os.path.join(neg_root, neg_name)
            if not os.path.isdir(neg_path):
                continue
            nrc, nres = grade_standalone_task(tid, neg_path, use_demo=use_demo)
            caught = (nrc != 0 or nres.get('passed') is False)
            cat = nres.get('failure_category', '-')
            ntag = 'DEMO-NEG' if use_demo else 'NEG '
            print(f'[{ntag:8s}] {tid:30s} / {neg_name:26s} -> {"CAUGHT" if caught else "ESCAPED!"} (cat={cat})')
            if not caught:
                print('       ESCAPED detail:', json.dumps(nres, ensure_ascii=False)[:400])
                any_err = 1
    return any_err


def main() -> int:
    ap = argparse.ArgumentParser(description='Chip Design Arena 统一任务管理工具')
    ap.add_argument('--list', action='store_true', help='列出任务')
    ap.add_argument('--validate', action='store_true', help='校验任务目录与 task.json 契约')
    ap.add_argument('--self-test', action='store_true', help='对独立任务执行参考解 PASS + 负例全部检出自检（需挂载 private/）')
    ap.add_argument('--demo-self-test', action='store_true', help='无需私有仓，运行 7 道公开 Demo 题全赛道闭环自检')
    ap.add_argument('--split', default='public', choices=['public', 'demo', 'private', 'all'],
                    help='任务切分范围（默认 public；含 private/ 时可用 private 或 all）')
    ap.add_argument('--domain', choices=sorted(VALID_DOMAINS), help='按芯片领域 domain 过滤任务')
    ap.add_argument('--track', choices=sorted(VALID_TRACKS), help='按能力赛道 A–F, H 过滤任务')
    ap.add_argument('--task', help='指定单个任务 ID（自动搜索公开与私有目录）')
    ap.add_argument('--submission', help='待评分的提交目录')
    ap.add_argument('--demo', action='store_true', help='使用公开 demo_eval 评分器（仅限 public_demo 题）')
    ap.add_argument('--out', help='输出 metrics.json 路径')
    ap.add_argument('--eval-mode', default='clean_sandbox', choices=['pilot_shared_repo', 'clean_sandbox'])
    ap.add_argument('--container', action='store_true', help='启用断网只读 Docker 容器打榜隔离模式（Fail-Closed）')
    ap.add_argument('--docker-image', default=default_eda_image(), help='--container 模式使用的 EDA 镜像名（默认读取 docker/env_lock.json）')
    ap.add_argument('--strict-env', action='store_true', help='评分前强制校验本机工具链与 docker/env_lock.json 完全一致')
    ap.add_argument('--harbor-reward-dir', help='同步输出 Harbor 标准 reward.txt 与 reward.json 到指定目录')
    args = ap.parse_args()

    if args.strict_env and not args.container:
        env_ok, env_mismatches, _ = verify_env_against_lock()
        if not env_ok:
            print('[ERR] --strict-env 环境锁版本校验失败，拒绝执行评分：', file=sys.stderr)
            for m in env_mismatches:
                print('  -', m, file=sys.stderr)
            return 2

    all_tasks = discover_tasks(args.split)
    if args.domain or args.track:
        filtered = []
        for tid in all_tasks:
            try:
                m = load_task_meta(tid)
            except Exception:
                continue
            if args.domain and m.get('domain') != args.domain:
                continue
            if args.track and m.get('track') != args.track:
                continue
            filtered.append(tid)
        all_tasks = filtered

    if args.list:
        print(f'{"TASK_ID":34s} {"SPLIT":15s} {"TRK":3s} {"WT":>4s} {"DOMAIN":22s} {"KIND":13s} {"DIFF":8s} {"GATES"}')
        print('-' * 128)
        total_w = 0.0
        for tid in all_tasks:
            try:
                sp, _, _ = resolve_task_paths(tid)
                m = load_task_meta(tid)
                w = float(m.get('weight', 1.0))
                total_w += w
                print(
                    f'{tid:34s} {sp:15s} {m.get("track","?"):3s} {w:4.1f} '
                    f'{m.get("domain","-"):22s} {m.get("task_kind","?"):13s} '
                    f'{m.get("difficulty","?"):8s} {",".join(m.get("gates",[]))}'
                )
            except Exception:
                print(f'{tid:34s} [MISSING/INVALID task.json]')
        print(f'\n总计: {len(all_tasks)} 题 | 总权重: {total_w:.1f} (split={args.split})')
        return 0

    if args.validate:
        targets = [args.task] if args.task else all_tasks
        all_errs = []
        for tid in targets:
            errs = validate_task(tid)
            if errs:
                all_errs.extend(errs)
            else:
                sp, _, _ = resolve_task_paths(tid)
                print(f'[OK] [{sp:15s}] {tid}')
        if all_errs:
            for e in all_errs:
                print('[ERR]', e, file=sys.stderr)
            return 1
        print(f'全部 {len(targets)} 道任务 Schema 校验通过 (split={args.split})')
        return 0

    if args.demo_self_test:
        targets = [args.task] if args.task else discover_tasks('demo')
        return run_self_test(targets, use_demo=True)

    if args.self_test:
        targets = [args.task] if args.task else all_tasks
        return run_self_test(targets, use_demo=args.demo)

    if args.task and args.submission:
        rc, res = grade_standalone_task(
            args.task,
            args.submission,
            args.out,
            args.eval_mode,
            use_container=args.container,
            docker_image=args.docker_image,
            harbor_reward_dir=args.harbor_reward_dir,
            use_demo=args.demo,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if (rc == 0 and res.get('passed')) else 1

    ap.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())

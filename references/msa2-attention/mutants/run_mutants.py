#!/usr/bin/env python3
"""G2b Submission-Side Mutation Test Runner for MSA2-V3 (10 Surgical Non-Equivalent Mutants)."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
V3_DIR = os.path.abspath(os.path.join(HERE, '..'))
RTL_DIR = os.path.join(V3_DIR, 'rtl')
TB_SCRIPT = os.path.join(V3_DIR, 'tb', 'run_tb.sh')

MUTANTS = [
    {
        'id': 'm01_v_slice_offset',
        'file': 'msa2_attention.sv',
        'desc': 'Reads V from KV chunks 0..2 instead of 1..3 (wrong rotary-free value slice K[0:192] vs K[64:256])',
        'old': 'wire [5:0] cons_kv_addr = top_va_rd ? {top_va_tok, (top_va_tile + 2\'d1)} : comp_step[5:0];',
        'new': 'wire [5:0] cons_kv_addr = top_va_rd ? {top_va_tok, top_va_tile} : comp_step[5:0];',
    },
    {
        'id': 'm02_bf16_drop_rne',
        'file': 'msa2_bf16_pack.sv',
        'desc': 'Disables BF16 RNE rounding (truncation towards zero -> ~0.39% systematic gain drop)',
        'old': 'round_up     = guard && (sticky || norm_mant_pre[0]);',
        'new': 'round_up     = 1\'b0;',
    },
    {
        'id': 'm03_bfp_ds_neg_zeroed',
        'file': 'msa2_bfp_fold.sv',
        'desc': 'Drops ds < 0 downshift left-shift path in BFP32 fold (corrupts last-page spike rescale)',
        'old': 'o_aln_w = o_mul_r[i] <<< sh_neg;',
        'new': 'o_aln_w = 32\'sd0;',
    },
    {
        'id': 'm04_fp8_gain_bias',
        'file': 'kv_dequant_unit.sv',
        'desc': 'Injects ~0.2% systematic gain error on FP8 mantissa MAC unit (tests gain_err <= 5e-4)',
        'old': '    wire signed [AW+4:0] sgn_p = sign_b ? -mag_p : mag_p;',
        'new': '    wire signed [AW+4:0] sgn_p_raw = sign_b ? -mag_p : mag_p;\n    wire signed [AW+4:0] sgn_p = sgn_p_raw + (sgn_p_raw >>> 9);',
    },
    {
        'id': 'm05_bfp_no_gamma',
        'file': 'msa2_bfp_fold.sv',
        'desc': 'Forces gamma=1.0 in online-softmax O_ACC fold (breaks multi-page rescale)',
        'old': 'prod49     = o_old_w * $signed({1\'b0, cur_gamma});',
        'new': 'prod49     = o_old_w * 18\'sd65536;',
    },
    {
        'id': 'm06_b2b_stale_first_page',
        'file': 'msa2_ctrl_fsm.sv',
        'desc': 'Forgets to reset first_page <= 1 between queries (Q1 passes, B2B Q2 fails)',
        'patches': [
            ('                            last_page_seen <= 1\'b0;\n                            first_page     <= 1\'b1;\n                            slot_idx',
             '                            last_page_seen <= 1\'b0;\n                            first_page     <= first_page;\n                            slot_idx'),
            ('                        last_page_seen <= 1\'b0;\n                        first_page     <= 1\'b1;\n                        m_o_tvalid',
             '                        last_page_seen <= 1\'b0;\n                        first_page     <= first_page;\n                        m_o_tvalid'),
        ],
    },
    {
        'id': 'm07_score_wrong_scale',
        'file': 'msa2_mac_lane.sv',
        'desc': 'Wrong 1/sqrt(256) score shift (>>> 9 instead of >>> 10)',
        'old': 'default: score_arr[sc_s3_tok] <= 35\'(((dot_acc_q18 + sc_step_sum) + 45\'sd512) >>> 10);',
        'new': 'default: score_arr[sc_s3_tok] <= 35\'(((dot_acc_q18 + sc_step_sum) + 45\'sd512) >>> 9);',
    },
    {
        'id': 'm08_drain_bp_overwrite',
        'file': 'msa2_out_drain.sv',
        'desc': 'Ignores out_hold under m_o_tready=0 backpressure',
        'old': 'if (!out_hold) begin',
        'new': 'if (1\'b1) begin',
    },
    {
        'id': 'm09_drain_reset_tvalid',
        'file': 'msa2_out_drain.sv',
        'desc': 'Asserts m_o_tvalid=1 during rst_n=0 (violates reset hygiene)',
        'old': 'm_o_tvalid     <= 1\'b0;',
        'new': 'm_o_tvalid     <= 1\'b1;',
    },
    {
        'id': 'm10_drain_wrong_tlast',
        'file': 'msa2_out_drain.sv',
        'desc': 'Asserts m_o_tlast 1 beat early (at b_cnt == 4 instead of 5)',
        'old': 'm_o_tlast  <= (h_cnt == 7\'(H_Q - 1)) && (b_cnt == 3\'d5);',
        'new': 'm_o_tlast  <= (h_cnt == 7\'(H_Q - 1)) && (b_cnt == 3\'d4);',
    },
]


def run_one(rtl_path: str, work_dir: str, timeout_s: int = 420, build_jobs: int = 2) -> tuple[bool, float, str]:
    t0 = time.monotonic()
    env = os.environ.copy()
    env['MSA2_TB_BUILD_JOBS'] = str(max(1, build_jobs))
    env['MSA2_TB_FAST_G2B'] = '1'
    try:
        r = subprocess.run(
            ['bash', TB_SCRIPT, rtl_path, work_dir],
            capture_output=True, text=True, timeout=timeout_s, env=env,
        )
        return (r.returncode == 0), time.monotonic() - t0, (r.stdout or '') + '\n' + (r.stderr or '')
    except subprocess.TimeoutExpired:
        return False, time.monotonic() - t0, 'TIMEOUT'


def _worker(idx: int, m: dict, tmp_root: str, build_jobs: int):
    m_rtl = os.path.join(tmp_root, f"{m['id']}_rtl")
    shutil.copytree(RTL_DIR, m_rtl)
    target = os.path.join(m_rtl, m['file'])
    src = open(target, encoding='utf-8').read()
    patches = m.get('patches', [(m.get('old'), m.get('new'))])
    for old_s, new_s in patches:
        cnt = src.count(old_s)
        if cnt != 1:
            raise RuntimeError(f"Mutant {m['id']}: expected 1 match in {m['file']}, found {cnt}")
        src = src.replace(old_s, new_s, 1)
    with open(target, 'w', encoding='utf-8', newline='\n') as f:
        f.write(src)
    passed, dt, log = run_one(m_rtl, os.path.join(tmp_root, f"{m['id']}_work"), build_jobs=build_jobs)
    reason = ''
    for line in log.splitlines():
        if 'FAIL' in line or 'AssertionError' in line or 'TIMEOUT' in line:
            reason = line.strip()[:160]
            break
    return idx, {
        'id': m['id'], 'file': m['file'], 'desc': m['desc'],
        'status': 'KILLED' if not passed else 'SURVIVED',
        'time_s': round(dt, 2), 'reason': reason,
    }


def main():
    if '--dry-run' in sys.argv:
        ok = True
        for m in MUTANTS:
            src = open(os.path.join(RTL_DIR, m['file']), encoding='utf-8').read()
            patches = m.get('patches', [(m.get('old'), m.get('new'))])
            counts = [src.count(o) for o, _ in patches]
            flag = 'OK' if all(c == 1 for c in counts) else 'BAD'
            if flag != 'OK':
                ok = False
            print(f"  {m['id']:26s} {m['file']:22s} counts={counts} [{flag}]")
        sys.exit(0 if ok else 1)
    workers = int(os.environ.get('MSA2_G2B_WORKERS', '2'))
    build_jobs = int(os.environ.get('MSA2_G2B_BUILD_JOBS', '2'))
    tmp_root = tempfile.mkdtemp(prefix='msa2_v3_g2b_')
    t_all = time.monotonic()
    try:
        print(f"=== [G2b-V3] Running Clean Baseline ({RTL_DIR}) ===", flush=True)
        c_pass, c_dt, c_log = run_one(RTL_DIR, os.path.join(tmp_root, 'clean'), build_jobs=build_jobs)
        print(f"  clean -> {'PASS' if c_pass else 'FAIL'} ({c_dt:.1f}s)", flush=True)
        if not c_pass:
            print(c_log[-2000:])
            sys.exit(1)

        records = [None] * len(MUTANTS)
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_worker, i, m, tmp_root, build_jobs) for i, m in enumerate(MUTANTS)]
            for fut in as_completed(futs):
                i, rec = fut.result()
                records[i] = rec
                print(f"  [{i+1:02d}/{len(MUTANTS)}] {rec['id']:26s} -> {rec['status']:8s} ({rec['time_s']:5.1f}s) | {rec['reason']}", flush=True)

        killed = sum(1 for r in records if r['status'] == 'KILLED')
        summary = {
            'clean_pass': c_pass,
            'killed': killed,
            'total': len(records),
            'kill_rate_pct': round(100.0 * killed / len(records), 2),
            'wall_time_s': round(time.monotonic() - t_all, 1),
            'mutants': records,
        }
        out_path = os.path.join(HERE, 'g2b_summary.json')
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
        print(f"\n=== [G2b-V3] Summary: {killed}/{len(records)} ({summary['kill_rate_pct']}%) KILLED in {summary['wall_time_s']}s ===")
        if killed != len(records):
            sys.exit(2)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == '__main__':
    main()

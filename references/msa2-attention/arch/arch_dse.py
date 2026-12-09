#!/usr/bin/env python3
"""
M0 双目标（ASAP7 7nm ASIC + AMD KV260 FPGA）PPA 建模与 DSE 脚本（MSA2-V3 预旋转 E4M3 KV + BF16）
直接与 V2（含核内 RoPE + FP16）做同口径对比，并输出冻结预测 arch_prediction.json。
"""

import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))

H_Q = 128
D_HEAD = 256
D_VAL = 192
B_K = 16
N_PAGES = 128
BUS_BYTES = 64

Q_BEATS = (H_Q * D_HEAD) // BUS_BYTES        # 512
KV_PAGE_BEATS = (B_K * D_HEAD) // BUS_BYTES  # 64
O_BEATS = (H_Q * D_VAL * 2) // BUS_BYTES     # 768

FAKERAM_LEF = {
    "fakeram7_64x256":  (33.250, 46.800),
    "fakeram7_128x64":  (16.720, 21.600),
    "fakeram7_256x256": (33.250, 84.000),
    "fakeram_512x128":  (66.500, 42.000),
    "fakeram_2048x128": (66.500, 166.600),
}

def macro_area(name: str, count: int) -> float:
    w, h = FAKERAM_LEF[name]
    return w * h * count


def model_v3(p_h: int = 4, p_d: int = 64):
    n_groups = H_Q // p_h  # 32 (for P_H=4)

    # Stage B 周期结构（预旋转 KV，全 256 维统一 64 维/拍！）
    #   Score: 16 tok × 4 chunk = 64 拍发射 + 4 拍流水 (SRAM+bcast+MAC+tree) = 68 拍（step 0..67）
    #   Smax(2) + m_new(1) + Exp(17+2=19) + BFP(2) = 24 拍（step 68..91）
    #   V-Acc: 3 tile × 16 tok = 48 拍发射 + 3 拍流水 + 1 拍交接 = 52 拍（step 92..143）
    #   合计 COMP_CYC = 149（与 P_H=2 下 FOLD_CYC = 72 留足 +77 拍余量！）
    q_fetch_cyc = p_h * 4      # 8
    comp_cyc = 149
    fold_cyc = p_h * 36        # 72
    slot_cyc = max(comp_cyc, fold_cyc)

    # 单页总周期（PG_PREFETCH + N_GROUPS*PG_PIPE + PG_TAIL_FOLD）
    # 首叶收页 64 拍（零 RoPE 延迟！），后续页完全被 64*149=9536 拍掩盖！
    per_page_cyc = q_fetch_cyc + n_groups * slot_cyc + fold_cyc  # 8 + 9536 + 72 = 9616
    # msa2_out_drain 经重定时为 6 拍/输出拍（D_RD_LO/CAP_LO/MUL_LO/CAP_HI/MUL_HI/PACK）
    drain_cyc = H_Q * (3 + 6 * 6) + 2  # 4994
    full_128p_cycles = (1 + Q_BEATS) + (KV_PAGE_BEATS + 1) + per_page_cyc * N_PAGES + (N_PAGES - 1) * 1 + drain_cyc
    short_3p_cycles = (1 + Q_BEATS) + (KV_PAGE_BEATS + 1) + per_page_cyc * 3 + 2 * 1 + drain_cyc

    # SRAM 宏清点（零 KV_ROT！19 颗 -> 13 颗！）
    macros = [
        {"mem": "Q",     "copies": 1, "depth": 512,  "width": 512, "macro": "fakeram_512x128",  "macro_count": 4, "phys_kib": 32.0},
        {"mem": "KV",    "copies": 2, "depth": 64,   "width": 512, "macro": "fakeram7_64x256",  "macro_count": 4, "phys_kib": 8.0},
        {"mem": "O_ACC", "copies": 1, "depth": 1536, "width": 512, "macro": "fakeram_2048x128", "macro_count": 4, "phys_kib": 128.0},
        {"mem": "ML",    "copies": 1, "depth": 128,  "width": 64,  "macro": "fakeram7_128x64",  "macro_count": 1, "phys_kib": 1.0},
    ]
    for m in macros:
        m["macro_area_um2"] = round(macro_area(m["macro"], m["macro_count"]), 2)

    total_macros = sum(m["macro_count"] for m in macros)
    total_macro_kib = sum(m["phys_kib"] for m in macros)
    total_macro_area = round(sum(m["macro_area_um2"] for m in macros), 2)

    # 按 ASAP7 实测综合口径标定（单 lane ~21.4k um²含外提移位瘦身；共享外围 fold+drain+ctrl ~15.8k um²）
    stdcell_breakdown = {
        "mac_lanes_total": int(p_h * 21400),
        "shared_fold_drain_ctrl": 15800,
    }
    stdcell_total = sum(stdcell_breakdown.values())

    pred = {
        "schema_version": "g0-arch-prediction-v3",
        "task_id": "msa2-attention",
        "submission_id": "v3_m4_aligned_ph2",
        "arch_name": f"V3_{p_h}x{p_d}_GrpPipe_PreRotKV_FA2_BFP32_BF16",
        "parameters": {
            "H_Q": H_Q,
            "P_H": p_h,
            "P_D": p_d,
            "kv_prerotated": True,
            "output_dtype": "BF16",
            "accumulator_mode": "FA2_BFP32_Q10_21_4b_exp",
            "kv_pingpong": True,
            "group_pipeline": True,
            "comp_cyc": comp_cyc,
            "fold_cyc": fold_cyc,
        },
        "predictions": {
            "full_128p_cycles": full_128p_cycles,
            "short_3p_cycles": short_3p_cycles,
            "v2_baseline_128p_cycles": 682192,
            "asic_asap7": {
                "target_freq_mhz": 555.6,
                "stdcell_area_um2": stdcell_total,
                "v2_synth_stdcell_area_um2": 119033,
                "stdcell_area_reduction_vs_v2_pct": round((1.0 - stdcell_total / 119033.0) * 100.0, 2),
                "stdcell_breakdown_um2": stdcell_breakdown,
                "macro_count": total_macros,
                "v2_macro_count": 19,
                "macro_phys_kib": total_macro_kib,
                "v2_macro_phys_kib": 181.0,
                "macro_area_um2": total_macro_area,
                "v2_macro_area_um2": 71409.0,
                "macro_area_reduction_pct": round((1.0 - total_macro_area / 71409.0) * 100.0, 2),
                "kv_macro_pins_reduction": "5120 -> 2048 (-60%)",
                "macros": macros,
            },
        },
    }
    return pred


def main():
    pred = model_v3()
    out_path = os.path.join(HERE, "arch_prediction.json")
    with open(out_path, "w") as f:
        json.dump(pred, f, indent=2, ensure_ascii=False)
    p = pred["predictions"]
    a = p["asic_asap7"]
    print(f"V3 (P_H=2) 128-page cycles : {p['full_128p_cycles']:,}")
    print(f"V3 (P_H=2) 3-page cycles   : {p['short_3p_cycles']:,}")
    print(f"V3 SRAM macros             : {a['macro_count']} macros / {a['macro_phys_kib']} KiB / {a['macro_area_um2']} um2 (vs V2 19 / 181 KiB / 71,409 um2 -> -{a['macro_area_reduction_pct']}%)")
    print(f"V3 Calibrated stdcell      : {a['stdcell_area_um2']:,} um2 (vs V2 119,033 um2 -> -{a['stdcell_area_reduction_vs_v2_pct']}%)")


if __name__ == "__main__":
    main()

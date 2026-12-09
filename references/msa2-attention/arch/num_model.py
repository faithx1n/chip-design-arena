#!/usr/bin/env python3
"""
M0.3 Bit-True 数值建模脚本（MSA2-V3：预旋转 E4M3 KV + 精确 FP8×FP8 Score + FA2_BFP32 + BF16 RNE）
"""

import glob
import json
import os
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC_DIR = os.path.abspath(os.path.join(HERE, "../ref"))
sys.path.insert(0, SPEC_DIR)
from msa2_oracle import (
    FP8_TABLE, H_Q, D_HEAD, D_ROT, D_VAL, BLOCK_TOKENS,
    float_to_bf16_bits, bf16_bits_to_float,
)

VEC_DIR = os.path.abspath(os.path.join(HERE, "../public"))

# FP8 E4M3 -> 精确 19-bit 有符号 Q9.9 整数表（无损）
FP8_Q9_TABLE = np.zeros(256, dtype=np.int64)
for _b in range(256):
    _v = FP8_TABLE[_b]
    if np.isfinite(_v):
        FP8_Q9_TABLE[_b] = int(round(_v * 512.0))
        assert abs(FP8_Q9_TABLE[_b] / 512.0 - _v) == 0.0

# 128 项 2^(-f) LUT (Q16: [32768, 65536]) + 线性插值斜率（与 msa2_exp_pipe 逐比特一致）
EXP_N = 128
_ef = np.arange(EXP_N + 1, dtype=np.float64) / EXP_N
_ey = np.round((2.0 ** (-_ef)) * 65536.0).astype(np.int64)
EXP_Y0 = _ey[:-1]
EXP_DY = _ey[:-1] - _ey[1:]

# 256 项规格化倒数 ROM（与 msa2_recip_rom 逐比特一致）
RECIP_ROM = np.zeros(256, dtype=np.int64)
for _i in range(256):
    _x = 0.5 + (_i + 0.5) / 512.0
    RECIP_ROM[_i] = int(round((1.0 / _x) * 32768.0))


def hw_exp_q16(dx_q12: np.ndarray) -> np.ndarray:
    """Bit-true exp(dx) 流水单元：dx_q12 <= 0 (Q12) -> w_q16 in [0, 65536] (Q1.16)."""
    LOG2E_Q16 = int(round(np.log2(np.e) * 65536.0))  # 94548
    DX_MIN = -16 * 4096
    dxc = np.clip(dx_q12, DX_MIN, 0)
    neg_dx = (-dxc).astype(np.int64)
    y = neg_dx * LOG2E_Q16  # Q28
    i_part = y >> 28
    idx = (y >> 21) & 0x7F
    frac = (y >> 16) & 0x1F
    mant = EXP_Y0[idx] - ((EXP_DY[idx] * frac) >> 5)
    w = np.where(i_part > 18, 0, mant >> np.minimum(i_part, 31))
    return w


def hw_recip_q15(l_mant_q16: int) -> int:
    """与 msa2_out_drain 逐比特一致的 1-step NR 倒数：l_mant in [32768, 65536] (Q16, 表示 [0.5, 1.0]) -> inv_l in Q15."""
    # l_mant == 65536 时表示 1.0 -> inv = 1.0 (32768)
    if l_mant_q16 >= 65536:
        return 32768
    if l_mant_q16 <= 32768:
        return 65536
    # x_q16 = l_mant in [32768, 65535], idx = (l_mant - 32768) >> 7 in [0, 255]
    idx = (l_mant_q16 - 32768) >> 7
    y0 = int(RECIP_ROM[idx])  # Q15
    # 1 次 Newton-Raphson：y1 = y0 * (2 - x * y0)
    xy = (l_mant_q16 * y0) >> 16  # Q15
    two_minus_xy = (2 << 15) - xy  # Q15
    y1 = (y0 * two_minus_xy + (1 << 14)) >> 15  # Q15
    return y1


def hw_q21_to_bf16_bits(val_q21: np.ndarray) -> np.ndarray:
    """Bit-true Q16.21 -> BF16 RNE 打包（与 msa2_bf16_pack.sv 逐比特一致）。"""
    arr = np.asarray(val_q21, dtype=np.int64)
    sign = (arr < 0).astype(np.uint16)
    mag = np.abs(arr).astype(np.uint64)
    out = np.zeros(arr.shape, dtype=np.uint16)

    flat_s = sign.reshape(-1)
    flat_m = mag.reshape(-1)
    flat_o = out.reshape(-1)
    for idx in range(flat_m.size):
        m = int(flat_m[idx])
        if m == 0:
            flat_o[idx] = 0
            continue
        msb = m.bit_length() - 1
        # 数值 = m * 2^-21 => E = msb - 21 => biased_exp = msb - 21 + 127 = msb + 106
        exp_biased = msb + 106
        if msb <= 7:
            norm_mant = m << (7 - msb)  # 8-bit {1, mant[6:0]}
            guard = 0
            sticky = 0
        else:
            sh = msb - 7
            norm_mant = m >> sh
            guard = (m >> (sh - 1)) & 1
            sticky = 1 if (sh > 1 and (m & ((1 << (sh - 1)) - 1)) != 0) else 0
        round_up = 1 if (guard and (sticky or (norm_mant & 1))) else 0
        mant_r = norm_mant + round_up
        if mant_r & 0x100:
            exp_f = exp_biased + 1
            mant_f = 0
        else:
            exp_f = exp_biased
            mant_f = mant_r & 0x7F
        if exp_f >= 255:
            flat_o[idx] = (int(flat_s[idx]) << 15) | 0x7F7F
        else:
            flat_o[idx] = (int(flat_s[idx]) << 15) | ((exp_f & 0xFF) << 7) | mant_f
    return out


def run_hw_v3(q_bits: np.ndarray, kv_bits: np.ndarray):
    """运行 MSA2-V3 Bit-True 硬件数值模型（精确 FP8×FP8 Score + FA2_BFP32 + BF16 RNE）。"""
    n_pages = kv_bits.shape[0]
    q_q9 = FP8_Q9_TABLE[q_bits]  # (128, 256) Q9.9

    M_INIT = -(1 << 35)
    m_run = np.full(H_Q, M_INIT, dtype=np.int64)
    l_mant_run = np.zeros(H_Q, dtype=np.int64)  # Q16 in [32768, 65536] (表示 [0.5, 1.0])
    s_head = np.zeros(H_Q, dtype=np.int64)      # 2次幂共享指数
    o_acc = np.zeros((H_Q, D_VAL), dtype=np.int64)  # Q10.21

    for p in range(n_pages):
        kv_q9 = FP8_Q9_TABLE[kv_bits[p]]  # (16, 256) Q9.9（已预旋转）
        v_q9 = kv_q9[:, D_ROT:]           # (16, 192) Q9.9

        # 1) 精确 Q · K^T (Q18) -> /16 (>>4) -> Q12 (>>6) => 共 >> 10（就近四舍五入）
        dot_q18 = q_q9 @ kv_q9.T  # (128, 16) 精确整数
        s_q12 = (dot_q18 + 512) >> 10

        # 2) Online Softmax + FA2_BFP32 标量更新
        m_page = s_q12.max(axis=1)  # (128,)
        if p == 0:
            m_new = m_page
            gamma_q16 = np.zeros(H_Q, dtype=np.int64)
        else:
            m_new = np.maximum(m_run, m_page)
            gamma_q16 = hw_exp_q16(m_run - m_new)  # (128,) Q16

        w_q16 = hw_exp_q16(s_q12 - m_new[:, None])  # (128, 16) Q16
        l_page_q16 = w_q16.sum(axis=1)              # (128,) Q16 in [65536, 16*65536]

        # 3) V-Accum: W (Q16) × V (Q9.9) -> Q25，>>4 转 Q21（就近）
        v_page_q21 = ((w_q16 @ v_q9) + 8) >> 4  # (128, 192) Q21

        # 4) 规格化 l_total 并更新 s_head & Fold O_ACC
        for h in range(H_Q):
            if p == 0:
                l_tot = int(l_page_q16[h])  # >= 65536 (bit 16+)
                # 归一化到 [32768, 65536]：找 s_new 使 l_tot >> s_new in [32768, 65535]
                s_new = max(0, l_tot.bit_length() - 16)
                l_mant_run[h] = (l_tot + (1 << (s_new - 1))) >> s_new if s_new > 0 else l_tot
                if l_mant_run[h] > 65536:
                    l_mant_run[h] >>= 1
                    s_new += 1
                s_head[h] = s_new
                o_acc[h] = (v_page_q21[h] + (1 << (s_new - 1))) >> s_new if s_new > 0 else v_page_q21[h]
            else:
                s_old = int(s_head[h])
                # l_old_scaled = l_mant_old * gamma >> 16（处在 2^s_old 尺度的 Q16）
                l_old_sc = (int(l_mant_run[h]) * int(gamma_q16[h]) + 32768) >> 16
                # l_page 移到 2^s_old 尺度
                l_pg_sc = (int(l_page_q16[h]) + (1 << (s_old - 1))) >> s_old if s_old > 0 else int(l_page_q16[h])
                l_sum = l_old_sc + l_pg_sc
                # 重规格化：若 l_sum >= 65536 则 ds > 0，若 < 32768 则 ds < 0
                ds = 0
                tmp = l_sum
                while tmp >= 65536:
                    tmp = (tmp + 1) >> 1
                    ds += 1
                while tmp < 32768 and (s_old + ds) > 0:
                    tmp <<= 1
                    ds -= 1
                s_new = s_old + ds
                l_mant_run[h] = tmp
                s_head[h] = s_new

                # Fold O_ACC: (o_old * gamma >> 16) >> ds + v_page >> s_new
                o_scaled = (o_acc[h] * int(gamma_q16[h]) + 32768) >> 16
                if ds > 0:
                    o_old_aligned = (o_scaled + (1 << (ds - 1))) >> ds
                elif ds < 0:
                    o_old_aligned = o_scaled << (-ds)
                else:
                    o_old_aligned = o_scaled
                v_aligned = (v_page_q21[h] + (1 << (s_new - 1))) >> s_new if s_new > 0 else v_page_q21[h]
                o_acc[h] = o_old_aligned + v_aligned
        m_run = m_new

    # 5) 端尾倒数归一化 + BF16 RNE 打包
    o_q21 = np.zeros((H_Q, D_VAL), dtype=np.int64)
    for h in range(H_Q):
        inv_l_q15 = hw_recip_q15(int(l_mant_run[h]))  # Q15 in [32768, 65536]
        o_q21[h] = (o_acc[h] * inv_l_q15 + 16384) >> 15
    bf16_bits = hw_q21_to_bf16_bits(o_q21)
    return bf16_bits, o_q21


def main():
    results = []
    for path in sorted(glob.glob(os.path.join(VEC_DIR, "*.npz"))):
        name = os.path.splitext(os.path.basename(path))[0]
        d = np.load(path)
        hw_bits, hw_q21 = run_hw_v3(d["q_bits"], d["kv_bits"])
        hw_f64 = bf16_bits_to_float(hw_bits)
        ref_f64 = d["o_ref"]
        ref_bits = d["o_bf16_bits"]
        ref_bf16_f64 = bf16_bits_to_float(ref_bits)

        # 1) 相对 FP64 真值误差（含 BF16 输出量化）
        abs_err = np.abs(hw_f64 - ref_f64)
        # 2) 纯硬件内部误差（hw Q21 转 FP64 vs ref FP64，剥离 BF16 量化）
        hw_pre_bf16_err = np.abs(hw_q21 / (2.0 ** 21) - ref_f64)
        # 3) BF16 逐元素 ULP 偏差（与精确 FP64->BF16 真值比）
        def bf16_to_ord(u16):
            u = u16.astype(np.int32)
            return np.where((u & 0x8000) != 0, -(u & 0x7FFF), u & 0x7FFF)
        ulp_diff = np.abs(bf16_to_ord(hw_bits) - bf16_to_ord(ref_bits))

        # 增益偏置检查（过滤 |ref| > 1e-3 的非零元素）
        mask = np.abs(ref_f64) > 1e-3
        if np.any(mask):
            gain_err = float(abs(np.sum(hw_f64[mask] * ref_f64[mask]) / np.sum(ref_f64[mask] ** 2) - 1.0))
            rel_err = float(np.max(abs_err[mask] / np.abs(ref_f64[mask])))
        else:
            gain_err = 0.0
            rel_err = 0.0

        # 统计超过 (atol=5e-4, rtol=0.01) 的元素数
        exceed = int(np.sum(abs_err > (5e-4 + 0.01 * np.abs(ref_f64))))
        row = {
            "case": name,
            "pages": int(d["kv_bits"].shape[0]),
            "pre_bf16_max_abs": float(np.max(hw_pre_bf16_err)),
            "bf16_max_abs": float(np.max(abs_err)),
            "bf16_max_rel_gt1e3": rel_err,
            "max_bf16_ulp": int(np.max(ulp_diff)),
            "p999_bf16_ulp": float(np.percentile(ulp_diff, 99.9)),
            "gain_err": gain_err,
            "exceed_5e4_1pct": exceed,
        }
        results.append(row)
        print(
            f"{name:15s} | pre_bf16={row['pre_bf16_max_abs']:.2e} | "
            f"bf16_abs={row['bf16_max_abs']:.2e} | rel={row['bf16_max_rel_gt1e3']:.4f} | "
            f"max_ulp={row['max_bf16_ulp']:2d} | gain={row['gain_err']:.2e} | exc={exceed}"
        )

    out_path = os.path.join(HERE, "num_model_results.json")
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved {out_path}")


if __name__ == "__main__":
    main()

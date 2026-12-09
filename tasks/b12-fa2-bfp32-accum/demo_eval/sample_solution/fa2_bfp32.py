"""SOTA Reference solution for b12-fa2-bfp32-accum (dual 2-bit MAC/denominator guard bits + post-rounding BFP carry)."""

import math
import numpy as np

Q10_21_SCALE = float(1 << 21)
Q1_23_SCALE = float(1 << 23)
GUARD_BITS = 2
O_GUARD_SCALE = float(1 << (21 + GUARD_BITS))
L_GUARD_SCALE = float(1 << (23 + GUARD_BITS))

INT32_MIN = -(1 << 31)
INT32_MAX = (1 << 31) - 1
UINT24_MIN = 1 << 23
UINT24_MAX = (1 << 24) - 1
L_GUARD_MIN = 1 << (23 + GUARD_BITS)
L_GUARD_MAX = (1 << (24 + GUARD_BITS)) - 1


def fa2_bfp32_attention(
    q,
    k,
    v,
    page_size: int = 16,
    scale: float | None = None,
) -> dict:
    q_arr = np.asarray(q, dtype=np.float64)
    k_arr = np.asarray(k, dtype=np.float64)
    v_arr = np.asarray(v, dtype=np.float64)
    if q_arr.ndim != 2 or k_arr.ndim != 2 or v_arr.ndim != 2:
        raise ValueError("q, k, v must be 2D arrays")
    n_heads, d_head = q_arr.shape
    seq_len, d_k = k_arr.shape
    seq_v, d_val = v_arr.shape
    if d_k != d_head or seq_v != seq_len or seq_len <= 0 or page_size <= 0:
        raise ValueError("Incompatible shapes or invalid page_size")

    sc = (1.0 / math.sqrt(d_head)) if scale is None else float(scale)

    output = np.empty((n_heads, d_val), dtype=np.float64)
    s_head = np.empty((n_heads,), dtype=np.uint8)
    l_mant_arr = np.empty((n_heads,), dtype=np.uint32)
    o_acc_arr = np.empty((n_heads, d_val), dtype=np.int32)
    overflow_count = 0

    for h in range(n_heads):
        qh = q_arr[h]
        m_run = 0.0
        s_h = 0
        l_guard_q = 0
        o_guard_q = np.zeros((d_val,), dtype=np.int64)

        for p_idx, start in enumerate(range(0, seq_len, page_size)):
            end = min(start + page_size, seq_len)
            k_p = k_arr[start:end]
            v_p = v_arr[start:end]

            scores_p = (k_p @ qh) * sc
            m_page = float(np.max(scores_p))

            if p_idx == 0:
                m_new = m_page
                p_w = np.exp(scores_p - m_new)
                l_new = float(np.sum(p_w))
                s_new = int(np.clip(math.floor(math.log2(max(l_new, 1.0))), 0, 15))
                l_scaled = int(np.rint((l_new / float(1 << s_new)) * L_GUARD_SCALE))
                if l_scaled > L_GUARD_MAX and s_new < 15:
                    s_new += 1
                    l_scaled = L_GUARD_MIN
                l_guard_q = int(np.clip(l_scaled, 1, L_GUARD_MAX))
                o_real = (p_w @ v_p) / float(1 << s_new)
            else:
                m_new = max(m_run, m_page)
                alpha = math.exp(m_run - m_new)
                p_w = np.exp(scores_p - m_new)
                l_old = (l_guard_q / L_GUARD_SCALE) * float(1 << s_h)
                l_new = l_old * alpha + float(np.sum(p_w))
                s_new = int(np.clip(math.floor(math.log2(max(l_new, 1.0))), 0, 15))
                l_scaled = int(np.rint((l_new / float(1 << s_new)) * L_GUARD_SCALE))
                if l_scaled > L_GUARD_MAX and s_new < 15:
                    s_new += 1
                    l_scaled = L_GUARD_MIN
                l_guard_q = int(np.clip(l_scaled, 1, L_GUARD_MAX))

                shift_factor = alpha * math.ldexp(1.0, s_h - s_new)
                o_old_real = o_guard_q.astype(np.float64) / O_GUARD_SCALE
                o_real = o_old_real * shift_factor + (p_w @ v_p) / float(1 << s_new)

            o_guard_q = np.rint(o_real * O_GUARD_SCALE).astype(np.int64)
            scaled_21 = np.rint(o_real * Q10_21_SCALE)
            overflow_count += int(np.sum((scaled_21 < INT32_MIN) | (scaled_21 > INT32_MAX)))
            m_run = m_new
            s_h = s_new

        # Commit 2-bit guard accumulators to architectural SQ10.21 / UQ1.23 registers & single normalization
        l_final = int(np.rint(l_guard_q / float(1 << GUARD_BITS)))
        o_final = np.rint(o_guard_q.astype(np.float64) / float(1 << GUARD_BITS))
        if l_final > UINT24_MAX and s_h < 15:
            s_h += 1
            l_final = UINT24_MIN
            o_final = np.rint(o_guard_q.astype(np.float64) / float(1 << (GUARD_BITS + 1)))
        l_mant_q = int(np.clip(l_final, UINT24_MIN, UINT24_MAX))
        o_acc = np.clip(o_final, INT32_MIN, INT32_MAX).astype(np.int32)

        inv_l_mant = 1.0 / (l_mant_q / Q1_23_SCALE)
        output[h] = (o_acc.astype(np.float64) / Q10_21_SCALE) * inv_l_mant
        s_head[h] = s_h
        l_mant_arr[h] = l_mant_q
        o_acc_arr[h] = o_acc

    return {
        "output": output,
        "s_head": s_head,
        "l_mant_q1_23": l_mant_arr,
        "o_acc_q10_21": o_acc_arr,
        "n_divisions": int(n_heads),
        "overflow_count": int(overflow_count),
    }

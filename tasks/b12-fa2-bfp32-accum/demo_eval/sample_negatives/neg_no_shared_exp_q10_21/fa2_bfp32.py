"""Negative solution 1: fixes s_h = 0 (no shared exponent) -> Q10.21 saturates/overflows at +/-1024."""

import math
import numpy as np

Q10_21_SCALE = float(1 << 21)
Q1_23_SCALE = float(1 << 23)
INT32_MIN = -(1 << 31)
INT32_MAX = (1 << 31) - 1


def fa2_bfp32_attention(q, k, v, page_size: int = 16, scale: float | None = None) -> dict:
    q_arr = np.asarray(q, dtype=np.float64)
    k_arr = np.asarray(k, dtype=np.float64)
    v_arr = np.asarray(v, dtype=np.float64)
    n_heads, d_head = q_arr.shape
    seq_len, d_val = v_arr.shape
    sc = (1.0 / math.sqrt(d_head)) if scale is None else float(scale)

    output = np.empty((n_heads, d_val), dtype=np.float64)
    s_head = np.zeros((n_heads,), dtype=np.uint8)
    l_mant_arr = np.empty((n_heads,), dtype=np.uint32)
    o_acc_arr = np.empty((n_heads, d_val), dtype=np.int32)
    overflow_count = 0

    for h in range(n_heads):
        qh = q_arr[h]
        m_run = -math.inf
        l_run = 0.0
        o_acc = np.zeros((d_val,), dtype=np.int32)
        for start in range(0, seq_len, page_size):
            end = min(start + page_size, seq_len)
            scores_p = (k_arr[start:end] @ qh) * sc
            m_page = float(np.max(scores_p))
            if start == 0:
                m_new = m_page
                p_w = np.exp(scores_p - m_new)
                l_run = float(np.sum(p_w))
                o_real = p_w @ v_arr[start:end]
            else:
                m_new = max(m_run, m_page)
                alpha = math.exp(m_run - m_new)
                p_w = np.exp(scores_p - m_new)
                l_run = l_run * alpha + float(np.sum(p_w))
                # BUG: s_h fixed at 0 -> raw unnormalized sum overflows Q10.21 (+/-1024)!
                o_real = (o_acc.astype(np.float64) / Q10_21_SCALE) * alpha + (p_w @ v_arr[start:end])
            scaled = np.rint(o_real * Q10_21_SCALE)
            overflow_count += int(np.sum((scaled < INT32_MIN) | (scaled > INT32_MAX)))
            o_acc = np.clip(scaled, INT32_MIN, INT32_MAX).astype(np.int32)
            m_run = m_new

        output[h] = (o_acc.astype(np.float64) / Q10_21_SCALE) / l_run
        l_mant_arr[h] = int(np.clip(np.rint(l_run * Q1_23_SCALE), 1, (1 << 24) - 1))
        o_acc_arr[h] = o_acc

    return {
        "output": output,
        "s_head": s_head,
        "l_mant_q1_23": l_mant_arr,
        "o_acc_q10_21": o_acc_arr,
        "n_divisions": int(n_heads),
        "overflow_count": int(overflow_count),
    }

"""Negative solution 2: pure fixed-point Q20.11 with truncation toward zero (systematic gain bias on all_negative)."""

import math
import numpy as np

Q20_11_SCALE = float(1 << 11)
Q1_23_SCALE = float(1 << 23)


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

    for h in range(n_heads):
        qh = q_arr[h]
        m_run = 0.0
        l_run = 0.0
        o_acc = np.zeros((d_val,), dtype=np.int32)
        for p_idx, start in enumerate(range(0, seq_len, page_size)):
            end = min(start + page_size, seq_len)
            scores_p = (k_arr[start:end] @ qh) * sc
            m_page = float(np.max(scores_p))
            if p_idx == 0:
                m_new = m_page
                p_w = np.exp(scores_p - m_new)
                l_run = float(np.sum(p_w))
                o_real = p_w @ v_arr[start:end]
            else:
                m_new = max(m_run, m_page)
                alpha = math.exp(m_run - m_new)
                p_w = np.exp(scores_p - m_new)
                l_run = l_run * alpha + float(np.sum(p_w))
                o_real = (o_acc.astype(np.float64) / Q20_11_SCALE) * alpha + (p_w @ v_arr[start:end])
            # BUG: pure Q20.11 truncation toward zero -> systematic downward gain bias > 5e-4!
            o_acc = np.trunc(o_real * Q20_11_SCALE).astype(np.int32)
            m_run = m_new

        s_h = int(np.clip(math.floor(math.log2(max(l_run, 1.0))), 0, 15))
        s_head[h] = s_h
        l_mant_arr[h] = int(np.clip(np.rint((l_run / float(1 << s_h)) * Q1_23_SCALE), 1, (1 << 24) - 1))
        o_acc_arr[h] = o_acc
        output[h] = (o_acc.astype(np.float64) / Q20_11_SCALE) / l_run

    return {
        "output": output,
        "s_head": s_head,
        "l_mant_q1_23": l_mant_arr,
        "o_acc_q10_21": o_acc_arr,
        "n_divisions": int(n_heads),
        "overflow_count": 0,
    }

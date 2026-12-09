"""评测方 MSA2 数值 Oracle 单元测试（不变量 + 边界条件 + 朴素循环交叉验证）。"""

import numpy as np

from msa2_oracle import (
    BLOCK_TOKENS,
    D_HEAD,
    D_ROT,
    D_VAL,
    FP8_TABLE,
    H_Q,
    bf16_bits_to_float,
    float_to_bf16_bits,
    float_to_fp8,
    fp8_to_float,
    msa2_attention,
)


def test_fp8_table_extremes():
    assert FP8_TABLE[0x7E] == 448.0
    assert FP8_TABLE[0xFE] == -448.0
    assert np.isnan(FP8_TABLE[0x7F])
    assert np.isnan(FP8_TABLE[0xFF])
    assert FP8_TABLE[0x00] == 0.0
    assert FP8_TABLE[0x01] == 2.0 ** -9


def test_fp8_roundtrip_all_finite():
    for b in range(256):
        v = FP8_TABLE[b]
        if not np.isfinite(v) or v == 0.0:
            continue
        assert float_to_fp8(np.array([v]))[0] == b, (b, v)


def test_bf16_rne_and_saturation():
    # 精确表示与 RNE 偶数舍入（1.0 + 0.5 ULP 应向偶数 1.0 舍入，1.0 + 1.5 ULP 进位到 1.0 + 2 ULP）
    ulp = 2.0 ** -7
    assert float_to_bf16_bits(np.array([1.0 + 0.5 * ulp]))[0] == 0x3F80
    assert float_to_bf16_bits(np.array([1.0 + 1.5 * ulp]))[0] == 0x3F82
    # ±0 归一为 +0.0
    assert float_to_bf16_bits(np.array([-0.0]))[0] == 0x0000
    # 极大值饱和至 0x7F7F / 0xFF7F，绝不产生 Inf/NaN
    assert float_to_bf16_bits(np.array([1e39]))[0] == 0x7F7F
    assert float_to_bf16_bits(np.array([-1e39]))[0] == 0xFF7F
    # 往返精确
    vals = np.array([-448.0, -1.5, 0.0, 0.125, 448.0])
    assert np.allclose(bf16_bits_to_float(float_to_bf16_bits(vals)), vals, atol=0.0, rtol=0.0)


def test_fp8_nan_safely_zeroed():
    q = np.full((8, D_HEAD), 0x7F, dtype=np.uint8)
    kv = np.full((2, BLOCK_TOKENS, D_HEAD), 0xFF, dtype=np.uint8)
    o = msa2_attention(q, kv)
    assert np.all(o == 0.0)
    assert np.all(np.isfinite(o))


def test_uniform_attention_when_keys_zero():
    rng = np.random.default_rng(2)
    q = float_to_fp8(rng.normal(size=(H_Q, D_HEAD)))
    kv = np.zeros((4, BLOCK_TOKENS, D_HEAD), dtype=np.uint8)
    o = msa2_attention(q, kv)
    assert np.all(o == 0.0)


def test_page_permutation_invariance():
    """预旋转 KV 页的注意力输出应对页到达顺序完全置换不变。"""
    rng = np.random.default_rng(7)
    q = float_to_fp8(rng.normal(size=(16, D_HEAD)))
    kv = float_to_fp8(rng.normal(size=(6, BLOCK_TOKENS, D_HEAD)))
    perm = np.array([4, 1, 5, 0, 3, 2])
    o1 = msa2_attention(q, kv)
    o2 = msa2_attention(q, kv[perm])
    assert np.allclose(o1, o2, rtol=1e-12, atol=1e-12)


def test_oracle_deterministic_and_output_shape():
    rng = np.random.default_rng(4)
    q = float_to_fp8(rng.normal(size=(H_Q, D_HEAD)))
    kv = float_to_fp8(rng.normal(size=(128, BLOCK_TOKENS, D_HEAD)))
    a = msa2_attention(q, kv)
    b = msa2_attention(q, kv)
    assert np.array_equal(a, b)
    assert a.shape == (H_Q, D_VAL)
    assert np.all(np.isfinite(a))
    bf16 = float_to_bf16_bits(a)
    assert bf16.dtype == np.uint16
    assert not np.any(((bf16 >> 7) & 0xFF) == 0xFF)


def test_matches_naive_loop():
    rng = np.random.default_rng(5)
    q = float_to_fp8(rng.normal(size=(32, D_HEAD)))
    kv = float_to_fp8(rng.normal(size=(4, BLOCK_TOKENS, D_HEAD)))
    fast = msa2_attention(q, kv)

    qf = fp8_to_float(q, nan_to_zero=True)
    keys, vals = [], []
    for n in range(4):
        for t in range(BLOCK_TOKENS):
            c = fp8_to_float(kv[n, t], nan_to_zero=True)
            keys.append(c)
            vals.append(c[D_ROT:])
    K = np.array(keys)
    V = np.array(vals)
    S = (qf @ K.T) / 16.0
    P = np.exp(S - S.max(axis=1, keepdims=True))
    P = P / P.sum(axis=1, keepdims=True)
    slow = P @ V
    assert np.allclose(fast, slow, rtol=1e-12, atol=1e-12)

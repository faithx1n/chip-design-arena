"""MSA2 主分支注意力核数值 Oracle（预旋转 OCP FP8 E4M3FN KV Cache + BF16 输出）。

规格（references/msa2-attention/spec/task.md）：
- Q：H_Q × 256，OCP FP8 E4M3FN（已完成核外 RMSNorm + partial RoPE）
- KV 页：N × 16 × 256，OCP FP8 E4M3FN（已在写入 KV Cache 前完成 RMSNorm + partial RoPE）
  - K = KV[..., 0:256]
  - V = KV[..., 64:256]（非旋转 192 维）
- FP8 NaN 安全契约：0x7F / 0xFF 在注意力核内安全归零（0.0），严禁输出 NaN / Inf
- 缩放因子：1 / 16（sqrt(256)）
- 输出 O：H_Q × 192，参考真值在 FP64 下精确计算，总线格式为 BF16（IEEE-754 RNE，零 NaN / Inf）
"""

from __future__ import annotations

import numpy as np

H_Q = 128
D_HEAD = 256
D_ROT = 64
D_VAL = 192
BLOCK_TOKENS = 16
SCALE = 16.0


def _build_fp8_table() -> np.ndarray:
    table = np.zeros(256, dtype=np.float64)
    for b in range(256):
        sign = -1.0 if (b >> 7) else 1.0
        exp = (b >> 3) & 0xF
        mant = b & 0x7
        if exp == 0:
            val = (mant / 8.0) * (2.0 ** -6)
        elif exp == 15 and mant == 7:
            val = np.nan
        else:
            val = (1.0 + mant / 8.0) * (2.0 ** (exp - 7))
        table[b] = sign * val
    return table


FP8_TABLE = _build_fp8_table()
FP8_TABLE_SAFE = np.where(np.isfinite(FP8_TABLE), FP8_TABLE, 0.0)

_finite_mask = np.isfinite(FP8_TABLE)
_finite_vals = FP8_TABLE[_finite_mask]
_finite_bits = np.nonzero(_finite_mask)[0]
_order = np.argsort(_finite_vals, kind="stable")
_finite_vals = _finite_vals[_order]
_finite_bits = _finite_bits[_order]


def fp8_to_float(bits, nan_to_zero: bool = False) -> np.ndarray:
    tbl = FP8_TABLE_SAFE if nan_to_zero else FP8_TABLE
    return tbl[np.asarray(bits, dtype=np.uint8)]


def float_to_fp8(x) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    flat = x.reshape(-1)
    idx = np.clip(np.searchsorted(_finite_vals, flat), 1, len(_finite_vals) - 1)
    lo = _finite_vals[idx - 1]
    hi = _finite_vals[idx]
    pick_hi = np.abs(hi - flat) < np.abs(lo - flat)
    bits = np.where(pick_hi, _finite_bits[idx], _finite_bits[idx - 1])
    bits = np.where(np.isfinite(flat), bits, 0x7F)
    return bits.astype(np.uint8).reshape(x.shape)


def float_to_bf16_bits(x) -> np.ndarray:
    """IEEE-754 RNE 舍入至 BF16 位模式（uint16），±0 归一为 +0.0 (0x0000)，饱和防 Inf/NaN。"""
    f64 = np.clip(np.asarray(x, dtype=np.float64), -3.4028234e38, 3.4028234e38)
    f32 = f64.astype(np.float32)
    u32 = f32.view(np.uint32)
    sign = (u32 >> 31) & np.uint32(1)
    abs_u = u32 & np.uint32(0x7FFFFFFF)
    lsb = (u32 >> 16) & np.uint32(1)
    rounded = (u32 + np.uint32(0x7FFF) + lsb) >> 16
    is_zero = (abs_u == np.uint32(0)) | ((rounded & np.uint32(0x7FFF)) == np.uint32(0))
    is_ovf = (abs_u >= np.uint32(0x7F7F8000)) | ((rounded & np.uint32(0x7F80)) == np.uint32(0x7F80))
    sat = (sign << 15) | np.uint32(0x7F7F)
    out = np.where(is_zero, np.uint32(0), np.where(is_ovf, sat, rounded))
    return out.astype(np.uint16)


def bf16_bits_to_float(bits) -> np.ndarray:
    """将 uint16 BF16 位模式精确转为 float64。"""
    u16 = np.asarray(bits, dtype=np.uint16)
    u32 = u16.astype(np.uint32) << np.uint32(16)
    return u32.view(np.float32).astype(np.float64)


def to_bf16(x) -> np.ndarray:
    return float_to_bf16_bits(x)


def msa2_attention(q_bits, kv_bits) -> np.ndarray:
    """单次查询：给定预旋转 Q 与 N 个预旋转 KV 页，返回 FP64 精确参考输出 O (H_Q, 192)。"""
    q_bits = np.asarray(q_bits, dtype=np.uint8)
    kv_bits = np.asarray(kv_bits, dtype=np.uint8)
    if q_bits.ndim != 2 or q_bits.shape[0] < 1 or q_bits.shape[1] != D_HEAD:
        raise ValueError("q_bits 形状应为 (H_Q, 256)")
    if kv_bits.ndim != 3 or kv_bits.shape[0] < 1 or kv_bits.shape[1:] != (BLOCK_TOKENS, D_HEAD):
        raise ValueError("kv_bits 形状应为 (N, 16, 256)")

    q = fp8_to_float(q_bits, nan_to_zero=True)
    kv = fp8_to_float(kv_bits, nan_to_zero=True)

    tokens = kv_bits.shape[0] * BLOCK_TOKENS
    K = kv.reshape(tokens, D_HEAD)
    V = K[:, D_ROT:]

    S = (q @ K.T) / SCALE
    S = S - S.max(axis=1, keepdims=True)
    P = np.exp(S)
    P = P / P.sum(axis=1, keepdims=True)
    return P @ V

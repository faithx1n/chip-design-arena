#!/usr/bin/env python3
"""MSA2 测试向量生成器（确定性，固定种子，预旋转 OCP FP8 E4M3FN KV + BF16 输出）。

用法：
    python3 gen_vectors.py --out DIR              # 公开集（默认种子）
    python3 gen_vectors.py --out DIR --seed 2026  # 保留集（私有仓使用未公开种子）

输出 DIR/<case>.npz（q_bits / kv_bits / o_ref / o_bf16_bits）与 DIR/manifest.json。

9 组对抗向量覆盖：
  - random         : 128 页全尺寸高斯随机 N(0,1)
  - all_zero       : 4 页全零输入边界
  - extreme        : 4 页 ±448 极值对抗
  - block_boundary : 16 页首尾 token 极值边界
  - outliers       : 8 页离群通道 ±448 与小背景混合
  - all_negative   : 8 页全负值（专测在线 Softmax 初始值与系统增益偏置）
  - sharp_softmax  : 8 页尖峰 Softmax（专测跨页动态范围与重缩放）
  - varlen_short   : 3 页短序列变长（专测 s_kv_tuser 边界）
  - subnormal_tiny : 4 页 FP8 次正规极小值（2^-9..2^-6）
"""

from __future__ import annotations

import argparse
import json
import os
import zlib

import numpy as np

from msa2_oracle import (
    BLOCK_TOKENS,
    D_HEAD,
    H_Q,
    bf16_bits_to_float,
    float_to_bf16_bits,
    float_to_fp8,
    msa2_attention,
)


def _case_rng(seed: int, name: str) -> np.random.Generator:
    sub_seed = (seed ^ zlib.crc32(name.encode("utf-8"))) & 0xFFFFFFFF
    return np.random.default_rng(sub_seed)


def case_random(rng: np.random.Generator):
    q = float_to_fp8(rng.normal(0.0, 1.0, size=(H_Q, D_HEAD)))
    kv = float_to_fp8(rng.normal(0.0, 1.0, size=(128, BLOCK_TOKENS, D_HEAD)))
    return q, kv, "128页全尺寸高斯随机"


def case_all_zero(_rng: np.random.Generator):
    q = np.zeros((H_Q, D_HEAD), dtype=np.uint8)
    kv = np.zeros((4, BLOCK_TOKENS, D_HEAD), dtype=np.uint8)
    return q, kv, "4页全零输入边界"


def case_extreme(rng: np.random.Generator):
    q = np.where(rng.random((H_Q, D_HEAD)) > 0.5, 0x7E, 0xFE).astype(np.uint8)
    kv = np.where(rng.random((4, BLOCK_TOKENS, D_HEAD)) > 0.5, 0x7E, 0xFE).astype(np.uint8)
    return q, kv, "4页±448极值对抗"


def case_block_boundary(rng: np.random.Generator):
    q = float_to_fp8(rng.normal(0.0, 1.5, size=(H_Q, D_HEAD)))
    kv = float_to_fp8(rng.normal(0.0, 1.5, size=(16, BLOCK_TOKENS, D_HEAD)))
    kv[0, 0, :] = 0x7E
    kv[-1, -1, :] = 0xFE
    return q, kv, "16页首尾token极值边界"


def case_outliers(rng: np.random.Generator):
    q = float_to_fp8(rng.normal(0.0, 0.25, size=(H_Q, D_HEAD)))
    kv = float_to_fp8(rng.normal(0.0, 0.25, size=(8, BLOCK_TOKENS, D_HEAD)))
    q[:, ::32] = 0x7E
    kv[:, :, ::32] = np.where(rng.random((8, BLOCK_TOKENS, 8)) > 0.5, 0x7E, 0xFE).astype(np.uint8)
    return q, kv, "8页离群通道±448与小背景混合"


def case_all_negative(rng: np.random.Generator):
    q = float_to_fp8(-np.abs(rng.normal(0.0, 1.0, size=(H_Q, D_HEAD))))
    kv = float_to_fp8(-np.abs(rng.normal(0.0, 1.0, size=(8, BLOCK_TOKENS, D_HEAD))))
    return q, kv, "8页全负值防增益偏置"


def case_sharp_softmax(rng: np.random.Generator):
    q = float_to_fp8(rng.normal(0.0, 1.0, size=(H_Q, D_HEAD)))
    kv = float_to_fp8(rng.normal(0.0, 0.3, size=(8, BLOCK_TOKENS, D_HEAD)))
    kv[5, 11, :] = q[0, :]
    kv[5, 11, :64] = 0x7E
    q[:32, :64] = 0x7E
    return q, kv, "8页尖峰Softmax"


def case_varlen_short(rng: np.random.Generator):
    q = float_to_fp8(rng.normal(0.0, 1.0, size=(H_Q, D_HEAD)))
    kv = float_to_fp8(rng.normal(0.0, 1.0, size=(3, BLOCK_TOKENS, D_HEAD)))
    return q, kv, "3页短序列变长"


def case_subnormal_tiny(rng: np.random.Generator):
    sub_codes = np.array([0x01, 0x02, 0x03, 0x04, 0x07, 0x81, 0x83, 0x87], dtype=np.uint8)
    q = rng.choice(sub_codes, size=(H_Q, D_HEAD)).astype(np.uint8)
    kv = rng.choice(sub_codes, size=(4, BLOCK_TOKENS, D_HEAD)).astype(np.uint8)
    return q, kv, "4页FP8次正规极小值"


CASES = [
    ("random", case_random),
    ("all_zero", case_all_zero),
    ("extreme", case_extreme),
    ("block_boundary", case_block_boundary),
    ("outliers", case_outliers),
    ("all_negative", case_all_negative),
    ("sharp_softmax", case_sharp_softmax),
    ("varlen_short", case_varlen_short),
    ("subnormal_tiny", case_subnormal_tiny),
]


def generate(out_dir: str, seed: int) -> list[dict]:
    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    for name, fn in CASES:
        rng = _case_rng(seed, name)
        q_bits, kv_bits, desc = fn(rng)
        o_ref = msa2_attention(q_bits, kv_bits)
        o_bf16_bits = float_to_bf16_bits(o_ref)
        path = os.path.join(out_dir, f"{name}.npz")
        np.savez_compressed(
            path,
            q_bits=q_bits.astype(np.uint8),
            kv_bits=kv_bits.astype(np.uint8),
            o_ref=o_ref.astype(np.float64),
            o_bf16_bits=o_bf16_bits.astype(np.uint16),
        )
        bf16_err = float(np.max(np.abs(bf16_bits_to_float(o_bf16_bits) - o_ref)))
        manifest.append({
            "name": name,
            "pages": int(kv_bits.shape[0]),
            "desc": desc,
            "o_max_abs": float(np.max(np.abs(o_ref))),
            "bf16_quant_max_abs": bf16_err,
        })
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    return manifest


def main():
    ap = argparse.ArgumentParser(description="生成 MSA2 确定性对抗测试向量")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--seed", type=int, default=42, help="主随机种子")
    args = ap.parse_args()
    manifest = generate(args.out, args.seed)
    print(f"已生成 {len(manifest)} 组向量至 {args.out} (seed={args.seed}):")
    for m in manifest:
        print(
            f"  {m['name']:16s} | pages={m['pages']:3d} | "
            f"o_max={m['o_max_abs']:8.4f} | bf16_qerr={m['bf16_quant_max_abs']:.6e}"
        )


if __name__ == "__main__":
    main()

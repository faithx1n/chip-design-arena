# 追溯矩阵：d02-property-invariant-tests

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 洁净参考实现零误报 | `G2-1_clean_refs_pass` | G2-1 |
| §2 Half-Split RoPE 成对模长与群组合律 | `bug_rope_inplace_alias` (M4 Bug #5) | G2-2 |
| §2 Half-Split 配对平面隔离（区分 Interleaved） | `bug_rope_interleaved` | G2-2 |
| §2 Softmax 大偏移平移不变性与数值稳定 | `bug_softmax_no_max_sub` | G2-2 |
| §2 Attention `1/sqrt(d)` 维度缩放不变性 | `bug_attn_no_sqrt_d_scale` | G2-2 |

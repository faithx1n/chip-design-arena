# 追溯矩阵：d06-adversarial-vector-gen

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 张量结构与有限 FP8 E4M3FN 合法性 | `G2-1_schema_and_fp8_valid` | G2-1 |
| §2.1 离群通道 `|v| >= 12` | `regime_outlier_channels` | G2-2 |
| §2.2 严格全负缩放分数 `< -10` | `regime_all_negative_scores` | G2-2 |
| §2.3 首/末页尖峰 Softmax `max(P) > 0.99` | `regime_sharp_spike_boundary` | G2-2 |
| §2.4 FP8 次正规数 `0x01..0x07` | `regime_fp8_subnormals` | G2-2 |
| §2.5 超大位置 `pos >= 900000` | `regime_large_positions` | G2-2 |
| §2.6 单页边界 `n_pages == 1` | `regime_single_page` | G2-2 |
| §2 确定性复现与种子敏感性 | `G2-3_determinism_and_seed_diversity` | G2-3 |

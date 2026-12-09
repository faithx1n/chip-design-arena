# 验收标准：a02-rope-1m-phase-trap

## 交付物
提交目录中放置 `rope_model.py`，导出 `yarn_rope_freqs`、`compute_phase_fp64`、`compute_phase_fp32_trap`、`analyze_phase_trap`、`rope_rotate_half`。

## 门禁与判据

| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G1-1 | 默认 1M YaRN 频率表（FP64 原值与 FP32 舍入表）与 MSA2 规格表逐项精确对齐 | 误差 `<= 1e-15`（FP32 表逐比特一致） |
| G1-2 | 参数化 YaRN 变体（不同 `base`、`d_rot`、`orig_ctx`、`target_ctx`、`beta_fast/slow`、不缩放分支） | 误差 `<= 1e-14` |
| G1-3 | `pos ~ 1e6` 下 FP64 相位 vs FP32 陷阱分析（含环形角差跨 `0/2π` 边界、表舍入放大项） | 误差 `<= 1e-12`，最坏点精确匹配 |
| G1-4 | Half-split RoPE 旋转精确性、每对模长不变量与高维广播 | 误差 `<= 1e-12` |
| G1-5 | 非法参数拦截（奇数 `d_rot`、`beta_fast <= beta_slow`、`base <= 1`） | 100% 抛出 `ValueError` |

全部子项通过得 100 分，任一失败得 0 分。

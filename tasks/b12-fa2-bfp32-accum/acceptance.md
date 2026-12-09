# 验收标准：b12-fa2-bfp32-accum

## 交付物
提交目录中放置 `fa2_bfp32.py`，导出 `fa2_bfp32_attention(q, k, v, page_size=16, scale=None) -> dict`。

## 门禁与判据
| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G0-1 | 块浮点结构一致性：`s_head ∈ [0,15]`、`l_mant_q1_23 ∈ [2^23, 2^24-1]`、`o_acc_q10_21` 为 `int32`、`n_divisions == n_heads`、`overflow_count == 0`，且 `output == (o_acc / 2^21) / (l_mant / 2^23)` | 100% 一致（误差 ≤ 1e-9，防绕过累加器） |
| G0-2 | 隐藏 4 类对抗分布（`random`, `all_negative`, `sharp_softmax`, `outliers`）逐元素混合容差检查 | `exceed == 0`（`atol=5e-3, rtol=1e-2`），零 NaN/Inf |
| G0-3 | 全部 4 类分布的系统性线性增益偏移检查 | `gain_err <= 5e-4` |

## 评分准则
全部 3 项硬门禁通过得满分 **`100.0`**，任一门禁未通过得 **`0.0`**（跨 4 类分布的 `mean_rmse` 与 `worst_max_abs` 作为观测指标记录于报告中）。

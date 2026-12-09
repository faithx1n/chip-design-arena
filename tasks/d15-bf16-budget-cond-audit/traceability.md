# 追溯矩阵：d15-bf16-budget-cond-audit

| 规格条款 | 检查项 | 门禁 | 实现位置 |
|---|---|---|---|
| §3.1 BF16 编码解析与 `exp==0xFF` NaN/Inf 最高优先拦截 | 注入 `0x7F80`/`0x7FC0`/`0xFF80`，校验 `nan_inf_count` 与 `verdict == "FAIL_NAN_INF"` | G2b | `grader/grade.py::check_nan_inf` |
| §3.1 混合容差 `atol + rtol * |ref|` 与大值合法性 | ±448 精确 BF16 RNE 输出在 `max_abs > 0.3` 时仍判 `"PASS"` | G2a | `grader/grade.py::check_large_mag_pass` |
| §3.1 系统性增益误差 `gain_err <= gain_tol` | BF16 RNE 退化为截断及 0.15% 增益漂移均判 `"FAIL_GAIN_BIAS"` | G2b | `grader/grade.py::check_gain_bias` |
| §3.1 良态通道真实硬件缺陷 | 良态元素（$\kappa < 20$）超限判 `"FAIL_HW_BUG"` 且 `well_cond_exceed_count > 0` | G2b | `grader/grade.py::check_hw_bug` |
| §3.1 灾难性抵消条件数 $\kappa_{h,d}$ 审计 | 55× 抵消向量仅病态点超 `atol` 时判 `"VECTOR_ILL_CONDITIONED"` 且 `max_exceed_cond` 精度匹配 | G2c | `grader/grade.py::check_ill_cond` |
| §3.2 朴素 `max_abs` 与原始 ULP 陷阱识别 | ±448 触发 `naive_abs_would_false_reject`；零点附近微小噪声触发 `naive_ulp_would_false_reject` | G2d | `grader/grade.py::check_metrics_safety` |

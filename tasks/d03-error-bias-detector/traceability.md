# 追溯矩阵：d03-error-bias-detector

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 非有限值拦截 | `test_reject_nan_inf` | G2-2 |
| §2 逐元素 `atol + rtol * |ref|` 判据 | `test_elementwise_and_zero_ref` | G2-1, G2-2 |
| §2 系统性线性增益偏移 `gain_err` 抓 0.1% 缩放错 | `test_catch_0p1_pct_gain_bias` | G2-2 |
| §2 合法随机/极值/尖峰硬件噪声零误报 | `test_legitimate_hw_noise_no_fp` | G2-1 |
| §2 返回指标数值一致性 | `test_metrics_accuracy` | G2-3 |

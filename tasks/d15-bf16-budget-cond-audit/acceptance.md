# 验收标准：d15-bf16-budget-cond-audit

## 门禁

| 门禁 | 检查内容 | 判定标准 |
|---|---|---|
| **G0 接口与隔离** | 独立子进程加载 `bf16_auditor.py`，校验导出函数签名与返回字段完整 | 0 导入错误、无超时、全部标准键类型正确 |
| **G2a 合法硬件零误报** | 精确 BF16 RNE（常规随机、±448 大幅值、近零微幅值）均判定 `"PASS"` | 100% 准确，0 假阳性 |
| **G2b 真实硬件缺陷全捕获** | BF16 NaN/Inf 注入 → `"FAIL_NAN_INF"`；RNE 退化为截断与 0.15% 缩放漂移 → `"FAIL_GAIN_BIAS"`；良态通道单元素错位 → `"FAIL_HW_BUG"` | 100% 准确，0 假阴性 |
| **G2c 条件数误报审计** | 55× 灾难性抵消向量（良态元素 0 超限、仅病态抵消点超 `atol`）→ `"VECTOR_ILL_CONDITIONED"`，且 `max_exceed_cond` 与参考值误差 `< 1e-6` | 精确区分硬件缺陷与病态测试向量 |
| **G2d 朴素指标陷阱识别** | `evaluate_bf16_metrics_safety` 准确识别 ±448 处 `naive_abs_would_false_reject=True` 与近零处 `naive_ulp_would_false_reject=True` | 100% 匹配 |

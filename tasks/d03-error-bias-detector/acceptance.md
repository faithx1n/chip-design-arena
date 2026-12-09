# 验收标准：d03-error-bias-detector

## 交付物
提交目录中放置 `verdict.py`，导出 `evaluate_output(o_dut, o_ref, budget) -> dict`。

## 门禁与判据
| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G2-1 | 6 组隐藏合法硬件量化输出场景（随机、大位置、尖峰、全零、全负、极值） | 6/6 判 `pass=True`（0 误报） |
| G2-2 | 隐藏微妙缺陷与边界场景（0.1% 缩放漂移、单点 NaN、单点超限、头交换、全零直流偏移、大值局部超限、全局 RMSE 超限及形状不匹配） | 全部判 `pass=False` 且 `reasons` 准确命中 |
| G2-3 | 统计指标（`max_abs`/`rmse`/`rel_l2`/`gain_err`/`exceed_count`）数值精度 | 相对误差 ≤ 1e-6 |

# 任务 D03：混合精度数值误差判别器与系统性增益偏移检测器

## 1. 背景与目标

在混合精度注意力硬件验证中曾暴露两类典型验证器漏洞：
1. 全局 `max_abs <= atol or max_rel <= rtol`（取 `or` 过松），放过大值通道的显著绝对误差；
2. 仅查逐元素 `atol = 1e-2` 时，**0.1% 系统性缩放误差（故障注入设计 `m12`）**会被量化噪声容差完全掩盖而逃逸。

你需要交付独立验证器模块 `verdict.py`，导出 `evaluate_output(o_dut, o_ref, budget) -> dict`，在合法硬件量化噪声下 **0 误报**，同时对非有限值、逐元素超限、0.1% 系统缩放偏移、全零参考直流偏移、头错位等缺陷 **100% 检出**。

## 2. 精确接口与判据

### 输入
- `o_dut`、`o_ref`：同形状浮点数组（转为 `float64`）；若形状不匹配必须判 `pass = False`。
- `budget`：字典：
  - `atol`（float，例如 `5e-3`）：逐元素绝对容差；
  - `rtol`（float，例如 `1e-2`）：逐元素相对容差；
  - `gain_tol`（float，例如 `5e-4`）：系统性线性增益偏移容差（`<= 0` 时关闭）；
  - `rmse_tol`（float，可选，例如 `1e-3`）：全局 RMSE 容差（省略或 `<= 0` 时关闭）。

### 统计量与硬规则
1. **非有限值拦截**：若 `o_dut` 包含任何 `NaN` 或 `Inf`，必须直接 `pass = False`，并在 `reasons` 中包含 `"non_finite"`。
2. **逐元素混合容差**：对每个元素计算 `abs_err = |o_dut - o_ref|` 与 `tol = atol + rtol * |o_ref|`；统计 `exceed_count = count(abs_err > tol)`；若 `exceed_count > 0`，`pass = False`，`reasons` 包含 `"elementwise_exceed"`。
3. **系统性增益偏移**：
   - 令 `ref_norm = ||o_ref||_2`；
   - 当 `ref_norm > 1e-6` 时：`gain = sum(o_dut * o_ref) / sum(o_ref * o_ref)`，`gain_err = |gain - 1.0|`；若 `gain_tol > 0` 且 `gain_err > gain_tol`，`pass = False`，`reasons` 包含 `"gain_bias"`；
   - 当 `ref_norm <= 1e-6` 时（全零参考场景）：`gain_err = 0.0`（此时由逐元素 `atol` 拦截任意直流偏移）。
4. **全局 RMSE 检查**：`rmse = sqrt(mean((o_dut - o_ref)^2))`；若配置了 `rmse_tol > 0` 且 `rmse > rmse_tol`，`pass = False`，`reasons` 包含 `"rmse_exceed"`。
5. **返回字典**：
   `{"pass": bool, "max_abs": float, "rmse": float, "rel_l2": float, "gain_err": float, "exceed_count": int, "reasons": list[str]}`。
   其中 `rel_l2 = ||o_dut - o_ref||_2 / ref_norm`（当 `ref_norm > 1e-12`，否则等于 `max_abs`）。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `verdict.py` 的导出接口签名、输入/输出数据格式、容差/判定契约与安全隔离红线（仅限标准库及规格声明依赖） | 内部算法实现、数据结构组织、向量化方式与辅助函数拆分自由设计 |

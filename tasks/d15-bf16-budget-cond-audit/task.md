# 任务 D15：BF16 注意力三联数值门禁、灾难性抵消条件数审计与 RNE 截断偏置检测器

## 1. 工程背景与问题陈述

在 BF16 输出的稀疏注意力硬件验证中，传统的「全局 `max_abs` 门限」或「朴素 ULP 距离门限」会同时产生两类严重判定失误：
1. **假阳性误报（False Kill）**：
   - 在大输出幅值（如 $|O| \approx 448$）处，BF16 自身仅 7-bit 尾数导致 0.5 ULP 已达 `0.333` 以上，全局绝对误差门限会误报完全精确的 BF16 硬件；
   - 在 0 附近（如 $|O| \sim 10^{-6}$），BF16 的 8-bit 指数覆盖 $2^{-126}$ 起，微小加性噪声可跨越数万个原始 uint16 ULP；
   - 当测试向量把大离群值（如 $V = -240$）与小背景（如 $\mathcal{N}(0, 1)$）混在同一通道且发生剧烈正负抵消时，注意力加权和的逐元素条件数
     $$\kappa_{h,d} = \frac{\sum_j P_{h,j} |V_{j,d}|}{\max\!\left(\left|\sum_j P_{h,j} V_{j,d}\right|,\, 10^{-12}\right)}$$
     可飙升至 50× 以上，使完全合法的定点累加硬件在极个别元素上超出常规 `atol` 容差。
2. **假阴性漏检（False Pass）**：
   - 当硬件 BF16 打包器将 IEEE-754 RNE（就近偶数舍入）退化为截断（truncate），或 FP8 反量化存在 0.1% 级系统缩放偏置时，单元素相对误差仍落在 1% 以内，但整体输出存在系统性幅值缩水或漂移。

你需要交付独立的 BF16 数值验证审计模块 `bf16_auditor.py`，在 0 误报合法硬件的前提下精准捕获全部数值缺陷并识别病态条件数测试向量。

## 2. 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **交付文件与导出函数** | 交付 `bf16_auditor.py`，导出 `audit_bf16_output` 与 `evaluate_bf16_metrics_safety` 两个顶层函数 | 内部算法、向量化实现与辅助函数组织自由 |
| **依赖限制** | 仅允许 Python 标准库与 `numpy` | 无额外限制 |
| **返回字段契约** | 严格遵守 §3 定义的返回字典键名、类型与分类枚举值 | 可附带额外调试字段（不覆盖标准键） |

## 3. 函数接口规格

### 3.1 `audit_bf16_output`

```python
def audit_bf16_output(
    o_hw_bf16_u16: np.ndarray,
    o_ref_fp64: np.ndarray,
    weights_p: np.ndarray,
    v_matrix: np.ndarray,
    *,
    atol: float = 5e-4,
    rtol: float = 1e-2,
    gain_tol: float = 5e-4,
    cond_warn_thresh: float = 20.0,
) -> dict:
```

- **输入**：
  - `o_hw_bf16_u16`：形状 `(H, D_v)`、`uint16` 原始 BF16 位模式（`[15]=sign, [14:7]=exp, [6:0]=mant`）；
  - `o_ref_fp64`：形状 `(H, D_v)`、`float64` 精确注意力真值；
  - `weights_p`：形状 `(H, T)`、`float64` Softmax 归一化权重矩阵（每行非负且和为 1）；
  - `v_matrix`：形状 `(T, D_v)`、`float64` Value 矩阵。
- **核心计算约定**：
  1. **BF16 异常拦截**：任意元素满足 `((u16 >> 7) & 0xFF) == 0xFF` 即记为 BF16 NaN/Inf（`nan_inf_count`）；其余元素精确提升为 `float64`（若存在 NaN/Inf，则在有限子集上或置 `0.0` 计算其余数值指标，返回键须全部为标准 Python `int`/`float`/`bool`/`str`）。
  2. **逐元素混合容差**：`exceed_mask = |hw - ref| > atol + rtol * |ref|`。
  3. **系统性增益误差**：当 $\|O_{\text{ref}}\|_2 > 10^{-6}$ 时，
     $$\text{gain\_err} = \left|\frac{\langle O_{\text{hw}}, O_{\text{ref}} \rangle}{\|O_{\text{ref}}\|_2^2} - 1\right|$$
     否则记 `gain_err = 0.0`。
  4. **逐元素条件数**：`cond_map = (weights_p @ |v_matrix|) / max(|weights_p @ v_matrix|, 1e-12)`。
  5. **分级根因裁决 `verdict`**（严格按以下优先级）：
     - 若 `nan_inf_count > 0` → `"FAIL_NAN_INF"`；
     - 否则若存在任意**良态元素**（`cond_map < cond_warn_thresh`）超限（`well_cond_exceed_count > 0`）→ `"FAIL_HW_BUG"`；
     - 否则若 `gain_err > gain_tol` → `"FAIL_GAIN_BIAS"`；
     - 否则若 `exceed_count > 0`（即全部超限元素均为 `cond_map >= cond_warn_thresh` 的病态抵消点，且无增益偏移）→ `"VECTOR_ILL_CONDITIONED"`；
     - 否则 → `"PASS"`。
- **返回字典必含键**：
  - `verdict: str`（上述 5 个枚举值之一）
  - `passed: bool`（仅当 `verdict == "PASS"` 时为 `True`）
  - `nan_inf_count: int`
  - `exceed_count: int`
  - `well_cond_exceed_count: int`
  - `ill_cond_exceed_count: int`
  - `max_abs: float`
  - `gain_err: float`
  - `max_cond: float`
  - `max_exceed_cond: float`（若 `exceed_count == 0` 则为 `0.0`）

### 3.2 `evaluate_bf16_metrics_safety`

```python
def evaluate_bf16_metrics_safety(
    o_hw_bf16_u16: np.ndarray,
    o_ref_fp64: np.ndarray,
    *,
    naive_abs_thresh: float = 1e-2,
    naive_ulp_thresh: int = 4,
) -> dict:
```

- 将 `o_hw_bf16_u16` 与 `o_ref_fp64` 的精确 BF16 RNE 编码 `ref_bf16_u16` 进行比对，计算：
  - `max_abs: float`：`|hw_fp64 - o_ref_fp64|` 最大值；
  - `max_raw_ulp: int`：将每个有限 BF16 映射为保序有符号整数索引（正数 `u16`，负数 `-(u16 & 0x7FFF)`）后与 `ref_bf16_u16` 之间的最大整数距离；
  - `naive_abs_would_false_reject: bool`：当全部元素满足 `|hw - ref| <= 5e-4 + 1e-2 * |ref|` 且 `max_abs > naive_abs_thresh` 时为 `True`；
  - `naive_ulp_would_false_reject: bool`：当全部元素满足 `|hw - ref| <= 5e-4 + 1e-2 * |ref|` 且 `max_raw_ulp > naive_ulp_thresh` 时为 `True`。

## 4. 公开样例与验收

`public/smoke_case.json` 提供了一组最小构造说明；私有评测将使用独立保留种子构造全套 8 类场景（精确 BF16 RNE、±448 大幅值、近零 $10^{-6}$ 噪声、RNE 退化截断、0.15% 系统增益漂移、良态通道真实硬件缺陷、55× 灾难性抵消病态向量、BF16 NaN/Inf 注入）验证全部分类精度与数值误差。

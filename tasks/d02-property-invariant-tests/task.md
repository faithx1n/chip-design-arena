# 任务 D02：RoPE / Softmax / Attention 独立性质不变量测试套件

## 1. 背景与目标

在注意力与旋转位置编码（RoPE）参考模型工程实践中，曾发生经典的验证教训：
- RoPE 实现中 `a, b = x[:, :half], x[:, half:]` 使用切片视图并就地覆盖，导致旋转后成对模长被破坏；
- 常规"与参考实现比对"的测试因为与主实现共用了同一个 `rope_rotate` 辅助函数而完全漏检；
- 最终是独立的**性质不变量测试**（成对模长守恒、旋转群组合律、平移不变性、维度缩放不变性）第一时间抓出了缺陷。

你需要交付不依赖任何参考实现辅助函数的独立性质测试模块 `test_invariants.py`，导出 `run_invariant_checks(rope_fn, softmax_fn, attn_fn) -> dict`，在正确实现上 **0 误报**，并对 4 类隐藏微妙缺陷 **100% 检出**。

## 2. 被测函数接口约定

评分器会向 `run_invariant_checks(rope_fn, softmax_fn, attn_fn)` 传入三个待测可调用对象：

1. `rope_fn(x: np.ndarray, pos: np.ndarray, theta: float = 10000.0) -> np.ndarray`
   - `x`：形状 `(N, D)`（`D` 为偶数，`float64`）；
   - `pos`：形状 `(N,)`（整数或浮点位置序列）；
   - 采用 **Half-Split RoPE** 约定：配对为 `(i, i + D/2)`（`0 <= i < D/2`），频率 `freq[i] = theta ** (-2*i / D)`，旋转角 `angle = pos * freq[i]`：
     - `y[:, i] = x[:, i] * cos(angle) - x[:, i + D/2] * sin(angle)`
     - `y[:, i + D/2] = x[:, i] * sin(angle) + x[:, i + D/2] * cos(angle)`
2. `softmax_fn(logits: np.ndarray) -> np.ndarray`
   - `logits`：形状 `(..., K)`，沿最后一维（`axis=-1`）计算数值稳定的 Softmax，返回同形状概率数组。
3. `attn_fn(q: np.ndarray, k: np.ndarray, v: np.ndarray) -> np.ndarray`
   - `q`：`(T_q, D)`，`k`：`(T_k, D)`，`v`：`(T_k, D_v)`；
   - 计算标准缩放点积注意力 `softmax((q @ k.T) / sqrt(D)) @ v`，返回 `(T_q, D_v)`。

## 3. 必须实现的接口与返回契约

- 模块文件：`test_invariants.py`
- 导出函数：`run_invariant_checks(rope_fn, softmax_fn, attn_fn) -> dict`
- 返回字典：
  ```python
  {
      "passed": bool,           # 所有性质不变量全部通过为 True，任一失败为 False
      "checks": dict[str, bool],# 各条独立性质检查的通过情况（至少包含 3 项具名检查，即 len(checks) >= 3）
      "failed": list[str],      # 失败检查项名称列表（passed=True 时必为空列表）
  }
  ```
- 健壮性要求：当被测实现产生 `NaN`/`Inf` 或抛出数值异常时，`run_invariant_checks` 不得未捕获崩溃，而应将该项记为失败并返回 `passed = False`。
- 独立性要求（硬门禁 `G0_pure_invariant_ast`）：只允许通过纯代数与几何性质不变量验证（如零位恒等、Half-Split 成对模长守恒与 2D 平面隔离、群组合律、大偏移平移不变性、零填充维度缩放不变性、常数 V / 置换不变性等），**不依赖外部或共享实现代码，且禁止在 `test_invariants.py` 中直接调用（含 `getattr` 动态获取）`cos` / `sin` / `tan` / `exp` / `expm1` / `exp2` / `softmax` 等闭式参考初等函数重算参考公式进行输出比对**；违反该规则将被 `G0_pure_invariant_ast` 静态 AST 门禁直接判 `0.0` 分。

## 4. 评分与验证效率优化维度

- **硬门禁（未全部通过得 `0.0` 分）**：通过 `G0_pure_invariant_ast` 纯不变量静态 AST 审计、`G2-1` 多组等价洁净实现 `0` 误报、以及 `G2-2` 全部 4 类隐藏缺陷 `100%` 检出。
- **连续效率评分（通过全部硬门禁后得 `(60.0, 100.0)` 分，参考基线锚定 `80.0` 分）**：在 100% 检出全部缺陷的前提下，按以下两个越小越优的确定性维度综合计分：
  1. **被测算子张量评测开销（`eval_elems`）**：单次 `run_invariant_checks` 调用中被测函数 `rope_fn`、`softmax_fn`、`attn_fn` 累计处理的输入张量元素总数（越小代表回归验证越轻量高效）；
  2. **测试套件 AST 结构简洁度（`ast_nodes`）**：去除注释与模块/函数文档字符串后的 Python 有效 AST 节点总数（免疫单行分号压缩，鼓励高信噪比、无冗余的紧凑代数不变量表达）。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `test_invariants.py` 的导出接口签名、输入/输出数据格式、容差/判定契约与安全隔离红线（仅限标准库及规格声明依赖） | 内部算法实现、数据结构组织、向量化方式与辅助函数拆分自由设计 |

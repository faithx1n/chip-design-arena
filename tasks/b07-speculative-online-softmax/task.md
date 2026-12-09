# 任务 B07：推测式 Online Softmax 快/慢路径微架构模型

## 1. 背景与目标

根据 MiniMax-M4 技术报告 [p20]：MSA2 的 TopK 索引器按**索引分数降序**输出选中的稀疏 KV 块，因此稀疏遍历时最早访问的块几乎总是包含全局最大分数，后续块的局部最大值 `page_max` 很少超过当前运行最大值 `m_run`。

利用 Online Softmax 对参考值 `m` 的平移不变性（只要分子分母共用同一个 `m`），硬件可以采用**推测式快/慢路径微架构**：
- **快路径（Speculation Hit / Skip Rescale）**：当 `page_max <= m_run + threshold` 时，跳过对旧累加器 `o_acc` 与 `l_run` 的重缩放（消除昂贵的 `alpha = exp(m_old - m_new)` 读写与乘法），直接以 `m_run` 为参考累加当前页 `P_p = exp(S_p - m_run)`；
- **慢路径（Speculation Violation / Rollback & Rescale）**：当 `page_max > m_run + threshold` 时，触发回退重缩放，更新 `m_new = page_max`、`alpha = exp(m_run - m_new)`，对旧 `l_run` 和 `o_acc` 乘以 `alpha` 后再累加当前页。

请交付独立 Python 模块 `spec_softmax.py`，导出 `speculative_online_softmax(page_scores, page_values, threshold=0.0) -> dict`。

## 2. 精确接口与行为规格

### 输入
- `page_scores`：浮点数组，形状 `(n_pages, b_k)`（`n_pages >= 1`, `b_k >= 1`，转为 `float64`）；
- `page_values`：浮点数组，形状 `(n_pages, b_k, d_val)`（转为 `float64`）；
- `threshold`：非负浮点数，默认 `0.0`（推测容差门限，必须满足 `threshold >= 0.0`）。

### 逐页执行语义（FP64）
1. **第 0 页（`p = 0`，初始化路径 `"init"`）**：
   - `m_run = max(S_0)`
   - `P_0 = exp(S_0 - m_run)`
   - `l_run = sum(P_0)`
   - `o_acc = P_0 @ V_0`（形状 `(d_val,)`）
   - 路径记录为 `"init"`（第 0 页不计入 `fast_path_pages` 也不计入 `slow_path_pages`）。
2. **后续页（`p = 1 .. n_pages - 1`）**：
   - `page_max = max(S_p)`
   - **快路径（`page_max <= m_run + threshold`）**：
     - 保持 `m_run` 不变，跳过旧累加器重缩放；
     - `P_p = exp(S_p - m_run)`
     - `l_run = l_run + sum(P_p)`
     - `o_acc = o_acc + P_p @ V_p`
     - `fast_path_pages += 1`，路径记录 `"fast"`。
   - **慢路径（`page_max > m_run + threshold`）**：
     - `m_new = page_max`
     - `alpha = exp(m_run - m_new)`
     - `P_p = exp(S_p - m_new)`
     - `l_run = l_run * alpha + sum(P_p)`
     - `o_acc = o_acc * alpha + P_p @ V_p`
     - `m_run = m_new`
     - `slow_path_pages += 1`，路径记录 `"slow"`。
3. **最终归一化**：
   - `output = o_acc / l_run`（形状 `(d_val,)`，`float64`）。
4. **统计量**：
   - `skip_rate = fast_path_pages / (n_pages - 1)`（当 `n_pages > 1`，否则为 `0.0`）；
   - `fast_path_pages + slow_path_pages == n_pages - 1` 恒成立。

### 返回字典
```python
{
    "output": np.ndarray,           # float64, shape (d_val,)
    "n_pages": int,
    "fast_path_pages": int,
    "slow_path_pages": int,
    "skip_rate": float,
    "per_page_path": list[str],     # 长度 n_pages，元素为 "init" / "fast" / "slow"
    "final_m": float,
}
```

## 3. 公开样例

见 `public/cases.json`。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `spec_softmax.py` 的导出接口签名、输入/输出数据格式、容差/判定契约与安全隔离红线（仅限标准库及规格声明依赖） | 内部算法实现、数据结构组织、向量化方式与辅助函数拆分自由设计 |

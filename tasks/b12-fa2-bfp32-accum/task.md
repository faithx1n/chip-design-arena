# 任务 B12：FlashAttention-2 块浮点累加器（`FA2_BFP32`）位真架构模型

## 1. 背景与目标

在 MSA2 主分支中，单查询需遍历多达 128 页（2048 token）稀疏 KV，Value 范围覆盖 FP8 E4M3FN 全域 `[-448.0, +448.0]`。若采用传统纯定点 `Q20.11` 累加器保存未归一化输出 `O_true = Σ P_j V_j`：
- 为防 2048 token 累加溢出必须留出 20 位整数位，导致小数位仅剩 11 位（量化步长 `2^-11 ≈ 4.88e-4`），在 `all_negative` 等均匀低幅值场景下容易造成系统性增益偏置超标（`gain_err > 5e-4`）；
- 若在每页内执行除法归一化，则会引入 `128 头 × 128 页 = 16,384` 次昂贵的硬件除法/倒数操作。

**`FA2_BFP32` 块浮点累加器架构**完美解决该矛盾：
- 每个查询头 `h` 维护一个 **4-bit 无符号 2 次幂共享指数 `s_h ∈ [0, 15]`**，使得缩放后的分母尾数 `l_mant = l_run / 2^(s_h)` 恒落于 `[1.0, 2.0)`（以无符号 24-bit `Q1.23` 表示，`l_mant_q1_23 ∈ [2^23, 2^24 - 1]`）；
- 所有输出维度共享 `s_h`，即 `O_true[h, d] = (o_acc_q10_21[h, d] / 2^21) · 2^(s_h)`；
- 由于 `|O_true / l_run| <= max(|V|) <= 448.0` 且 `l_mant < 2.0`，缩放后累加器幅值恒满足 `|O_true / 2^(s_h)| < 896.0 < 1024.0`，**严格无溢出落入有符号 32-bit `Q10.21`（1 符号 + 10 整数 + 21 小数，`[-1024, +1024)`）**，同时保留完整 21 位小数精度（`2^-21 ≈ 4.77e-7`）；
- 页内零除法（仅需 2 次幂移位 `2^(-s_h)`），**仅在查询结束时对每个头做 1 次最终倒数归一化** `O_out[h] = (o_acc_q10_21[h] / 2^21) / (l_mant_q1_23[h] / 2^23)`。

请交付独立 Python 位真模型 `fa2_bfp32.py`，导出 `fa2_bfp32_attention(q, k, v, page_size=16, scale=None) -> dict`。

## 2. 精确接口与位真语义

### 输入
- `q`：浮点数组，形状 `(n_heads, d_head)`；
- `k`：浮点数组，形状 `(seq_len, d_head)`；
- `v`：浮点数组，形状 `(seq_len, d_val)`（数值范围覆盖 `[-448.0, +448.0]`）；
- `page_size`：`int`，默认 `16`（将 `seq_len` 切分为连续页 `t0:t1`）；
- `scale`：可选 `float`，若为 `None` 则默认 `1.0 / sqrt(d_head)`。

### 每头位真 `FA2_BFP32` 流程
对每个头 `h ∈ [0, n_heads - 1]`：
1. 逐页遍历 `p = 0, 1, ...`：
   - 计算页内打分 `S_p = (q[h] @ K_p.T) * scale` 与页最大值 `m_page = max(S_p)`；
   - 第 0 页：`m_new = m_page`，`P_p = exp(S_p - m_new)`，`l_new = sum(P_p)`（恒 `>= 1.0`）；
     - `s_new = clip(floor(log2(l_new)), 0, 15)`；
     - `l_mant_q1_23 = clip(rint((l_new / 2^s_new) * 2^23), 1, 2^24 - 1)`；
     - `o_real = (P_p @ V_p) / 2^s_new`，就近偶数舍入量化为 `int32` `Q10.21`：`o_acc = clip(rint(o_real * 2^21), -2^31, 2^31 - 1)`（统计量化前超出 `[-2^31, 2^31 - 1]` 的元素数至 `overflow_count`）；
   - 后续页：`m_new = max(m_run, m_page)`，`alpha = exp(m_run - m_new)`，`P_p = exp(S_p - m_new)`；
     - `l_old = (l_mant_q1_23 / 2^23) * 2^s_h`，`l_new = l_old * alpha + sum(P_p)`；
     - `s_new = clip(floor(log2(l_new)), 0, 15)`；
     - `l_mant_q1_23 = clip(rint((l_new / 2^s_new) * 2^23), 1, 2^24 - 1)`；
     - 仅通过 2 次幂缩放更新旧 `Q10.21` 累加器（**无页内除法**）：
       `o_real = (o_acc / 2^21) * (alpha * 2^(s_h - s_new)) + (P_p @ V_p) / 2^s_new`；
     - 就近偶数舍入量化回 `int32` `Q10.21` 并累计 `overflow_count`，更新 `m_run = m_new, s_h = s_new`。
2. **查询末尾唯一一次归一化**：
   - `output[h] = (o_acc_q10_21[h] / 2^21) / (l_mant_q1_23[h] / 2^23)`；
   - 记录总除法次数 `n_divisions = n_heads`（每头仅 1 次）。

### 返回字典
```python
{
    "output": np.ndarray,        # float64, shape (n_heads, d_val)
    "s_head": np.ndarray,        # uint8, shape (n_heads,), 值域 [0, 15]
    "l_mant_q1_23": np.ndarray,  # uint32, shape (n_heads,), 值域 [2^23, 2^24 - 1]
    "o_acc_q10_21": np.ndarray,  # int32, shape (n_heads, d_val)
    "n_divisions": int,          # 严格等于 n_heads
    "overflow_count": int,       # 合法输入下应为 0
}
```

## 3. 公开样例

见 `public/spec.json`。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `fa2_bfp32.py` 的导出接口签名、输入/输出数据格式、块浮点位真语义与安全隔离红线（仅限标准库及规格声明依赖） | 内部算法实现、数据结构组织、向量化方式与辅助函数拆分自由设计 |

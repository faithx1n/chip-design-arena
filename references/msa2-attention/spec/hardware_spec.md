# MSA2 硬件规格摘录（基于 MiniMax-M4 技术报告）

> 来源：MiniMax-M4 Technical Report（2026-12-03，官方发布页：https://www.minimax.io/blog/m4）。
> 页码引用格式为 `[pN]`，数值与公式均摘自报告原文；报告未披露的实现边界说明见文末第 11 节。

---

## 1. 主分支（Main Branch）[p5–p6, Eq.1–2]

- $H_q = 128$ 查询头，**$H_{kv} = 1$**（单一共享 KV 头）
- 每 token 每层缓存**一个** 256 维共享向量 $c_j$，同时服务 key 和 value
- $d_h = 256$，**$d_R = 64$**（RoPE 只施加在 64 维）

```text
c_j = [c_j^R ; c_j^N]              # 256 维，R 是 64 维旋转子空间，N 是 192 维非旋转
k_j = [R_j c_j^R ; c_j^N]          # 256 维 key
v_j = c_j^N                        # 192 维 value —— 只有非旋转部分
```

注意力计算：

```text
o_{h,i} = Σ_{j∈S_i} softmax_{j∈S_i}( ⟨q_{h,i}, k_j⟩ / √256 ) · v_j
S_i = { j : j ≤ i, j ∈ ∪_{b∈A_i} B_b }
```

- $q_{h,i} \in \mathbb{R}^{256}$ 是经过 per-head normalization 和 partial RoPE 的第 $h$ 个查询头
- 128 个头输出拼接后投影回 hidden size
- 缩放因子 $\sqrt{d_h} = \sqrt{256} = \mathbf{16}$
- 相对初代 MSA，per-token KV 占用降 4×，kernel arithmetic intensity 提升一个数量级以上

**为什么 value 仅取 192 维** [p6]：如果 value 复用完整的旋转向量 $k_j$，注意力输出会继承绝对位置信息；逆向旋转抵消只在精确算术下成立——当中间表示以 BF16 或 FP8 存储时，旋转对内的离群通道会造成不可逆的舍入误差，尤其在自注意力位置（$j = i$）上尾随 token 的 value 梯度会出现严重相对误差。限制 $v_j$ 到 192 维避免了逆向旋转。

---

## 2. 块稀疏结构 [p6, p14]

- 块大小 **$B_k = 16$** token
- 每 query 选 **$k = 128$** 块，**所有 128 个查询头共享同一次选择 $A_i$**
- 注意力预算 $128 \times 16 = \mathbf{2048}$ token
- 候选块数（1M 上下文）：$1,048,576 / 16 = \mathbf{65,536}$
- **块 ID 恰好 16 bit** [p14]
- 16-token 块显著缩小候选池与索引位宽，并保证单块 KV 在 8-bit 精度下恰好对齐 4 KiB HBM/SSD 传输粒度（$16 \times 256 \times 1\text{ B} = 4096\text{ B}$）

---

## 3. 索引分支（Index Branch）[p6, Eq.3–5]

### 3.1 投影
- **$H_I = 16$** 个索引查询头，**1 个索引键头**，**$d_I = 128$**
- RoPE 施加在 $d_I$ 的 **64 维**上

```text
[q_1,i^I ; ... ; q_16,i^I] = RoPE( Norm( W^{IQ} x_i^I ) )
k_j^I                      = RoPE( Norm( W^{IK} x_j^I ) )
```

### 3.2 4→1 键压缩（Softmax 加权池化）

每 16-token 块内，把 4 个连续索引键压成 1 个代表键，权重由**每层学习查询 $\hat{q} \in \mathbb{R}^{128}$** 决定：

```text
k̄_W^I = Σ_{j∈W} w_j · k_j^I
w_j   = exp( q̂ᵀ k_j^I / √128 ) / Σ_{t∈W} exp( q̂ᵀ k_t^I / √128 )
```

- 压缩后每 16-token 块留 **4 个压缩键**，索引计算量与键缓存存储同步降 4×
- 主分支仍在未压缩的 key 和 value 上计算注意力；TopK 候选块数保持不变 [p14]

### 3.3 打分函数（双重 Max）

```text
score(i,b) = max_{h ≤ 16}  max_{W ⊆ B_b}  ⟨ q_{h,i}^I , k̄_W^I ⟩ / √128
A_i        = TopK_b( score(i,b), 128 )
```

每块计算 $4\text{ 窗口} \times 16\text{ 头} = 64$ 个 128 维点积并取最大。

### 3.4 强制包含规则
> "the first block of the sequence and the local blocks of the query are always included in A_i" [p6]

序列首块与 query 的局部块始终包含，不参与 TopK 竞争。

### 3.5 数值精度 [p11, p14]
- 索引器 $q / k$：**block-scaled FP4 量化**，反量化后以 **BF16** 算分
- TopK 选择分数：**FP16**
- 主分支：**FP8 E4M3** $q, k, v$（无 block scaling）；KV cache 位宽 **8-bit**

---

## 4. TopK 32-bit 保序打包键 [p14]

> "To accelerate TopK computation, MSA2 uses FP16 selection scores. At a 1M-token context length, 16-token blocks yield 65,536 candidates, whose block IDs fit in 16 bits. We further pack each score's order-preserving 16-bit encoding together with its block ID into a single 32-bit key, enabling native 32-bit comparisons and subgroup-level reductions to process scores and IDs jointly."

- 将 FP16 分数映射为**保序 16-bit 无符号整数编码**（正数翻转符号位，负数全位取反），使整数大小序与浮点大小序完全一致
- `key32 = (score16 << 16) | block_id16`
- 一次 32-bit 无符号比较同时决定分数与确定性 tie-breaking

---

## 5. 前瞻调度（Indexer Lookahead）[p7, Eq.6]

- 前瞻距离 **$m = 2$**：第 $n \ge 2$ 层的索引分支取第 $n-2$ 层 attention 之后、MoE 之前的残差流 $x'_{n-2}$；$n < 2$ 时取本层输入
- 每层保留独立索引参数（$W^{IQ}, W^{IK}$, normalizations, $\hat{q}$）
- 提供两个 MoE 块加一个 attention 块的时间窗口，用于重叠索引计算、专家通信与 SSD KV 异步预取

---

## 6. 训练时索引分支监督 [p7]

- 索引分支从主干 detach
- 用 KL loss 对齐：每个索引头对齐其组内 $H_q / H_I = 8$ 个查询头在选中 token 上的平均注意力分布

---

## 7. MFlashKV [p21]

- HBM 常驻：活跃 session 的压缩索引、pinned sink blocks、local blocks、缓存历史 KV
- SSD（本地或远端）：完整历史，按 **4 KiB 页对齐**组织读取与缓存分配
- 规划器（planner）在每个 request 和 layer 内完成跨 query 去重、缓存命中解析与缺失块 HBM 槽位预留
- 提交内核与完成内核分离，I/O 在飞期间无轮询内核常驻

---

## 8. 推测式 Online Softmax [p20]

- TopK 按索引分数降序输出选中 KV 块，最先访问的块几乎总包含真实最大值，running max 很少更新
- 推测式跳过 per-block max reduction 与输出 rescaling，违例时回退完整 online softmax 更新，实测加速约 10%

---

## 9. 索引器独立部署 [p20]

- 在高互联超节点上可将索引分支物理独立部署到单独设备组，端到端时延降约 10%、吞吐损失 < 2%

---

## 10. 计算量估算（每 query 每层）

| 分支 | 计算量 |
|---|---|
| 索引打分 | $65,536 \text{ 块} \times 4 \text{ 窗口} \times 16 \text{ 头} \times 128 \text{ 维} = \mathbf{537\text{M MAC}}$ |
| 主分支分数 | $128 \text{ 头} \times 2048 \text{ token} \times 256 \text{ 维} = 67.1\text{M MAC}$ |
| 主分支值累加 | $128 \text{ 头} \times 2048 \text{ token} \times 192 \text{ 维} = 50.3\text{M MAC}$ |
| 主分支合计 | **117M MAC** |

---

## 11. 报告未披露细节与上游对齐说明

以下项经结合 `MiniMax-AI/MSA`（`MiniMax_Sparse_Attention_v2.pdf` Appendix B.2）核对并在本规格中完成冻结：

1. **主分支 KV Cache 预旋转与输出精度（已核实对齐）**：主分支 KV Cache 存储的是已完成 per-head RMSNorm 与前 64 维 partial RoPE 的 256 维 OCP FP8 E4M3FN 向量（无 block scaling），注意力核直读 $K = \text{KV}[0:255]$、$V = \text{KV}[64:255]$ 并输出 BF16。
2. **RoPE 参数（已核实）**：`theta = 500000`、half-split 配对（施加在 KV 写入与 Q 投影路径，详见子题 `a02` / `c02`）。
3. 其余索引/系统路径约定（`local blocks` 窗口块数、TopK 同分 `block_id` tie-breaking、FP4 分组大小、HBM 槽位保护、3D RoPE 分配、索引头分组映射）均在对应赛道子题 `task.md` 中作无歧义冻结。

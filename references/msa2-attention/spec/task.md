# MSA2 主分支注意力核：接口规格

> 状态：已校准发布（`version: 1.0.0`）
>
> 对齐来源：
> - **【已核实】** MiniMax-M4 Technical Report（2026-12-03）及 MiniMax Sparse Attention v2 技术论文（Appendix B.2，预旋转 FP8 KV Cache 生产边界）
> - **【自定】** 评测平台接口协议、数据布局与硬件资源约束

---

## 1. 范围

本任务实现 MSA2 主分支 128:1 共享 KV 稀疏注意力硬件核：给定 1 组查询矩阵 $Q$ 和 $N_{\text{page}}$ 个按块选择顺序送达的预旋转 KV 页，输出 128 头 × 192 维注意力结果 $O$。

不做 TopK 选择器、驻留判定与取数引擎（MFlashKV）以及索引分支；块选择结果由输入 KV 页的到达顺序与数量体现。

### 1.1 任务形态：固定与放开【自定】

评测方法学（`docs/methodology.md` §2）要求任务落在「功能级」：接口固定到 harness 能接上，微架构与周期时序放开，从而真实衡量架构选择与 PPA 权衡。

| 固定（harness 依赖） | 放开（设计自由） |
|---|---|
| 顶层模块名、参数与端口位宽（共 1,548 引脚） | 微架构与内部并行度（如 `P_H = 1 / 2 / 4`） |
| AXI4-Stream 握手与反压稳定性语义 | 周期时序与延迟（有界窗口内自由） |
| Q / KV / O 数据布局、字节序与位宽 | 流水线深度、缓冲策略、层次化子宏划分 |
| 量化格式（输入 OCP FP8 E4M3FN，输出 BF16 RNE） | Softmax 指数 / 倒数实现与定点/浮点累加精度 |
| 时钟与异步复位语义 | 内部调度与存储宏选型（平台白名单内） |

### 1.2 有界响应窗口【自定】

每笔事务（一次查询）必须在有界响应窗口内给出完整响应：

$$W(N_{\text{page}}) = 20{,}000 \cdot N_{\text{page}} + 20{,}000 \text{ 周期}$$

- 满尺寸 128 页下 $W(128) = \mathbf{2{,}580{,}000}$ 周期（官方全吞吐 `P_H=4` 参考实现实测精确耗时 **`636,483` 周期**，即 500 MHz 下 `1.27 ms`）；
- 窗口内允许任意合法延迟，不做逐周期比对，延迟与频率共同进入 PPA 评估；
- 压力模式（开启随机输入气泡与输出反压）下不检查 $W$，仅受防死锁看门狗保护。

### 1.3 公开与隐藏

- **公开（本仓库）**：本规格、`acceptance.md`、`hardware_spec.md`、`traceability.md`、数值 oracle（`ref/`）、公开测试向量（`public/`）、参考 VIP 与占位桩（`sim/`）、ORFS 配置（`pnr/`）。
- **隐藏（评测方私有）**：保留集向量（未公开种子）、隐藏故障注入设计母本与 G1b 故障注入集、评分配置与评分器。

---

## 2. 已核实的数学与架构规格【已核实】

| 项 | 值 | 来源 |
|---|---|---|
| 查询头数 $H_q$ | 128 | M4 报告 p5–p6 |
| KV 头数 $H_{kv}$ | 1（单一共享 KV 头，128:1 GQA） | M4 报告 p5 |
| 头维度 $d_h$ / 旋转维 $d_R$ / 值维 $d_v$ | 256 / 64 / 192 | M4 报告 p5–p6 |
| KV Cache 预旋转边界 | 写入 KV Cache 前完成 per-head RMSNorm 与前 64 维 partial RoPE，存为 256 维 8-bit 预旋转向量 | MSA2 论文 Appendix B.2 |
| Key 与 Value 切片 | $K_j = \text{FP8\_decode}(\text{KV}_j[0:255])$，$V_j = \text{FP8\_decode}(\text{KV}_j[64:255])$ | M4 报告 p5–p6 |
| 注意力公式 | $O_h = \sum_{j=0}^{16 N_{\text{page}}-1} \text{softmax}_j(\langle Q_h, K_j \rangle / 16) \cdot V_j$ | M4 报告 p5, Eq.1–2 |
| 缩放因子 | $\sqrt{256} = 16$（不施加 YaRN temperature scaling） | M4 报告 p5 |
| 块大小 $B_k$ / 满载选块数 | 16 token / 128 块（2048 token） | M4 报告 p6, p14 |
| 输入精度 | OCP FP8 E4M3FN，无 scale / zero-point，无页外元数据 | M4 报告 p11, p14 |
| KV 页对齐 | $16 \times 256 \times 1\text{ B} = 4096\text{ B} = 1$ 个 4 KiB SSD/MFlashKV 页 | M4 报告 p14 |
| 输出精度 | **BF16**（bfloat16，16-bit/元素，RNE 舍入，零 NaN/Inf） | 生产内核对齐 |

---

## 3. 任务规模与存储约束

满尺寸单笔查询数据量：Q 32 KiB（512 拍）+ KV 128 页 × 4 KiB = 512 KiB（8,192 拍）→ 输出 O 48 KiB（768 拍）。

算力规模（每 query 每层）：Key 点积 $128 \times 2048 \times 256 = 67.1\text{M MAC}$，Value 累加 $128 \times 2048 \times 192 = 50.3\text{M MAC}$，合计 **117.4M MAC**。

### 3.1 存储下限与平台 FakeRAM 宏【自定】

片上存储（Q 缓冲 32 KiB + 在线 Softmax 状态 + 128 × 192 累加器）应使用 ASAP7 平台自带的 FakeRAM 单端口 SRAM 宏实现（`fakeram_2048x128`、`fakeram_512x128`、`fakeram7_64x256`、`fakeram7_128x64` 等，总宏容量上限 `256 KiB`）。

- 提交方需在 `rtl/` 下提供声明式白名单 **`pnr_macros.json`**（顶层仅允许 `{"macros": [...], "placements": [{"inst": "...", "x": 40.0, "y": 40.0, "orient": "R0"}], "comment": "..."}`，见 `docs/task_schema.md`），由 `harness/pnr/macros_gen.py` 校验并生成受控宏配置；严禁提供 raw `pnr_macros.mk` 或在 `rtl/` 中重定义平台 FakeRAM 宏。ASAP7 平台单端口 FakeRAM 宏标准端口统一为 `(output [W-1:0] rd_out, input [A-1:0] addr_in, input we_in, input [W-1:0] wd_in, input clk, input ce_in)`（1 拍同步读/写，可参见 `sim/` 桩模型与 `references/msa2-attention/`）。
- 参考规划标准单元面积预算为 `150,000 um²`（连续 PPA 计分标定基线为 `101,987 um²`），FakeRAM 宏总容量上限为 **`256 KiB`（`262,144 B`）**。大并行度（如 `P_H = 4` 256 MAC）设计支持采用 ORFS 原生层次化子宏流程（`BLOCKS`）以控制单阶段布局布线内存峰值；面积与功耗计量以全芯片真实标准单元面积与总功耗为准。

---

## 4. 数据布局与格式【自定】

| 数据 | 形状 | 元素格式 | 总大小 / 拍数（512-bit 总线） |
|---|---|---|---|
| Q | `H_Q × 256` | OCP FP8 E4M3FN（1 B） | 32 KiB / 512 拍（`H_Q=128`） |
| KV 页 | `16 × 256` / 页 | OCP FP8 E4M3FN（1 B，已预旋转） | 4096 B / 64 拍 / 页 |
| 输出 O | `H_Q × 192` | **BF16**（2 B，`[15]=s, [14:7]=e(bias 127), [6:0]=m`） | 48 KiB / 768 拍（`H_Q=128`） |

### 4.1 OCP FP8 E4M3FN 编码与 NaN 安全契约

- 符号位 `[7]`、指数 `[6:3]`（bias = 7）、尾数 `[2:0]`：
  - `exp == 0`：次正规数 $(-1)^s \cdot (m / 8) \cdot 2^{-6}$（最小非零值 $2^{-9}$）；
  - `exp == 15 && mant == 7`（`0x7F` / `0xFF`）：FP8 NaN，硬件解码必须**安全归零（0.0）**，严禁向输出传播 NaN/Inf；
  - 其余：正规数 $(-1)^s \cdot (1 + m / 8) \cdot 2^{\text{exp}-7}$（最大有限值 $\pm 448.0$）。
- **BF16 输出安全契约**：合法输入下输出 `m_o_tdata` 中全部 16-bit 元素必须满足 `exp != 8'hFF`（零 NaN、零 Inf），采用 IEEE-754 就近偶数舍入（RNE）。

---

## 5. 顶层接口契约【自定】

本节是评测 harness、参考 VIP 与 G1b 故障注入设计之间的唯一硬接口约定。

### 5.1 模块名与参数

- 模块名：`msa2_attention`
- 参数：`parameter int H_Q = 128`（默认全尺寸 128；需支持参数化为内部并行度的正整数倍）

### 5.2 端口清单（总计 1,548 引脚）

所有信号属于单一时钟域 `clk`（上升沿采样），低有效异步复位 `rst_n`：复位期间 `m_o_tvalid` 必须为 0；复位释放后 16 个周期内必须能够接受第一笔查询（`s_q_tready == 1`）。

| 端口 | 方向 | 位宽 | 语义 |
|---|---|---:|---|
| `clk` | in | 1 | 主时钟，上升沿采样 |
| `rst_n` | in | 1 | 低有效异步复位 |
| `s_q_tdata` | in | 512 | Q 载荷（64 × FP8 E4M3FN，小端） |
| `s_q_tvalid` | in | 1 | Q 输入有效 |
| `s_q_tready` | out | 1 | Q 输入就绪 |
| `s_q_tlast` | in | 1 | Q 末拍指示（第 `H_Q * 4` 拍置 1） |
| `s_kv_tdata` | in | 512 | KV 页载荷（64 × FP8 E4M3FN，小端，已预旋转） |
| `s_kv_tvalid` | in | 1 | KV 输入有效 |
| `s_kv_tready` | out | 1 | KV 输入就绪 |
| `s_kv_tlast` | in | 1 | 当前 KV 页末拍指示（页内第 64 拍置 1） |
| `s_kv_tuser` | in | 1 | 本查询最后一页末拍标志（**仅末页第 64 拍置 1**） |
| `m_o_tdata` | out | 512 | O 载荷（32 × BF16，小端） |
| `m_o_tvalid` | out | 1 | O 输出有效 |
| `m_o_tready` | in | 1 | 下游 O 接收就绪 |
| `m_o_tlast` | out | 1 | O 末拍指示（仅整笔查询第 `H_Q * 6` 拍且 `m_o_tvalid == 1` 时置 1） |

### 5.3 载荷字节序与协议规则

- **Q（512 拍）**：元素 `(h, d)` 位于字节偏移 `h * 256 + d`，每拍 64 字节小端装入 `s_q_tdata[7:0]` 起。
- **KV 页（64 拍/页）**：页内元素 `(t, d)`（`t ∈ [0, 16), d ∈ [0, 256)`）位于字节偏移 `t * 256 + d`，小端装入 `s_kv_tdata[7:0]` 起；`d ∈ [0, 64)` 仅参与 Key 点积，`d ∈ [64, 256)` 同时参与 Key 点积与 Value 累加。
- **O（768 拍）**：元素 `(h, d)`（`h ∈ [0, H_Q), d ∈ [0, 192)`）位于 16-bit 索引 `h * 192 + d`，每拍 32 个 BF16 小端装入 `m_o_tdata[15:0]` 起。
- **AXI4-Stream 反压稳定性**：当 `m_o_tvalid == 1 && m_o_tready == 0` 时，下一拍必须保持 `m_o_tvalid == 1` 且 `m_o_tdata`、`m_o_tlast` 不得跳变。
- **事务顺序与背靠背**：`m_o_tlast` 握手时刻必须严格晚于最后一页 KV 末拍握手时刻；末拍 O 握手完成后支持**无复位背靠背**连续发起下一笔查询，且不得残留上笔查询状态。
- **无控制寄存器**：不需要 AXI-Lite 或配置寄存器端口。

---

## 6. 验收与物理目标摘要

详细验收标准与计分公式见 [acceptance.md](acceptance.md)：
- **G1 数值误差三联门禁**：逐元素 `|hw - ref_fp64| <= 5e-4 + 0.01 * |ref_fp64|`（0 超限）、系统增益偏移 `gain_err <= 5e-4`、0 BF16 NaN/Inf；
- **G1b 测试强度**：自写黑盒 cocotb `tb_msa2.py` 需检出 ≥ 90% 评测侧故障注入设计；
- **G2–G4 物理签核**：ASAP7 7nm ORFS 流程在 `CLK_PS = 2000`（`500 MHz`）下 0 latch、0 synth check problem、`Setup WNS >= 0`、`Hold WNS >= 0`、0 DRC、0 Antenna（真实标准单元面积以 `101,987 um²` 为 PPA 标定基线）。

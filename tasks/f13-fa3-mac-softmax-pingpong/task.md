# 任务 F13：低面积零新增乘法器 GQA 异构算子高吞吐微架构重构

## 1. 背景与目标

在分组查询注意力（GQA）硬件核中，乘加阵列与非线性 Softmax 单元共享单端口外挂 SRAM。本题提供一份功能完全正确的顺序基线实现 [`starter/fa3_group_engine.sv`](starter/fa3_group_engine.sv)（单页 16 个查询组处理耗时约 `1,352` 拍，Yosys 映射标准逻辑单元约 `18,130` 个，宽位宽 `$mul` 共 4 个）。

请在不修改顶层端口、外挂单端口 SRAM 协议与逐比特算术语义的前提下，自主剖析该模块的性能瓶颈并重构交付 `fa3_group_engine.sv`，同时满足全部静态、比特级功能、形式化边界与严格 PPA 吞吐/面积硬门禁。

---

## 2. 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **顶层契约** | 模块名 `fa3_group_engine`、全部端口名称/方向/位宽、3 组外接单端口 1 拍同步读 SRAM 协议、AXI4-Stream 输出握手语义 | 内部微架构调度状态机、局部暂存缓冲、流水线级间握手与输出弹性 FIFO |
| **算术精度** | 全部定点截断/舍入位宽、分段线性 `exp_pwl_pipe` 查表插值公式、输出 `m_o_tdata`（4×32b）与 `m_o_tsum`（16b）逐比特精确等价 | 保持精确整数结合律等价的内部计算与存储调度顺序 |
| **硬件预算** | 严禁复制双份 MAC 阵列或将外置 KV SRAM 全量搬入片内触发器阵列：Yosys 综合宽位宽数据通路 `$mul`（双操作数位宽均 `>= 8`）单元数 `<= 5`，映射总门数相对 `starter` 增幅 **`<= +2.0%`**，整页周期数相对 `starter` 至少降低 **`21.0%`** | 轻量级局部上下文寄存器与控制逻辑 |

---

## 3. 顶层接口与外挂单端口 SRAM 契约

```systemverilog
module fa3_group_engine (
    input  logic         clk,
    input  logic         rst_n,        // 低有效异步复位

    // 事务启动握手（单页 16 个查询组 g = 0..15）
    input  logic         start,
    output logic         busy,

    // 外挂单端口同步读 Q SRAM（128 x 64b，1-cycle 读延迟）
    // 地址编码：{g[3:0], sub[2:0]}，g in 0..15，有效 sub in 0..4（sub=0,1 为 Q_rot；sub=2,3,4 为 Q_nr）
    output logic         q_rd_en,
    output logic [6:0]   q_rd_addr,
    input  logic [63:0]  q_rd_data,

    // 外挂单端口同步读 KV_ROT SRAM（16 x 64b，1-cycle 读延迟）
    // 地址编码：{tok[2:0], r[0]}，tok in 0..7，r in 0..1
    output logic         rot_rd_en,
    output logic [3:0]   rot_rd_addr,
    input  logic [63:0]  rot_rd_data,

    // 外挂单端口同步读 KV_NR SRAM（24 x 64b，1-cycle 读延迟，同时存 K_nr 与共享 V）
    // 地址编码：tok * 3 + c，tok in 0..7，c in 0..2（有效地址 0..23）
    output logic         nr_rd_en,
    output logic [4:0]   nr_rd_addr,
    input  logic [63:0]  nr_rd_data,

    // AXI4-Stream 输出通道（每组按 tile = 0,1,2 顺序输出 3 拍，整页共 48 拍）
    output logic         m_o_tvalid,
    input  logic         m_o_tready,
    output logic [127:0] m_o_tdata,    // {acc_v[tile][3], acc_v[tile][2], acc_v[tile][1], acc_v[tile][0]}
    output logic [15:0]  m_o_tsum,     // 当前组 Softmax 分母 l_sum（同组 3 个 tile 保持相同值）
    output logic         m_o_tlast     // 仅在第 48 拍（g == 15 && tile == 2）置 1
);
```

### 3.1 同步 SRAM 1-Cycle 读语义
3 个外挂存储端口均遵循同步单端口读模型：第 $T$ 拍上升沿若 `*_rd_en == 1`，第 $T+1$ 拍 `*_rd_data` 呈现 `mem[*_rd_addr]`；当 `*_rd_en == 1` 时，必须保证 `q_rd_addr[2:0] <= 3'd4` 且 `nr_rd_addr <= 5'd23`（禁止越界读）。此外，每次 `start` 事务的输入数据均可能更新外挂 SRAM，必须实时从外挂 SRAM 读取，禁止跨事务缓存。

---

## 4. 精确算术定义（与 `starter/fa3_group_engine.sv` 完全一致）

每个 `64-bit` 字按小端打包 4 路有符号 `16-bit` 元素：`lane[k] = signed'(word[16*k +: 16])`（`k = 0..3`）。对每个查询组 `g = 0..15`：

1. **全精度点积与缩放（`score_q8[t]`，`signed [23:0]`）**：
   对每个 `t = 0..7`：
   $$
   \text{raw}_t = \sum_{r=0}^{1}\sum_{k=0}^{3} Q[g][r][k] \cdot K_{\text{rot}}[t][r][k] + \sum_{c=0}^{2}\sum_{k=0}^{3} Q[g][2+c][k] \cdot K_{\text{nr}}[t][c][k]
   $$
   其中 `raw_t` 为精确 `signed [36:0]` 整数和；右移缩放并加半舍入：
   `score_q8[t] = 24'((raw_t + 37'sd512) >>> 10)`。
2. **组内最大值与 2 拍流水 `exp_pwl_pipe`（`w_q12[t]`，`unsigned [12:0]`）**：
   - `m_grp = max_{t=0..7} score_q8[t]`；
   - `dx = score_q8[t] - m_grp`（`signed [24:0]`），经 `starter` 内置同款 `exp_pwl_pipe` 计算 `w_q12[t] ∈ [0..4096]`；
   - 组内分母：`l_sum = sum_{t=0..7} w_q12[t]`（`unsigned [15:0]`）。
3. **Value 加权累加（`acc_v[tile][k]`，`signed [31:0]`）**：
   对 `tile = 0..2`、`k = 0..3`：
   $$
   \text{acc\_v}[\text{tile}][k] = \sum_{t=0}^{7} \text{signed}(K_{\text{nr}}[t][\text{tile}][k]) \cdot \text{signed}(\{1'b0, w_{\text{q12}}[t]\})
   $$

---

## 5. 工具链与验收概览

- **静态签核（G1）**：通过标准分层 Verilator Lint 与 Yosys 综合（`0 $dlatch`、0 多驱动、0 组合环）。
- **比特精确仿真（G2）**：在随机分布、离群尖峰、全负分、全零及长周期 AXI4-Stream 随机/连续反压、背靠背多轮 `start` 下，全部 48 拍/页输出与参考模型 **100% 逐比特一致**。
- **形式化安全边界（G3）**：通过 `sby` BMC 校验异步复位静默、SRAM 读地址永不越界与反压期间输出信号绝对稳定。
- **严格 PPA 门禁（G4）**：
  1. 无反压单页周期数相对 `starter` 基线**至少降低 21.0%**；
  2. Yosys 粗粒度综合 `$mul` 单元数 `<= 5`，且标准逻辑门映射总单元数相对 `starter` 增幅 **`<= +2.0%`**。

### 多角物理签核与连续 PPA 口径

- **签核模式**：OpenROAD Global-Route 寄生估算 STA（`0 GRT overflow`） + ASAP7 7nm 真实双角（`SS` 查 Setup + `FF` 查 Hold）；
- **硬门禁**：`clk = 5600 ps` 下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps`、全局绕线溢出 `grt_overflow == 0` 且映射硅片面积 `area_um2 <= 2600.0 um²`；任一硬门禁未通过总分记 `0`；
- **多维无饱和连续 PPA 评分**：通过全部硬门禁后获得底分 `60.0`，其余 `40.0` 分以官方参考实现为 `80.00` 分锚点，综合硅片面积 `area_um2`（权重 `0.30`）、有效时钟周期 `T_eff = clock_period_ps - wns_ps`（权重 `0.25`）、总功耗 `power_mw`（权重 `0.15`）、无反压整页完成周期 `latency_cycles`（权重 `0.15`）与全局绕线总金属线长 `wirelength_um`（权重 `0.08`）五个“越小越好”实测维度，按归一化对数改进比经 Sigmoid（`steepness = 2.0`）平滑映射至 `(60.0, 100.0)`。

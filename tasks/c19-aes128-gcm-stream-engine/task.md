# 任务 C19：流式 AES-128-GCM 认证加密引擎（AES-128-CTR + GF(2^128) GHASH）

## 1. 目标

从零实现符合 **NIST FIPS-197** 与 **NIST SP 800-38D** 标准的流式 AES-128-GCM（Galois/Counter Mode）认证加密硬件引擎 `aes128_gcm_engine`（文件 `aes128_gcm_engine.sv`），在一颗可综合 SystemVerilog 模块中集成 AES-128 加密核、32 位计数器模式（CTR）数据流与 $\text{GF}(2^{128})$ 伽罗瓦消息认证码（GHASH）累加器，支持完整握手机制、背靠背切换密钥会话、激进下游反压及途中异步复位恢复，并通过 4-State X-Prop 与 ASAP7 7nm 真实 SS/FF 双角 Global-Route 物理时序签核。

本任务重点考核密码硬件引擎设计的五大核心边界：
1. **标准密码算法逐比特精确性**：严格遵循 FIPS-197 AES-128 与 NIST SP 800-38D（大端字节序、$\text{GF}(2^{128})$ 不可约多项式 $x^{128} + x^7 + x^2 + x + 1$、$J_0 = \text{IV}_{96} \parallel 32'\text{h}0000\_0001$、仅低 32 位回绕的 $\text{inc}_{32}$ 计数器与 128 位长度块）；
2. **全边界会话组合**：同时支持空载荷空 AAD（0 AAD + 0 PT）、纯认证 GMAC（>0 AAD + 0 PT）、纯加密（0 AAD + >0 PT）及多块混合（>0 AAD + >0 PT）；
3. **背靠背多密钥零状态泄漏**：上一会话 `tag_valid && tag_ready` 完成后无需复位即可立即接收新密钥/新 IV/新块数配置，严禁残留上一会话的 GHASH 累加器 $Y$、哈希子密钥 $H$、标签掩码 $S_0$ 或轮密钥；
4. **严格反压稳定性与途中复位**：当 `m_tvalid && !m_tready` 或 `tag_valid && !tag_ready` 时，输出有效位、密文数据、`m_tlast` 及认证标签必须逐拍保持绝对稳定；运行途中拉低 `rst_n` 必须立即清零输出有效位并在撤离复位后干净接受新会话；
5. **硬件吞吐与 7nm 物理收敛**：无反压条件下多块会话的每块处理吞吐不得超过 `40.0` 周期/块，并满足 ASAP7 7nm 真实 SS/FF 双角 Global-Route STA 时序、面积与 `0 GRT overflow` 硬门禁。

## 2. 固定与放开边界

| 固定（Fixed） | 放开（Free） |
|---|---|
| 文件名 `aes128_gcm_engine.sv`、顶层模块名 `aes128_gcm_engine` 与全部端口定义 | AES-128 S-Box 电路结构与轮密钥调度架构 |
| NIST SP 800-38D 大端位序、$J_0$/$\text{inc}_{32}$/GHASH/Tag 数学定义与会话握手协议 | $\text{GF}(2^{128})$ 乘法器基数与内部运算流水/并行组织 |
| 异步低有效复位行为、反压稳定契约与零跨会话状态残留语义 | 内部状态机划分与输入/输出缓冲级数 |
| 无反压块吞吐上限（`<= 40.0 cyc/block`）与 ASAP7 7nm SS/FF GRT-STA 门禁 | 内部寄存器命名与流水级拆分方式 |

## 3. 端口清单

```systemverilog
module aes128_gcm_engine (
    input  logic         clk,
    input  logic         rst_n,

    // 会话配置握手接口
    input  logic         cfg_valid,
    output logic         cfg_ready,
    input  logic [127:0] cfg_key,
    input  logic [95:0]  cfg_iv,
    input  logic [7:0]   cfg_aad_blocks,
    input  logic [7:0]   cfg_pt_blocks,

    // 输入数据流接口（先输入 cfg_aad_blocks 拍 AAD，再输入 cfg_pt_blocks 拍明文）
    input  logic         s_tvalid,
    output logic         s_tready,
    input  logic [127:0] s_tdata,
    input  logic         s_is_aad,
    input  logic         s_tlast,

    // 输出密文流接口（仅对应明文块输出 cfg_pt_blocks 拍）
    output logic         m_tvalid,
    input  logic         m_tready,
    output logic [127:0] m_tdata,
    output logic         m_tlast,

    // 认证标签输出握手接口（每会话输出 1 拍 128-bit Tag）
    output logic         tag_valid,
    input  logic         tag_ready,
    output logic [127:0] tag_data
);
```

## 4. 精确功能与接口规格

### 4.1 字节序与 NIST SP 800-38D 数学定义

- **大端 128 位块编码**：128 位信号 `data[127:0]` 中，`data[127:120]` 为字节 0（最先字节），`data[7:0]` 为字节 15；96 位 `cfg_iv[95:0]` 同理（`cfg_iv[95:88]` 为 IV 字节 0）。
- **AES-128 块加密 $E_K(X)$**：标准 FIPS-197 10 轮加密。
- **$\text{GF}(2^{128})$ 乘法 $Z = X \bullet Y$**：多项式 $P(x) = x^{128} + x^7 + x^2 + x + 1$，按 NIST SP 800-38D §6.3 反射位序定义：位 0 为最高位 `X[127]`，归约常量 $R = \text{128'hE100\_0000\_0000\_0000\_0000\_0000\_0000\_0000}$。
- **单次 GCM 会话计算流程**：
  1. 哈希子密钥：$H = E_K(0^{128})$；
  2. 初始预计数器块：$J_0 = \{\text{cfg\_iv},\; 32'\text{h}0000\_0001\}$，标签掩码 $S_0 = E_K(J_0)$；
  3. 初始 GHASH 状态：$Y = 0^{128}$；
  4. **AAD 阶段**（共 $N_A = \text{cfg\_aad\_blocks}$ 块）：依次接收 $N_A$ 拍 `s_is_aad == 1` 的输入块 $A_i$，更新 $Y \leftarrow (Y \oplus A_i) \bullet H$，不向 `m_t*` 输出任何数据；
  5. **密文加密与认证阶段**（共 $N_P = \text{cfg\_pt\_blocks}$ 块）：计数器从 $\text{CB}_1 = \text{inc}_{32}(J_0) = \{\text{cfg\_iv},\; 32'\text{h}0000\_0002\}$ 开始，第 $k$ 块使用 $\text{CB}_k = \{\text{cfg\_iv},\; (\text{CB}_{k-1}[31:0] + 1) \bmod 2^{32}\}$（仅低 32 位加 1 回绕，绝不向 `cfg_iv` 进位）；计算 $C_k = P_k \oplus E_K(\text{CB}_k)$，在 `m_t*` 输出 $C_k$（末块 `k == N_P` 时 `m_tlast = 1'b1`，其余为 `1'b0`），并以**密文**更新 $Y \leftarrow (Y \oplus C_k) \bullet H$；
  6. **长度块与最终标签**：构造 128 位长度块 $L = \{64'(N_A \times 128),\; 64'(N_P \times 128)\}$，计算 $S = (Y \oplus L) \bullet H$ 与认证标签 $T = S \oplus S_0$，拉高 `tag_valid = 1'b1`、`tag_data = T` 直至 `tag_ready == 1'b1` 完成握手。

### 4.2 握手、复位与反压契约

- **异步低有效复位（`rst_n == 1'b0`）**：立即复位内部状态机，强制 `cfg_ready == 1'b0`、`s_tready == 1'b0`、`m_tvalid == 1'b0`、`tag_valid == 1'b0`（零 `X/Z`）；复位撤离进入空闲态后拉高 `cfg_ready = 1'b1`。
- **会话隔离**：配置握手 `cfg_valid && cfg_ready` 完成后，在本次会话 `tag_valid && tag_ready` 完成前 `cfg_ready` 必须保持 `1'b0`；标签握手完成后立即可接受下一背靠背会话（无需复位）。
- **零载荷边界**：当 `cfg_aad_blocks == 0 && cfg_pt_blocks == 0` 时，不接收任何 `s_t*` 拍、不产生任何 `m_t*` 拍，仍须完整计算并输出 $T = E_K(J_0)$。
- **严格 AXI-Stream 反压稳定性**：
  - `m_tvalid == 1 && m_tready == 0` 期间，`m_tvalid`、`m_tdata`、`m_tlast` 必须保持不变；
  - `tag_valid == 1 && tag_ready == 0` 期间，`tag_valid`、`tag_data` 必须保持不变。

### 4.3 吞吐、4-State X-Prop 与 7nm 物理签核约束

- **块吞吐门禁**：无反压多块测试会话下，排除初始会话建链常数开销 `36` 拍后，平均每数据块延迟必须满足 **`max(1, total_cycles - 36) / (N_A + N_P) <= 40.0` 周期/块**。
- **4-State X-Prop 门禁**：必须通过 Icarus Verilog (`iverilog -g2012`) 4-State 仿真，复位及全会话运行期间 `cfg_ready`、`s_tready`、`m_tvalid`、`m_tdata`、`m_tlast`、`tag_valid`、`tag_data` 严禁出现 `X/Z`。
- **多角物理签核与连续 PPA 口径**：
  - **签核模式**：ASAP7 7nm FinFET RVT + OpenROAD Global-Route 寄生估算 STA（要求 `0 GRT overflow`） + 真实 NLDM `SS`（Setup 最坏角）/`FF`（Hold 最坏角）双角联合签核；
  - **硬门禁**：在目标时钟周期 **`4500.0 ps`**（含 20% IO 延迟）下同时满足 `Setup WNS (SS) >= 0.0 ps`、`Hold WNS (FF) >= 0.0 ps`、`grt_overflow == 0` 且映射总面积 **`<= 3600.0 um²`**；任一硬门禁未通过总分记 `0`；
  - **连续 PPA 评分**：通过全部硬门禁后获得 `60.0` 基础分，并以官方参考基线为 `80.0` 分锚点，综合映射面积、SS 有效时钟周期（$T_{\text{clk}} - \text{WNS}_{\text{SS}}$）、总功耗、全局布线金属线长与无反压每块处理周期数进行多维无饱和连续评分（区间 `(60, 100)`，各维度越小越优）。

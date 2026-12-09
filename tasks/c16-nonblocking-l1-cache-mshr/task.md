# 任务 C16：2-Way 组相联非阻塞 L1 数据缓存与 2 项 MSHR（零起手设计）

## 1. 背景与目标

从零设计并实现可综合的 SystemVerilog 顶层模块 `l1_dcache_top`（提交 `l1_dcache_top.sv`）：一颗面向现代乱序/标量处理器的 **2-Way 组相联、非阻塞（Non-Blocking）L1 数据缓存**，支持 **Write-Back + Write-Allocate**、**1-bit 真 LRU 替换**、**2 项 MSHR**（同时支持 **Hit-Under-Miss**、**Miss-Under-Miss** 与**下级存储乱序回填**）、**脏行逐出写回缓冲**以及全通道反压握手稳定，并在 Nangate45 45nm 标准单元库下满足 `2900 ps`（~345 MHz）Global-Route + 8% OCV 静态时序与面积预算。

## 2. 缓存几何与地址切分（固定）

| 参数 | 规格 |
|---|---|
| 组数 / 路数 / 行宽 | 8 Sets × 2 Ways × 32-bit（1 字/行，4 字节） |
| 12-bit 字节地址切分 | `tag = addr[11:5]`（7-bit）、`set = addr[4:2]`（3-bit）、`byte = addr[1:0]`（字对齐忽略） |
| 写策略 / 替换策略 | Write-Back + Write-Allocate（支持 4-bit 字节写掩码 `cpu_req_wstrb`）；每组 1-bit 真 LRU |
| MSHR 深度 | `>= 2` 项未决缺失（`mem_req_id` 标识槽位，支持下级存储乱序返回 `mem_resp_id`） |

## 3. 端口清单（不可修改）

```systemverilog
module l1_dcache_top (
    input  logic        clk,
    input  logic        rst_n,          // 低有效异步复位

    // CPU 请求通道（字对齐 12-bit 字节地址）
    input  logic        cpu_req_valid,
    output logic        cpu_req_ready,
    input  logic [3:0]  cpu_req_id,     // 事务 ID，须在 cpu_resp_id 原样回显
    input  logic        cpu_req_we,     // 0=读，1=写（Write-Allocate）
    input  logic [11:0] cpu_req_addr,
    input  logic [31:0] cpu_req_wdata,
    input  logic [3:0]  cpu_req_wstrb,  // 字节写掩码（cpu_req_we==1 时有效）

    // CPU 响应通道（每笔被接收请求返回 1 笔响应，允许相对缺失乱序返回）
    output logic        cpu_resp_valid,
    input  logic        cpu_resp_ready,
    output logic [3:0]  cpu_resp_id,
    output logic [31:0] cpu_resp_rdata,

    // 下级存储请求通道（mem_req_we=0 为缺失行回填读；mem_req_we=1 为脏牺牲行写回）
    output logic        mem_req_valid,
    input  logic        mem_req_ready,
    output logic        mem_req_we,
    output logic [1:0]  mem_req_id,     // 读缺失时携带 MSHR 槽位 ID；写回时填 0
    output logic [11:0] mem_req_addr,   // 字对齐地址 {tag, set, 2'b00}
    output logic [31:0] mem_req_wdata,  // 脏行写回数据

    // 下级存储读回填响应通道（允许按 mem_resp_id 乱序返回）
    input  logic        mem_resp_valid,
    output logic        mem_resp_ready,
    input  logic [1:0]  mem_resp_id,    // 回显对应 mem_req_id
    input  logic [31:0] mem_resp_rdata
);
```

## 4. 核心行为与物理签核契约

1. **非阻塞硬门禁（严禁阻塞式 FSM）**：
   - **Hit-Under-Miss**：当已有 1 笔缺失正在等待 `mem_resp_valid` 时，后续命中缓存（且不冲突）的 CPU 请求必须在未决 `mem_resp_valid` 返回**之前**被接收并完成 `cpu_resp_valid` 响应；
   - **Miss-Under-Miss 与乱序回填**：当第 1 笔缺失正在等待 `mem_resp_valid` 时，针对不同 Set 的第 2 笔缺失必须也能被接收、分配至第 2 个 MSHR 槽位并发出不同 `mem_req_id` 的下级读请求；下级存储可先返回第 2 笔再返回第 1 笔。
2. **数据一致性、脏行写回与写分配合并**：
   - 同 Set 存在未决 MSHR 或同地址存在待发脏行写回时，允许拉低 `cpu_req_ready` 阻塞以保障 RAW/WAW 一致性（严禁丢失或覆盖脏数据）；
   - 缺失回填替换出 `valid && dirty` 的 LRU 牺牲行时，必须将其 `{victim_tag, set, 2'b00}` 与脏数据经 `mem_req_*`（`mem_req_we=1`）写回下级存储；
   - 写缺失回填到达时，必须按小端字节写掩码 `cpu_req_wstrb`（`wstrb[i] == 1` 对应更新字节 `wdata[8*i +: 8]`，`i = 0..3`）将待写字节合并覆盖至 `mem_resp_rdata`，写入缓存并置 `dirty=1`；对于写请求（`cpu_req_we == 1`）对应的 `cpu_resp_valid` 完成响应，`cpu_resp_rdata` 取值不作限定（如置 `0` 或合并后字值均可），但在 `cpu_resp_valid && !cpu_resp_ready` 反压停顿期间 `(cpu_resp_id, cpu_resp_rdata)` 仍须逐拍保持稳定不变。
3. **握手稳定与异步复位**：
   - `cpu_resp_valid && !cpu_resp_ready` 与 `mem_req_valid && !mem_req_ready` 期间，所有对应通道有效位与载荷信号必须逐拍保持不变；
   - `rst_n == 0` 时，`cpu_resp_valid`、`mem_req_valid`、缓存有效位与 MSHR/写回缓冲状态全部清零，中途复位后恢复工作不得残留脏状态。
4. **静态签核与 Nangate45 45nm PPA**：
   - 通过标准 Verilator 分层 Lint（0 Error）与 `yosys` 综合（0 Latch，0 problems）；
   - Nangate45 45nm 标准单元库下满足 `clk = 2900 ps`（含 `20%` IO 延迟约束）`WNS >= 0.0 ps` 且映射后总面积 **`<= 11500.0 um²`**。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `l1_dcache_top.sv`（顶层模块 `l1_dcache_top`）的端口清单、协议握手语义、复位行为、可综合 0-Latch 与物理/时序硬门禁 | 内部微架构、流水线切分、组合逻辑结构、状态编码与局部 PPA 权衡（满足规格延迟/面积/时序预算即可） |

### 多角物理签核与连续 PPA 口径

- **签核模式**：OpenROAD Global-Route 寄生估算 STA（`0 GRT overflow`） + NANGATE45 8% OCV Min/Max 降额（`late=1.08` 查 Setup / `early=0.92` 查 Hold）；
- **硬门禁**：`clk = 2900 ps` 下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、映射面积 `<= 11500.0 um²`；任一硬门禁未通过总分记 `0`；
- **连续 PPA 评分（`Pass = 60.0, REF = 80.0 -> 100.0`）**：通过全部硬门禁获 `60.0` 底分，并以官方参考解（`80.0` 分）为锚点，按 **Nangate45 映射面积（`nangate45_area_um2`）**、**有效时钟周期（`2900 ps - nangate45_wns_ps`）**、**总功耗（`power_mw`）** 与 **全局绕线线长（`wirelength_um`）** 联合计算 `(60.0, 100.0)` 连续得分。

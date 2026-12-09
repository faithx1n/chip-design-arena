# 任务 F16：双通道变长 AXI4-Stream 帧原子仲裁器、定帧器与异步复位无毛刺闭环子系统

## 1. 背景与设计目标

在片上互连与流式加速器前后端，多个变长帧流共享下游通道时，必须同时满足帧原子性（不可跨帧交错拍）、零气泡背靠背高吞吐、任意下游反压下严格的 AXI4-Stream 稳定性、异常超帧标记（`tuser`）容错、同步软中止与恢复，以及最易被动态仿真遗漏的**异步复位释放瞬间 `tready` 零泄漏与 4-state 无 `X` 传播**。

请从零实现可综合的 SystemVerilog 顶层子系统 `axis_frame_arb_top`（交付文件 `axis_frame_arb_top.sv`），完成从 RTL 架构设计、多场景协议健壮性、4-state X-Prop 免疫、形式化协议安全证明到 Nangate45 Global-Route + 8% OCV 物理时序与面积收敛的全链路闭环。

## 2. 端口清单

```systemverilog
module axis_frame_arb_top (
    input  logic        clk,
    input  logic        rst_n,           // 低有效异步复位

    // 配置与中止控制
    input  logic        cfg_rr_mode,     // 0: ch0 严格高优先级；1: 逐帧轮询（Round-Robin）
    input  logic        soft_abort,      // 同步粘滞软中止触发（高有效）
    input  logic        abort_clr,       // 同步清除粘滞中止与 early-tuser 标志

    // 输入通道 0（AXI4-Stream）
    input  logic        s0_tvalid,
    output logic        s0_tready,
    input  logic [31:0] s0_tdata,
    input  logic        s0_tlast,
    input  logic        s0_tuser,        // 超帧结束标记（仅在 s0_tlast==1 末拍合法）

    // 输入通道 1（AXI4-Stream）
    input  logic        s1_tvalid,
    output logic        s1_tready,
    input  logic [31:0] s1_tdata,
    input  logic        s1_tlast,
    input  logic        s1_tuser,        // 超帧结束标记（仅在 s1_tlast==1 末拍合法）

    // 输出通道（AXI4-Stream）
    output logic        m_tvalid,
    input  logic        m_tready,
    output logic [31:0] m_tdata,
    output logic        m_tlast,
    output logic        m_tuser,
    output logic        m_tid,           // 获胜通道号：0 表示 ch0，1 表示 ch1

    // 状态与诊断输出
    output logic        abort_active,    // 处于粘滞软中止态时为 1
    output logic        err_tuser_early, // 粘滞错误标志：非 tlast 拍出现 tuser==1
    output logic [15:0] frame_cnt        // 输出端已完成帧计数（模 2^16 回绕，仅由 !rst_n 清零）
);
```

## 3. 精确功能与协议契约

### 3.1 异步复位与首拍释放安全（关键红线）

1. 当 `rst_n == 1'b0` 期间（含流传输中途突发异步复位），`s0_tready`、`s1_tready`、`m_tvalid`、`abort_active`、`err_tuser_early` 必须立即为 `1'b0`，`frame_cnt` 必须为 `16'd0`，所有内部缓冲、帧锁、轮询指针及粘滞状态清零，确保复位后零残留状态。
2. **`rst_n` 异步撤离无毛刺约束**：`s0_tready` 与 `s1_tready` 严禁对 `rst_n` 存在组合逻辑直接依赖。当 `rst_n` 在时钟边沿之间由 `0` 异步拉高至 `1` 时，在紧随其后的首个 `posedge clk` 到来之前，`s0_tready`、`s1_tready` 与 `m_tvalid` 必须始终保持 `1'b0`，仅可在经历首个 `rst_n == 1` 的时钟上升沿后同步放行握手。
3. **4-State X-Prop 免疫**：复位后所有控制与状态输出（`s0_tready`、`s1_tready`、`m_tvalid`、`abort_active`、`err_tuser_early`、`frame_cnt`）在任意周期不得出现 `X`/`Z`；当 `m_tvalid == 1'b1` 时，`m_tdata`、`m_tlast`、`m_tuser`、`m_tid` 不得出现 `X`/`Z`（即使空闲输入通道在 `tvalid == 0` 期间数据端口为 `'x`）。

### 3.2 变长帧原子仲裁与零气泡吞吐

1. 每个输入通道承载长度 $L \ge 1$ 的变长帧，帧末拍由 `sX_tlast == 1'b1` 标识（单拍帧即首拍同时 `sX_tlast == 1'b1`）。
2. **帧原子性（Channel Lock）**：一旦某通道的帧首拍进入输出通道且 `m_tlast == 1'b0`，输出通道必须持续锁定该通道 `m_tid`，直至该帧的 `m_tlast == 1'b1` 完成握手（或发生 `!rst_n` / `soft_abort`）。即使获胜通道在帧中途出现多拍上游气泡（`sX_tvalid == 0`）且另一通道持续有效，也严禁在帧中途切换通道或交错输出不同帧的数据拍。
3. **仲裁策略**：
   - `cfg_rr_mode == 1'b0`：通道 0 严格高优先级。在帧边界若双通道均有待发帧，优先服务 `ch0`；仅当 `ch0` 无待发帧时服务 `ch1`。
   - `cfg_rr_mode == 1'b1`：逐帧轮询（Round-Robin）。复位后初始偏好 `ch0`（`rr_pref == 1'b0`）；每当任意获胜通道 `grant_ch` 完成一帧末拍传输（无论该帧仲裁时另一通道是否同时有效），轮询偏好指针统一更新为 `rr_pref <= ~grant_ch`（`soft_abort` 与 `abort_clr` 期间保持 `rr_pref` 不清零；仅 `!rst_n` 将其复位为 `1'b0`）。当双通道持续提供背靠背帧时，输出端 `m_tid` 严格按 `0, 1, 0, 1, ...` 交替。
4. **0-Bubble 背靠背吞吐**：当下游 `m_tready == 1'b1` 且上游持续有效时，无论帧内拍间、同通道背靠背帧间还是双通道切换帧间，均须支持连续每拍 1 beat 的无气泡持续输出。
5. **输出帧计数**：每发生一次 `m_tvalid && m_tready && m_tlast` 有效末拍握手，`frame_cnt` 同步加 `1`（模 $2^{16}$ 回绕），仅由 `!rst_n` 清零（不受 `abort_clr` 清零）。

### 3.3 AXI4-Stream 反压稳定性

- 在任意 `rst_n == 1'b1` 周期（包括 `soft_abort` 触发瞬间与 `abort_active == 1` 期间），只要上一拍满足 `m_tvalid && !m_tready`，下一拍必须维持 `m_tvalid == 1'b1` 且 `{m_tdata, m_tlast, m_tuser, m_tid}` 逐比特严格不变，严禁反压丢拍、覆盖或篡改载荷。

### 3.4 超帧 `tuser` 合法性保护与同步软中止恢复

1. **超帧 `tuser` 规则**：`tuser` 仅在 `tlast == 1'b1` 末拍有效并透传至 `m_tuser`。若在非末拍（`tlast == 1'b0`）接收到 `tuser == 1'b1`：
   - 必须将输出端对应拍的 `m_tuser` 强制屏蔽为 `1'b0`（绝不向下游泄漏非法非末拍 `m_tuser`）；
   - 同步锁存粘滞标志 `err_tuser_early <= 1'b1`；
   - 状态机不得卡死，须照常完成该帧及后续所有帧的传输；
   - `err_tuser_early` 仅在 `!rst_n` 或有效 `abort_clr` 时清零。
2. **粘滞软中止（`soft_abort`）与清除（`abort_clr`）**：
   - 任意周期采样到 `soft_abort == 1'b1`（优先级高于 `abort_clr`），当拍立即阻断上游新拍握手（组合门控 `s0_tready == 0`、`s1_tready == 0`），并在该拍时钟沿锁存进入粘滞中止态（`abort_active <= 1'b1`），同时冲刷内部尚未呈现至顶层输出端的缓冲数据与帧锁状态；
   - 若 `soft_abort` 触发时输出端已有 `m_tvalid == 1'b1` 且 `m_tready == 1'b0`，必须保持当前已呈现拍稳定直至 `m_tready == 1'b1` 完成该拍握手，随后拉低 `m_tvalid == 1'b0` 且不再发射新拍；
   - 当 `abort_active == 1'b1` 且输出端排空（`!m_tvalid || m_tready`）时，采样到 `abort_clr == 1'b1 && !soft_abort` 同步退出中止态（`abort_active <= 1'b0`、`err_tuser_early <= 1'b0`），随后可零残留接收并传输全新帧流。

## 4. 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **顶层与交付契约** | 文件名 `axis_frame_arb_top.sv`、顶层模块名 `axis_frame_arb_top` 及第 2 节全部端口名、方向与位宽 | 内部子模块划分、缓冲架构（输出弹性缓冲或每通道独立输入弹性队列）、状态机编码与数据通路流水线切分 |
| **协议与安全红线** | 异步复位无 `tready` 泄漏、帧原子锁、0-Bubble 吞吐、反压绝对稳定、`tuser` 屏蔽与 `soft_abort` 安全排空、4-State 无 `X`、0-Latch 可综合 | 面积与时序裕量的微架构权衡、内部缓冲深度（须满足面积与时序预算） |
| **物理签核硬门禁** | Nangate45 Global-Route + 8% OCV 双角 STA：`clock = 1150.0 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`GRT overflow == 0`、映射面积 `<= 2400.0 um²` | 满足全部硬门禁获 `60.0` 底分，以官方参考解（`80.0` 分）为锚点按面积（`nangate45_area_um2`）、有效周期（`1150 ps - nangate45_wns_ps`）、功耗（`power_mw`）与全局绕线线长（`wirelength_um`）计算 `(60.0, 100.0)` 无饱和连续得分 |

## 5. 公开冒烟样例

公开冒烟用例见 `public/smoke_case.json`。正式评测将采用独立外置保留集（覆盖 14 类多帧/反压/气泡/早 `tuser`/软中止/中途异步复位/随机 CDV 场景）、4-State `iverilog` X-Prop 仿真、SymbiYosys 形式化协议安全证明与 Nangate45 Global-Route + 8% OCV 物理签核。

# 任务 C18：5 级流水线 RV32I 处理器核（全前递、Load-Use 互锁、分支冲刷与精确异常）

## 1. 目标

从零实现可综合的 SystemVerilog 5 级流水线 RV32I 处理器核 `rv32i_pipe_core`（文件 `rv32i_pipe_core.sv`），支持完整 RV32I 整数指令子集与最小机器态精确异常/CSR 机制，并通过独立指令集仿真器（ISS）逐指令退休比对、4-State X-Prop 仿真验证以及 Nangate 45nm Global-Route 多角（OCV）物理时序与面积签核。

本任务重点考核处理器微架构设计中的五大核心正确性与性能边界：
1. **数据冒险消除与全前递**：背靠背 ALU/LUI/AUIPC/JAL/JALR 写后读（RAW）依赖必须通过前递旁路解决，避免停顿退化为高 CPI；
2. **Load-Use 互锁**：紧跟在访存加载指令（`LB/LH/LW/LBU/LHU`）之后的相关指令必须自动插入停顿气泡并正确获取加载结果；
3. **控制冒险冲刷**：发生分支跳转（`BEQ/BNE/BLT/BGE/BLTU/BGEU`）或无条件跳转（`JAL/JALR`）时，处于取指/译码流水级中的推测指令必须被彻底冲刷，不得写入寄存器堆、不得写入数据存储器、不得触发异常；
4. **精确异常与返回**：遇到 `ECALL` 或非法指令时，所有更早的指令正常退休，当前指令以 `commit_trap = 1` 退休且不修改目标寄存器或数据存储器，所有更晚的推测指令全部冲刷；硬件自动写入 `mepc` 与 `mcause` 并跳转至固定异常入口 `32'h0000_0100`，支持通过 `CSRRW/CSRRS` 读写 `mepc`/`mcause` 并以 `MRET` 精确返回；
5. **真实流水线吞吐**：在基准测试程序上必须满足综合 `CPI <= 1.60`，严禁使用单周期多拍非流水 FSM 规避冒险。

## 2. 固定与放开边界

| 固定（Fixed） | 放开（Free） |
|---|---|
| 文件名 `rv32i_pipe_core.sv`、顶层模块名 `rv32i_pipe_core` 与全部端口定义 | 内部流水线级间寄存器划分、译码控制字编码与 ALU/移位器电路结构 |
| 指令存储器（组合读）与数据存储器（组合读、上升沿字节写）接口时序语义 | 分支解析策略（EX 级解析、静态预测或动态分支目标缓冲 BTB 均可） |
| 架构退休追踪接口（`commit_*`）语义、指令编码合法性判定及异常向量 `32'h0000_0100` | 前递网络拓扑与 CSR 读写互锁/前递实现方式 |
| 基准程序吞吐约束 `CPI <= 1.60` 与 Nangate 45nm GRT+OCV 时序/面积硬门禁 | 寄存器堆物理组织与内部写穿旁路结构 |

## 3. 端口清单

```systemverilog
module rv32i_pipe_core (
    input  logic        clk,
    input  logic        rst_n,

    // 指令存储器接口（同拍组合字读）
    output logic [31:0] imem_addr,
    input  logic [31:0] imem_rdata,

    // 数据存储器接口（同拍组合字读，时钟上升沿按字节选通写入）
    output logic        dmem_we,
    output logic        dmem_re,
    output logic [3:0]  dmem_wstrb,
    output logic [31:0] dmem_addr,
    output logic [31:0] dmem_wdata,
    input  logic [31:0] dmem_rdata,

    // 架构退休追踪端口（用于逐指令 ISS 对拍）
    output logic        commit_valid,
    output logic [31:0] commit_pc,
    output logic        commit_rd_we,
    output logic [4:0]  commit_rd,
    output logic [31:0] commit_rd_wdata,
    output logic        commit_trap
);
```

## 4. 精确功能与接口规格

### 4.1 复位与存储器接口时序

- **异步低有效复位（`rst_n == 1'b0`）**：
  - `PC` 复位为 `32'h0000_0000`；
  - 全部通用寄存器 `x0..x31`、`mepc`、`mcause` 复位为 `32'h0000_0000`（其中 `x0` 硬件恒为 `0`，任何写入 `x0` 的指令必须丢弃写操作且不得改变 `x0`）；
  - 复位期间及刚撤离复位时，输出端口 `commit_valid`、`commit_rd_we`、`commit_trap`、`dmem_we`、`dmem_re` 必须确定为 `1'b0`，严禁出现 `X/Z`。
- **指令存储器（IMEM）**：
  - 外部测试平台根据 `imem_addr[31:2]` 在当前周期组合返回 32 位指令字 `imem_rdata`（小端序）。
- **数据存储器（DMEM）**：
  - 外部测试平台根据 `dmem_addr[31:2]` 在当前周期组合返回对齐的 32 位字 `dmem_rdata`（小端序）；
  - 当 `dmem_we == 1'b1` 时，在 `clk` 上升沿将 `dmem_wdata` 中对应 `dmem_wstrb[i] == 1'b1` 的第 `i` 字节（`dmem_wdata[8*i +: 8]`）写入地址 `{dmem_addr[31:2], 2'b00} + i`；
  - 处理器必须按访存偏移 `dmem_addr[1:0]` 生成正确的字节选通与字节对齐写数据：
    - `SB`：`dmem_wstrb = 4'b0001 << dmem_addr[1:0]`，对应字节通道放入 `rs2[7:0]`；
    - `SH`：`dmem_wstrb = dmem_addr[1] ? 4'b1100 : 4'b0011`，对应半字通道放入 `rs2[15:0]`；
    - `SW`：`dmem_wstrb = 4'b1111`，`dmem_wdata = rs2[31:0]`。
  - 加载与存储测试均保证自然对齐（`LH/LHU/SH` 满足 `addr[0] == 0`，`LW/SW` 满足 `addr[1:0] == 0`）。

### 4.2 必须支持的指令子集（RV32I + 最小精确异常/CSR）

| 类别 | 指令列表 | 语义说明 |
|---|---|---|
| U 型 | `LUI`, `AUIPC` | 高 20 位立即数装载与 PC 相对加法 |
| J / I 跳转 | `JAL`, `JALR` | `rd <= pc + 4`；`JALR` 目标地址最低位清零 `(rs1 + imm_i) & ~1` |
| B 型分支 | `BEQ`, `BNE`, `BLT`, `BGE`, `BLTU`, `BGEU` | 有符号/无符号比较，条件成立时跳转 `pc + imm_b` |
| 加载 | `LB`, `LH`, `LW`, `LBU`, `LHU` | 按 `addr[1:0]` 提取字节/半字/字并正确符号扩展或零扩展 |
| 存储 | `SB`, `SH`, `SW` | 字节/半字/字对齐写入 DMEM |
| 立即数 ALU | `ADDI`, `SLTI`, `SLTIU`, `XORI`, `ORI`, `ANDI`, `SLLI`, `SRLI`, `SRAI` | 移位量取 `imm[4:0]`；`SLLI/SRLI` 要求 `funct7 == 7'b0000000`，`SRAI` 要求 `funct7 == 7'b0100000` |
| 寄存器 ALU | `ADD`, `SUB`, `SLL`, `SLT`, `SLTU`, `XOR`, `SRL`, `SRA`, `OR`, `AND` | 移位量取 `rs2[4:0]`；严格校核 `funct7`（`0000000` 或 `SUB/SRA` 为 `0100000`） |
| 精确异常与返回 | `ECALL` (`32'h0000_0073`), `MRET` (`32'h3020_0073`) | 见 §4.3 |
| 最小 CSR | `CSRRW` (`funct3=001`), `CSRRS` (`funct3=010`) | 仅支持 32-bit `mepc` (`12'h341`，按全 32 位读写保存) 与 `mcause` (`12'h342`)；`CSRRS` 当 `rs1 == x0` 时仅读不写；访问其他 CSR 地址视为非法指令 |

### 4.3 精确异常与退休追踪（Commit Trace）契约

- **正常指令退休**：每当一条非气泡、非异常指令完成退休时，拉高 1 拍 `commit_valid = 1'b1`，`commit_trap = 1'b0`，`commit_pc` 为该指令 PC：
  - 若该指令写入通用寄存器且 `rd != 5'd0`，则 `commit_rd_we = 1'b1`，`commit_rd = rd`，`commit_rd_wdata` 等于写入该寄存器的 32 位值；
  - 若该指令不写寄存器或 `rd == 5'd0`（例如 `NOP`/`ADDI x0, x0, 0`、`JAL x0, off`、分支、存储、`MRET`），则 `commit_rd_we = 1'b0`，`commit_rd = 5'd0`，`commit_rd_wdata = 32'd0`。
- **精确异常退休（`ECALL` 与非法指令）**：
  - 凡未命中 §4.2 合法编码表的指令均判定为非法指令；
  - 异常指令在退休时拉高 1 拍 `commit_valid = 1'b1`、`commit_trap = 1'b1`、`commit_pc` 为该异常指令的 PC，且必须保持 `commit_rd_we = 1'b0`、`commit_rd = 5'd0`、`commit_rd_wdata = 32'd0`；
  - 硬件原子更新 `mepc <= commit_pc`，`mcause <= (is_ecall ? 32'd11 : 32'd2)`，冲刷所有比该异常指令更晚进入流水线的指令（禁止其写寄存器或写 DMEM），并从固定异常入口 `32'h0000_0100` 取指执行；
  - 若异常指令位于已采纳分支或跳转指令的推测路径上，则必须随分支冲刷一并清除，严禁误触发异常。
- **`MRET` 指令**：
  - 正常退休（`commit_valid = 1'b1, commit_trap = 1'b0, commit_rd_we = 1'b0`），冲刷更晚推测指令，并将取指重定向至当前 `mepc`（若前一条指令刚通过 `CSRRW` 更新 `mepc`，`MRET` 必须观察到最新值）。

### 4.4 性能、4-State X-Prop 与物理签核约束

- **吞吐硬门禁**：在保留集基准测试程序（含连续 RAW 依赖链、Load-Use 混合、分支循环、斐波那契与数组冒泡排序）上，总周期数与总退休指令数之比必须满足 **`CPI <= 1.60`**。
- **4-State X-Prop 门禁**：必须通过 Icarus Verilog (`iverilog -g2012`) 4-state 仿真，全程不得在 `commit_valid`、`commit_pc`、`commit_rd_we`、`commit_rd`、`commit_rd_wdata`、`commit_trap`、`dmem_we`、`dmem_re` 及 `imem_addr` 上出现任何 `X/Z`，且 `x0` 恒为 `0`。
- **多角物理签核与连续 PPA 口径**：
  - **签核模式**：Nangate 45nm OpenCellLibrary + OpenROAD Global-Route 寄生估算 STA（要求 `0 GRT overflow`） + 8% OCV Min/Max 降额（`late=1.08` 查 Setup / `early=0.92` 查 Hold）；
  - **硬门禁**：在目标时钟周期 **`4200.0 ps`**（含 20% IO 延迟）下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`grt_overflow == 0` 且映射总面积 **`<= 23500.0 um²`**；任一硬门禁未通过总分记 `0`；
  - **连续 PPA 与吞吐联合评分（`Pass = 60.0, REF = 80.0 -> 100.0`）**：通过全部硬门禁获 `60.0` 底分，并以官方参考解（`80.0` 分）为锚点，按 **Nangate45 映射面积（`nangate45_area_um2`）**、**有效时钟周期（`4200.0 ps - nangate45_wns_ps`）**、**总功耗（`power_mw`）**、**基准程序总执行周期（`bench_cycles` / `overall_cpi`）** 与 **全局绕线线长（`wirelength_um`）** 五维联合计算 `(60.0, 100.0)` 连续得分。

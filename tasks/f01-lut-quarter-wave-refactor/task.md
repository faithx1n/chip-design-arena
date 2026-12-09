# 任务 F01：Sin/Cos 全波组合 ROM 对称压缩与 PPA 面积重构

## 1. 背景与目标

某硬件加速模块在初版实现中直接平铺了全周期 `[0, 2π)` 的 `sin` 与 `cos` 两张组合查找表，导致综合门数、标准单元面积与布线拥塞开销偏高。

本题提供一份功能正确但面积臃肿的基线 `starter/sincos_unit.sv`（全波 256 项独立 `sin` + `cos` 组合 ROM）。你需要在**不改变顶层接口、不破坏功能精度**的前提下重构 `sincos_unit.sv`，使 Yosys 展平综合后的总门数较 `starter/` 基线**至少降低 25%**，满足可综合 0 latch、标准分层 Verilator Lint 0 Error，并通过 Sky130HD 130nm 物理时序与面积签核。

## 2. 端口清单（固定）

```systemverilog
module sincos_unit (
    input  logic [7:0]         phase,   // 0..255 对应 theta = 2*pi*phase/256
    output logic signed [15:0] sin_q14, // round(sin(theta) * 16384), Q1.14
    output logic signed [15:0] cos_q14  // round(cos(theta) * 16384), Q1.14
);
```

## 3. 验收与 PPA 门禁

1. **G1 静态签核**：通过标准分层 Verilator Lint 0 Error，`yosys` 综合 0 latch、0 check problems；
2. **G2 功能等价**：全 256 相位点上 `|sin_q14 - round(sin(2π·p/256)·16384)| <= 1` 且 `|cos_q14 - round(cos(2π·p/256)·16384)| <= 1`；
3. **G4 PPA 重构收益**：在统一 Yosys 展平映射命令（`synth -top sincos_unit -flatten; abc -g AND,OR,XOR,NAND,NOR,MUX; opt_clean; check -assert; stat`）下，总门数相对 `starter/sincos_unit.sv` 下降 **≥ 25%**；未过功能或物理硬门禁记 0 分。

## 物理时序与面积签核（Sky130 130nm）

- 在 `sky130hd`（Sky130 130nm）标准单元库下执行 OpenROAD Global-Route + 8% OCV 双角静态时序分析（纯组合路径 `set_max_delay 5200 ps`）：目标延迟预算 **`5200 ps`**（Setup/Hold `WNS >= 0.0 ps`、`0 GRT overflow`），映射后总单元面积 **`<= 3500.0 um²`**。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `sincos_unit.sv`（顶层模块 `sincos_unit`）的纯组合端口清单、全 256 相位 `<= 1 LSB` 精度、可综合 0-Latch 与物理/面积硬门禁 | 内部查表压缩方式、算术/逻辑化简结构与局部面积-时序 PPA 权衡 |

### 多角物理签核与连续 PPA 口径

- **签核模式**：OpenROAD Global-Route 寄生估算静态时序分析（`0 GRT overflow`） + SKY130HD 8% OCV Min/Max 降额（组合路径 `max_delay = 5200 ps`）；
- **硬门禁**：`5200 ps` 约束下满足 Setup/Hold `WNS >= 0.0 ps`、`0 GRT overflow`、映射面积 `<= 3500.0 um²` 且 Yosys 门数降幅 `>= 25%`；任一硬门禁未通过总分记 `0`；
- **连续 PPA 评分**：通过全部硬门禁后获得 `60.0` 基础分，并以官方参考解实测多维物理指标（标准单元面积、有效关键路径延迟、功耗、全局绕线线长与综合门数）为 `80.0` 分锚点，按无饱和 Sigmoid 曲线在 `(60.0, 100.0)` 区间连续计分。

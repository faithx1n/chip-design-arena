# 任务 E10：跨工具前端综合治理（零 `return` / 零 Latch / 零 `-Wall` 告警）

## 1. 背景与目标

复现本仓库两类真实综合阻塞缺陷（M4 Bug #8 与 Gemini Neon Bug #3）：
1. 函数内使用 SystemVerilog `return` 在 Verilator 仿真下正常，但在 Yosys `read_verilog -defer -sv` 前端直接报语法错误阻塞 G2 综合；
2. `always_comb` 条件分支漏赋默认分支、隐式位宽截断告警，以及混合状态机触发 Yosys latch 与 `-Wall` 告警。

给定 `starter/dirty_fsm_unit.sv`，在不改变顶层端口与精确输入输出行为的前提下完成跨前端综合治理，交付洁净的 `dirty_fsm_unit.sv`，同时通过：
1. `verilator --lint-only -Wall` 0 Error / 0 Warning；
2. `yosys` `read_verilog -defer -sv` 综合 0 latch、0 check problems；
3. cocotb 功能回归测试（含饱和夹紧、累加清零与边界值）100% 比特精确。

## 2. 端口与功能语义（固定）

```systemverilog
module dirty_fsm_unit (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic               in_clear,
    input  logic signed [15:0] in_val,
    output logic               out_valid,
    output logic signed [15:0] out_sat
);
```
- 内部累加器 `acc` 在复位或 `in_clear == 1` 时清零（`in_valid && in_clear` 时从 `in_val` 重新开始累加）；
- 每次 `in_valid == 1` 时将 `in_val` 累加至内部 20-bit 有符号累加器，并将结果饱和夹紧至 `[-2048, +2047]` 输出到 `out_sat`，下一拍拉高 `out_valid`。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `dirty_fsm_unit.sv`（顶层模块 `dirty_fsm_unit`）的端口清单、饱和累加语义、复位行为、`verilator -Wall` 零告警与 `yosys read_verilog -defer -sv` 0-Latch 综合门禁 | 内部饱和辅助函数写法、组合逻辑默认赋值结构与状态组织自由设计 |

## 3. 综合面积连续评分（`Pass = 60.0, REF = 80.0 -> 100.0`）

- **硬门禁**：通过安全策略、Verilator `-Wall`、Yosys `-defer -sv` 零 Latch 综合与 cocotb 功能验证后获 **`60.0` 底分**（任一门禁失败记 `0` 分）。
- **连续优化维度**：以官方参考解（`80.0` 分）为锚点，按 Yosys + ABC 技术映射后的门级单元总数 **`yosys_cells`**（越精简得分越高）在 `(60.0, 100.0)` 区间连续计分。

# 任务 C06：跨前端可综合修复（Yosys `-defer -sv` + 零 Latch + Verilator `-Wall`）

## 1. 目标

这是一道**调试修复（debug）任务**。`starter/synth_clean_unit.sv` 实现了一个 4 模式有符号 16-bit 饱和算术单元，但包含三类来自真实 MSA-2 综合流（ORFS / Yosys / Verilator）的典型跨前端综合隐患：
1. **M4 Bug #8**：SystemVerilog 函数内部使用 `return` 提前返回语句，在 `yosys` 的 `read_verilog -defer -sv` 流程下触发综合前端报错；
2. **Neon Bug #3**：`always_comb` 块内部在分支条件中对信号赋值但缺少无条件默认值，导致综合推断 latch（`$_DLATCH_*`）与 Verilator `LATCH` 警告；
3. **Verilator `-Wall` 位宽与未使用信号告警**：隐式位宽截断/扩展导致 `verilator --lint-only -Wall` 失败。

请在**不改变模块名、端口清单与精确功能语义**的前提下，修复 `synth_clean_unit.sv` 使其同时通过 Verilator `-Wall`、Yosys `read_verilog -defer -sv`（0 latch、0 problems）与 cocotb 功能回归。

## 2. 固定与放开

| 固定 | 放开 |
|---|---|
| 文件名 `synth_clean_unit.sv`、模块名 `synth_clean_unit` 与端口清单 | 内部组合逻辑结构（消除 `return`、消除 latch、显式对齐位宽） |
| 4 模式算术输出 `y`、`sat_flag` 与 1 拍 `out_valid` 时序语义 | 函数内联或标准 Verilog 函数名赋值写法 |

## 3. 端口清单

```systemverilog
module synth_clean_unit (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic [1:0]         mode,      // 0: sat(a+b), 1: sat(a-b), 2: avg(a,b), 3: max(a,b)
    input  logic signed [15:0] a,
    input  logic signed [15:0] b,
    output logic               out_valid,
    output logic signed [15:0] y,
    output logic               sat_flag
);
```

## 4. 精确功能语义

- **复位**：`rst_n == 1'b0` 时 `out_valid <= 1'b0`，`y <= 16'sd0`，`sat_flag <= 1'b0`。
- **1 拍流水输出**：每拍 `out_valid <= in_valid`；当 `in_valid == 1'b1` 时按 `mode` 锁存 `y` 与 `sat_flag`：
  - `mode == 2'd0`（饱和加）：令 17-bit 有符号精确和 `s = sext17(a) + sext17(b)`。若 `s > 32767` 输出 `y = 16'sd32767, sat_flag = 1'b1`；若 `s < -32768` 输出 `y = -16'sd32768, sat_flag = 1'b1`；否则 `y = s[15:0], sat_flag = 1'b0`。
  - `mode == 2'd1`（饱和减）：令 17-bit 有符号精确差 `d = sext17(a) - sext17(b)`，同上饱和并置位 `sat_flag`。
  - `mode == 2'd2`（算术平均）：`s = sext17(a) + sext17(b)`，输出 `y = s[16:1]`（即算术右移 1 位 `s >>> 1`），`sat_flag = 1'b0`。
  - `mode == 2'd3`（有符号最大值）：`y = (a >= b) ? a : b`，`sat_flag = 1'b0`。
- **静态签核**：
  - `verilator --lint-only -Wall --top-module synth_clean_unit synth_clean_unit.sv` 退出码 0（采用严格档 `strict_wall`，不放行 `WIDTHEXPAND`/`UNUSEDSIGNAL`）；
  - `yosys -p "read_verilog -defer -sv synth_clean_unit.sv; hierarchy -check -top synth_clean_unit; proc; opt; check -assert; stat"` 退出码 0、0 latch、0 check problems。

## 5. 综合面积连续评分（`Pass = 60.0, REF = 80.0 -> 100.0`）

- **硬门禁**：通过安全策略、Verilator `-Wall`、Yosys `-defer -sv` 零 Latch 综合与 cocotb 全部功能验证后获 **`60.0` 底分**（任一门禁失败记 `0` 分）。
- **连续优化维度**：以官方参考解（`80.0` 分）为锚点，按 Yosys + ABC 技术映射后的门级单元总数 **`yosys_cells`**（越精简得分越高）在 `(60.0, 100.0)` 区间连续计分。

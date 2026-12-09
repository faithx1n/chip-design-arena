# 任务 H09：两级流水线 4-State GLS X-Prop 检出

## 1. 背景与目标

在 2-state 仿真器（如默认 Verilator）中，未复位寄存器和 SRAM 初值为 0，`0 * 0 = 0`，因此两类高危流片缺陷会被彻底掩盖：
1. **乘法器 `0 * X = X` 传播**：未复位 SRAM/Regfile（256-bit `rf_mem[0:7]`）在上电后为全 `X`；首拍累加若靠 `scale = 0` 去乘 `rf_mem[idx]`，在 4-state 仿真与门级网表（GLS）中 `X * 0` 产生全 `X`；
2. **无效流水级未门控导致的输出 `X` 泄漏**：当有效位 `s1_valid_r == 0`（复位后气泡或无效输入周期）时，未复位的 Stage-1 数据流水寄存器仍为 `X`；若 Stage-2 输出 `out_data` 未被复位且未受 `s1_valid_r` 门控，`X` 会直接泄漏到模块输出端口！

本题提供存在上述两类缺陷的两级流水线乘累加模块 `starter/pipe_xprop_dut.sv`（流水延迟固定为 2 拍：`in_valid` 输入后第 2 个上升沿输出 `out_valid` 与 `out_data`；当 `first_acc == 1` 时新值为 `val_in`，当 `first_acc == 0` 时新值为 `((prev_acc * scale_q8) >>> 8) + val_in`，并支持同槽背靠背 Stage-2 -> Stage-1 前递）。

你需要修复 `pipe_xprop_dut.sv`，同时满足：
1. **严禁复位 256-bit 数据阵列 `rf_mem[0:7]`**：Yosys 综合审计要求 0 latch 且全模块带复位触发器总位宽 `<= 80` bits；
2. **严格 4-state `iverilog` 全 X 初值仿真零 X 泄漏**：复位期、气泡期（含无效输入驱动为 `X`）及所有有效累加拍中，`out_valid` 与 `out_data` 均不得出现任何 `X/Z`，且两级流水数值位精确匹配；
3. **Verilator 标准分层静态 Lint 零错误**。

## 2. 固定与放开

| 固定 | 放开 |
|---|---|
| 提交文件 `pipe_xprop_dut.sv`，模块名 `pipe_xprop_dut` 及端口信号位宽、2 拍流水延迟语义 | 内部旁路 MUX、有效门控及前递实现方式 |
| 带复位触发器总位宽 `<= 80` bits（禁止复位 `rf_mem`）且 0 latch | 非复位流水寄存器的组织方式 |

## 3. 评分器调用方式

评分器依次执行：标准分层 Verilator Lint、Yosys 展平展开审计（0 latch + 带复位 FF `<= 80` bits）、以及 `iverilog -g2012` + `vvp` 严格 4-state 全 X 初值与气泡 X 注入仿真。

## 4. 连续优化评分维度（Pass = 60.0，官方参考解锚点 = 80.0，上限 100.0）

通过全部硬门禁（Verilator Lint、0 Latch、无数组复位 `reset_ff_count <= 80` 及 4-state GLS 零 X 传播数值精确仿真）后获得基础分 `60.0`，以官方参考解为 `80.0` 分锚点，按无饱和对数 Sigmoid 曲线评估以下硬件面积效率指标（越小越好）：
- **综合基础单元与触发器总数（`yosys_cells`）**：Yosys 展开映射后的底层逻辑门与触发器单元总数（鼓励在严守 2 拍流水语义与零 X 传播前提下精简冗余流水寄存器与旁路选择器）。

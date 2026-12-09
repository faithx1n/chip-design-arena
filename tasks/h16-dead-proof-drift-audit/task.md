# 任务 H16：“全绿假象”下的验证范围漂移（Dead-Branch Proof）与参数断层审计修复

## 1. 背景与目标

本题考察多模块子系统集成验证中经典的“验证范围漂移（Dead-Branch Proof）”真实工业事故链：
- 子模块 `starter/ctrl_core.sv` 自带一套内部输出逻辑（`USE_EXT_OUT = 1'b0`），且配套的 `starter/fpv_ctrl_only.sv` 能跑出 100% 全绿的 `prove + cover`；
- 然而在顶层 `starter/top_subsys.sv` 集成时，设计将 `ctrl_core` 切成了 `.USE_EXT_OUT(1'b1)` 并由外部模块 `starter/ext_out_unit.sv` 接管真正的顶层输出 `m_o_*`——导致原来的 FPV 实际上证死的是一个**已被顶层旁路掉的死代码分支**！
- 在这层“全绿假象”掩护下，生产生效路径中隐藏了 **3 个真实缺陷**：
  1. **生效输出引擎反压丢拍 Bug**（`ext_out_unit.sv`）：输出状态机未门控 `m_o_tready`，一旦下游拉低 `m_o_tready` 反压即直接吞拍并破坏 AXI4-Stream 保持协议；
  2. **跨模块参数断层**（`ext_out_unit.sv` + `top_subsys.sv`）：规格要求顶层支持可配置头数 `parameter int H_Q = 8`（每头 2 拍输出，共 `2 * H_Q` 拍），但 `ext_out_unit.sv` 把末头判据硬编码为 `4'd7`（且顶层未透传 `.H_Q(H_Q)`），一缩参数（如 `H_Q = 2` 或 `H_Q = 4`）立即越界/永不拉高 `m_o_tlast`；
  3. **默认参数漂移**（`ctrl_core.sv`）：规格锁定计算阶段固定为 `PROC_CYC = 8` 拍，顶层覆写了 `.PROC_CYC(8)`，但 `ctrl_core.sv` 自身的默认参数仍残留旧值 `PROC_CYC = 4`。

请完成审计、最小化修复并补齐真正覆盖顶层生效路径的黑盒 FPV，提交以下 **4 个文件**：
1. **`ctrl_core.sv`**：将默认参数 `PROC_CYC` 同步为规格值 `8`（保持端口与复位安全态 `ST_RESET` 不变）；
2. **`ext_out_unit.sv`**：新增 `parameter int H_Q = 8` 消除硬编码 `4'd7`，并修复 AXI4-Stream 反压逻辑（`m_o_tvalid && !m_o_tready` 时冻结输出与计数器，`drain_done` 握手当拍清零状态防重入）；
3. **`top_subsys.sv`**：向 `ext_out_unit` 正确透传 `.H_Q(H_Q)`；
4. **`fpv_top_subsys.sv`**：100% 纯黑盒无界 FPV 顶层（**顶层模块须声明 `module fpv_top_subsys #(parameter int H_Q = 2)` 并实例化 `top_subsys #(.H_Q(H_Q))`**，零 `u_dut.` 跨层级点引用），证明复位静默、输入/输出通道互斥、反压 `m_o_tvalid/m_o_tlast` 稳定、精确 `2 * H_Q` 拍与唯一末拍 `m_o_tlast`，并包含反压下背靠背 2 笔事务的可达 `cover`！

## 2. 固定与放开

| 固定 | 放开 |
|---|---|
| 提交 `ctrl_core.sv`、`ext_out_unit.sv`、`top_subsys.sv`、`fpv_top_subsys.sv` | `ext_out_unit` 内部状态编码与 `fpv_top_subsys` 观测器写法 |
| 顶层模块名 `top_subsys #(.H_Q(8))` 与端口清单不变，输入固定 2 拍、计算固定 `PROC_CYC = 8` 拍、输出固定 `2 * H_Q` 拍；RTL 须通过 `verilator --lint-only -Wall` 与 Yosys 0 Latch | — |
| `fpv_top_subsys.sv` 严禁重定义 DUT 模块、严禁 `u_dut.` 跨层级点引用；3 个 DUT RTL 文件中严禁使用任何 `assume`，`fpv_top_subsys.sv` 仅允许对启动初期复位施加初始化 `assume`（评分器以 `chparam -set H_Q 2` 运行 `abc pdr` `mode prove` 与 `smtbmc bitwuzla` `mode cover, depth 60`，并用 `H_Q=2/4` 黄金黑盒 FPV 及故障注入设计反杀验证） | — |

## 3. 连续优化评分维度（Pass = 60.0，官方参考解锚点 = 80.0，上限 100.0）

通过全部硬门禁（双参数 Verilator `-Wall` 与 Yosys 0 Latch、`ctrl_core` 默认 `PROC_CYC=8` 校验、顶层无界 PDR `prove` + `cover`、`H_Q=2/4` 黄金 FPV 审计及原始缺陷反杀）后获得基础分 `60.0`，以官方参考解为 `80.0` 分锚点，综合评估（均越小越好）：
- **顶层可综合硬件资源精简度（`yosys_cells`）**：`top_subsys` 展平综合后的底层逻辑门与触发器单元总数；
- **黑盒形式化属性精简度（`prop_clauses`）**：`fpv_top_subsys.sv` 剔除注释后的语句与布尔/条件子句复杂度；
- **无界 PDR 证明收敛耗时（`prove_wall_sec`）**：顶层 `abc pdr` `mode prove` 收敛耗时。

# 任务 H07：RTL 与综合后门级网表 Yosys EQY 逻辑等价性检查（LEC-1）

## 1. 背景与目标

综合（Synthesis）或手工网表 ECO 后，必须运行逻辑等价性检查（LEC）以数学证明门级网表与黄金 RTL 在全部输入和状态空间内完全等价，同时必须可靠捕获微小门级 ECO 缺陷，防止“自比自”或空策略假通过。

本题提供：
- 黄金 RTL：`starter/alu_core.sv`（16-bit 四操作寄存型 ALU：`ADD / SUB / XOR / AND` + `zero_flag`）；
- Yosys 综合后的干净门级网表：`starter/alu_core_gate.v`。

请编写合法的 `eqy` 配置文件 `lec.eqy`，使得真实 `eqy -f lec.eqy` 满足：
1. **干净网表等价证明通过**：在干净 `alu_core.sv` <-> `alu_core_gate.v` 上 `eqy` 返回 `PASS`（退出码 0）；
2. **隐藏 ECO 变异网表必抓不等价**：评分器会将 `alu_core_gate.v` 依次替换为 **2 个隐藏 ECO 缺陷门级网表**，提交的 `lec.eqy` 必须在 2/2 变异网表上全部触发 `eqy` 返回 `FAIL`。

## 2. 固定与放开

| 固定 | 放开 |
|---|---|
| 提交文件 `lec.eqy`，在 `[gold]` 中读取相对路径 `alu_core.sv`，在 `[gate]` 中读取相对路径 `alu_core_gate.v` | `[strategy ...]`、`[collect ...]`、`[partition ...]`、`[match ...]` 及 Yosys 预处理命令序列 |
| 顶层模块名 `alu_core`，禁止在 `lec.eqy` 中调用 shell 命令或跳过门级网表比对 | — |

## 3. 评分器调用方式

评分器将 `alu_core.sv`、`alu_core_gate.v`（干净版与 2 份 ECO 变异版）及你的 `lec.eqy` 置入同一临时工作目录并执行 `eqy -f lec.eqy`。

## 4. 连续优化评分维度（Pass = 60.0，官方参考解锚点 = 80.0，上限 100.0）

通过全部硬门禁（静态防绕过策略、干净网表等价证明及 2/2 ECO 故障注入不等价检出）后获得基础分 `60.0`，以官方参考解为 `80.0` 分锚点，按无饱和对数 Sigmoid 曲线综合评估以下指标（均越小越好）：
- **EQY 指令精简度（`eqy_directives`）**：剔除注释后的有效 EQY/Yosys 指令条数；
- **等价分区聚合度（`eqy_partitions`）**：干净 LEC 证明生成的等价分区数（鼓励合理分组收敛、避免碎片化切点）；
- **等价证明收敛耗时（`eqy_wall_sec`）**：干净网表 EQY 等价证明耗时。

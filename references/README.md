# references：开源芯片参考实现库

本目录收录 Chip Design Arena 端到端芯片任务的**官方开源参考实现（`references/<design_id>/`）**，与被测模型的评测提交目录（`submissions/<model>/<task_id>/`）彻底分离。

## 当前收录

| 设计 ID | 领域 (`domain`) | 说明 | 路径 |
|---|---|---|---|
| `msa2-attention` | `ai_accelerator` | 128:1 GQA、1M 上下文稀疏注意力硬件核（含架构/数值模型、可综合 RTL、DPV/FPV 形式化签核、验证环境与覆盖率/故障注入设计报告） | [references/msa2-attention/](msa2-attention/) |

> 未来接入新的端到端芯片设计（如 RISC-V 处理器核、NoC 路由器、DMA/互联控制器、密码加速引擎等）时，若公开提供基线参考实现，均按 `references/<design_id>/` 组织。

## 目录结构约定

```text
references/<design_id>/
  spec/     端到端接口规格、验收准则与双向追溯矩阵（task.md、acceptance.md、traceability.md）
  arch/     架构建模与位精准数值模型（MAS.md、arch_dse.py、num_model.py、arch_prediction.json）
  rtl/      可综合 RTL 与声明式宏配置（pnr_macros.json）
  formal/   DPV/FPV/LEC 形式化验证工程与精简报告（formal_summary.json、FORMAL_REPORT.md）
  tb/       独立黑盒验证环境与覆盖率签核报告（VPLAN.md、COVERAGE_REPORT.md、WAIVERS.md）
  mutants/  提交侧故障注入测试套件与精简结果（g2b_summary.json）
  pnr/      ORFS 物理实现配置与精简版图/时序签核指标（summary/）
  signoff/  Post-PnR 门级等价性、4-State GLS、SDF 与动态功耗签核报告（SIGNOFF_REPORT.md）
  fpga/     可选板级硬件原型签核报告（FPGA_REPORT.md）
```

## 快速本地验证示例（`msa2-attention`）

```bash
# 1. 前端静态签核（Verilator -Wall + Yosys 0-Latch + 宏安全校验）
bash references/msa2-attention/rtl/run_lint.sh

# 2. 公开向量与协议压力仿真
bash harness/sim/run_sim.sh \
  --top msa2_attention \
  --vip-dir references/msa2-attention/sim \
  --vip-module vip_msa2 \
  --ref-dir references/msa2-attention/ref \
  --rtl references/msa2-attention/rtl \
  --vectors references/msa2-attention/public \
  --out /tmp/sim_msa2_ref

# 3. 形式化验证（中间产物自动输出至 /tmp，源码目录零污染）
bash references/msa2-attention/formal/run_dpv.sh
bash references/msa2-attention/formal/run_fpv.sh
```

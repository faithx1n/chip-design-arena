# 题目目录与契约规范（Task Schema）

本规范适用于全部 7 条能力赛道（A–F, H）与多元芯片领域，确保任意新题可被 `harness/run_task.py` 与 `harness/export_harbor.py` 自动发现、校验与容器化评测。

---

## 1. 命名与正交标签

- 独立赛道题统一命名为 `<track><num>-<slug>`（如 `a04-fp8-e4m3-codec`、`f01-lut-quarter-wave-refactor`、`h02-sincos-exp-dpv`）。
- 每题在 `task.json` 声明 `track`（`A`/`B`/`C`/`D`/`E`/`F`/`H`）、`domain`（`ai_accelerator`、`arithmetic_dsp`、`memory_subsystem`、`interconnect_streaming`、`eda_verification`、`cpu_riscv`、`noc_router`、`crypto_security`、`codec_signal`、`general_rtl`）与 `design_family`。

---

## 2. 目录结构

```text
# 公开任务目录：tasks/<task_id>/
task.json          # 机器可读元数据（必填）
task.md            # 接口与规格（明确固定/放开边界）
acceptance.md      # 门禁、误差预算、连续优化目标与安全红线
traceability.md    # 规格条款 ↔ 评测检查双向追溯矩阵
public/            # 少量确定性公开样例
starter/           # 【重构/调试/验证/形式化题】初始代码骨架
demo_eval/         # 【仅 public_demo 题】开箱自检评分器与正/负样例

# 私有评测目录：private/tasks/<task_id>/（全隐藏题位于 private/heldout_tasks/<task_id>/）
grader/grade.py    # 私有评分器（调用 harness/verifier/）
heldout/           # 外置隐藏保留集向量与清单
reference_solution/# 官方 SOTA 参考解（用于自检与 80.0 锚定）
negative_solutions/# 对抗负例集（防假阳性与空证）
```

---

## 3. `task.json` 核心字段

```json
{
  "task_id": "f01-lut-quarter-wave-refactor",
  "track": "F",
  "domain": "arithmetic_dsp",
  "design_family": "generic",
  "split": "public_demo",
  "title": "三角函数 LUT 对称压缩与门级面积重构",
  "version": "1.0.0",
  "difficulty": "medium",
  "weight": 2.0,
  "task_kind": "refactor",
  "top_module": "sincos_unit",
  "gates": ["G1", "G2"],
  "starter_dir": "starter/",
  "agent_timeout_sec": 1500
}
```

- `split`：`public_demo` / `public` / `private_heldout`（必须与物理目录严格一致）。
- `difficulty` & `weight`：`easy` (`1.0`) / `medium` (`2.0`) / `hard` (`3.0`)（目标比例 `20% : 50% : 30%`）。
- `task_kind`：`spec_audit` | `modeling` | `from_scratch` | `verification` | `formal` | `pnr_closure` | `refactor` | `debug` | `end_to_end`。

---

## 4. 宏配置安全契约与结果归档

- **声明式 SRAM 宏白名单**：使用 ASAP7 FakeRAM 宏时仅允许提交 `rtl/pnr_macros.json`（由 `harness/pnr/macros_gen.py` 强校验），严禁提交自定义 `pnr_macros.mk` 或重定义平台 `fakeram*` 宏。
- **评测结果归档**：统一记录于 `results/<task_id>/<model>/metrics.json`（含环境指纹、门禁结果、PPA 与辅助成本指标），详见 [results/README.md](../results/README.md)。

# 形式化验证签核报告（`references/msa2-attention`）

> 由 `formal/parse_formal.py` 从 SymbiYosys 运行产物自动提取，仅保留精简签核数据；原始 `.il` / `.smt2` / `status.sqlite` / `model/` / `engine_0/` 中间目录统一输出至外部工作目录（默认 `/tmp/msa2_ref_*`），不入库。

## 1. 总览摘要

- **总状态**：`PASS`（`14 / 14` 个子任务全部通过）
- **覆盖套件**：6 个 `.sby` 任务（DPV 算术穷尽证明 + FPV 控制通路无界证明与防虚假通过 Cover）
- **总计断言 / 覆盖证人**：Assert `178 / 178`，Cover `24 / 24`
- **更新时间（UTC）**：`2026-12-07T20:19:25Z`

## 2. 分任务明细

| 套件 | `.sby` 任务 | 子任务 | 模式 | 深度 | 引擎 | Assert | Cover | 耗时 (s) | 结论 |
|---|---|---|---|---:|---|---:|---:|---:|---|
| DPV | `dpv01_fp8.sby` | `prove` | `bmc` | `1` | `smtbmc bitwuzla` | `14/14` | `-` | `0` | **PASS** |
| DPV | `dpv01_fp8.sby` | `cover` | `cover` | `1` | `smtbmc bitwuzla` | `-` | `5/5` | `0` | **PASS** |
| DPV | `dpv03_exp.sby` | `prove` | `bmc` | `5` | `smtbmc bitwuzla` | `6/6` | `-` | `6` | **PASS** |
| DPV | `dpv03_exp.sby` | `cover` | `cover` | `5` | `smtbmc bitwuzla` | `-` | `4/4` | `0` | **PASS** |
| DPV | `dpv04_bf16.sby` | `prove` | `bmc` | `1` | `smtbmc bitwuzla` | `8/8` | `-` | `0` | **PASS** |
| DPV | `dpv04_bf16.sby` | `cover` | `cover` | `1` | `smtbmc bitwuzla` | `-` | `5/5` | `0` | **PASS** |
| DPV | `dpv05_fp8_mant_mac.sby` | `prove` | `bmc` | `1` | `smtbmc bitwuzla` | `9/9` | `-` | `38` | **PASS** |
| DPV | `dpv05_fp8_mant_mac.sby` | `cover` | `cover` | `1` | `smtbmc bitwuzla` | `-` | `4/4` | `0` | **PASS** |
| FPV | `fpv_ctrl_fsm.sby` | `prove_small` | `prove` | `∞` | `abc pdr` | `52/52` | `-` | `0` | **PASS** |
| FPV | `fpv_ctrl_fsm.sby` | `prove_full` | `prove` | `4` | `smtbmc bitwuzla` | `28/28` | `-` | `0` | **PASS** |
| FPV | `fpv_ctrl_fsm.sby` | `cover_b2b` | `cover` | `60` | `smtbmc bitwuzla` | `-` | `4/4` | `5` | **PASS** |
| FPV | `fpv_out_drain.sby` | `prove_small` | `prove` | `∞` | `abc pdr` | `31/31` | `-` | `6` | **PASS** |
| FPV | `fpv_out_drain.sby` | `prove_full` | `prove` | `4` | `smtbmc bitwuzla` | `30/30` | `-` | `0` | **PASS** |
| FPV | `fpv_out_drain.sby` | `cover_b2b` | `cover` | `185` | `smtbmc bitwuzla` | `-` | `2/2` | `128` | **PASS** |

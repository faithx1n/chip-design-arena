# 三合一覆盖率签核报告（`msa2_attention`）

## 1. 总览摘要

| 覆盖率维度 | 命中 / 总项 | 覆盖率 | 说明 |
|---|---:|---:|---|
| **Code — Line (RTL 9 模块)** | `522 / 530` | **`98.49%`** | Verilator `--coverage-line`（排除外部 FakeRAM 行为库） |
| **Code — Toggle (RTL 9 模块)** | `20496 / 20990` | **`97.65%`** | Verilator `--coverage-toggle`（含未使用/常量位，详见 Waiver） |
| **Functional — Black-Box (`cg_blackbox`)** | `47 / 47` | **`100.00%`** | 纯顶层端口/规格 VPlan 覆盖点 + 关键 Cross |
| **Microarch — White-Box (`cg_whitebox`)** | `40 / 40` | **`100.00%`** | 非侵入式内部微架构事件观察器（`MSA2_TB_WHITEBOX=1`） |

## 2. 按模块代码覆盖率明细（Verilator）

| RTL 模块 | Line 命中 / 总计 | Line % | Toggle 命中 / 总计 | Toggle % | 未命中行号 |
|---|---:|---:|---:|---:|---|
| `kv_dequant_unit.sv` | `21/21` | `100.00%` | `524/592` | `88.51%` | `None` |
| `msa2_attention.sv` | `7/7` | `100.00%` | `1556/1600` | `97.25%` | `None` |
| `msa2_bf16_pack.sv` | `4/4` | `100.00%` | `320/378` | `84.66%` | `None` |
| `msa2_bfp_fold.sv` | `9/9` | `100.00%` | `388/388` | `100.00%` | `None` |
| `msa2_ctrl_fsm.sv` | `14/17` | `82.35%` | `246/346` | `71.10%` | `320, 329, 367` |
| `msa2_luts.sv` | `135/136` | `99.26%` | `454/470` | `96.60%` | `138` |
| `msa2_mac_lane.sv` | `57/58` | `98.28%` | `9917/10100` | `98.19%` | `367` |
| `msa2_out_drain.sv` | `275/278` | `98.92%` | `4699/4722` | `99.51%` | `267, 445, 495` |
| `sram_sp_wrapper.sv` | `0/0` | `0.00%` | `2392/2394` | `99.92%` | `None` |

## 3. 黑盒功能覆盖率明细（`cg_blackbox`）

| Coverpoint / Cross | 命中 / 总桶 | 覆盖率 | 未命中桶 |
|---|---:|---:|---|
| `cp_reset_phase` | `6/6` | `100.00%` | `None` |
| `cp_n_pages` | `5/5` | `100.00%` | `None` |
| `cp_out_bp_mode` | `4/4` | `100.00%` | `None` |
| `cp_in_bubble_mode` | `3/3` | `100.00%` | `None` |
| `cp_b2b_seq` | `2/2` | `100.00%` | `None` |
| `cp_fp8_classes` | `5/5` | `100.00%` | `None` |
| `cp_bf16_out_classes` | `4/4` | `100.00%` | `None` |
| `cp_softmax_regime` | `6/6` | `100.00%` | `None` |
| `x_pages_x_bp` | `8/8` | `100.00%` | `None` |
| `x_b2b_x_bp` | `4/4` | `100.00%` | `None` |

## 4. 白盒微架构覆盖率明细（`cg_whitebox`）

| Coverpoint / Cross | 命中 / 总桶 | 覆盖率 | 未命中桶 |
|---|---:|---:|---|
| `wb_ctrl_q_state` | `4/4` | `100.00%` | `None` |
| `wb_ctrl_pg_state` | `4/4` | `100.00%` | `None` |
| `wb_pingpong_concurrent` | `2/2` | `100.00%` | `None` |
| `wb_grp_pipe_3way` | `1/1` | `100.00%` | `None` |
| `wb_drain_d_state` | `11/11` | `100.00%` | `None` |
| `wb_drain_bp_states` | `2/2` | `100.00%` | `None` |
| `wb_drain_lm_one` | `2/2` | `100.00%` | `None` |
| `wb_smax_branch` | `4/4` | `100.00%` | `None` |
| `wb_bfp_ds_sign` | `3/3` | `100.00%` | `None` |
| `wb_bfp_s_new` | `4/4` | `100.00%` | `None` |
| `wb_exp_regime` | `3/3` | `100.00%` | `None` |

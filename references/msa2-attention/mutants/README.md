# G2b 提交侧故障注入测试报告（Mutation Audit）— `msa2_attention`（全尺寸 `P_H=4`）

> **工具**：[`run_mutants.py`](run_mutants.py)（纯黑盒验证套件 [`../tb/run_tb.sh`](../tb/run_tb.sh)，`MSA2_TB_FAST_G2B=1`）  
> **数据**：[`g2b_summary.json`](g2b_summary.json)  
> **结论**：冻结 `P_H=4` 干净 RTL 基线 **PASS**；10 个手术级非等价故障注入设计 **10 / 10 (100.0%) 全部检出**，总耗时 `519.9s`（3 并发 worker）。

| # | Mutant ID | 目标 RTL | 注入缺陷描述 | 状态 | 耗时 (s) | 命中判定依据 |
|---:|---|---|---|---|---:|---|
| 01 | `m01_v_slice_offset` | `msa2_attention.sv` | V 切片误读 `KV[0:191]` 而非 `KV[64:255]` | **KILLED** | 47.0 | `[reset_5phase_recovery] 24489 elements exceed tolerance (max_abs=6.988e+00)` |
| 02 | `m02_bf16_drop_rne` | `msa2_bf16_pack.sv` | 取消 BF16 RNE 舍入退化为向零截断 | **KILLED** | 67.9 | `[reset_5phase_recovery] systematic gain error 2.709e-03 > 5.000e-04` |
| 03 | `m03_bfp_ds_neg_zeroed` | `msa2_bfp_fold.sv` | BFP32 折叠丢弃 `ds < 0` 降档左移路径 | **KILLED** | 110.7 | `[reset_5phase_recovery] 1974 elements exceed tolerance (max_abs=8.392e-01)` |
| 04 | `m04_fp8_gain_bias` | `kv_dequant_unit.sv` | FP8 尾数乘加注入 `~0.2%` 系统增益偏置 | **KILLED** | 100.0 | `[reset_5phase_recovery] 6261 elements exceed tolerance (max_abs=3.093e-02)` |
| 05 | `m05_bfp_no_gamma` | `msa2_bfp_fold.sv` | 在线 Softmax `O_ACC` 折叠强行令 `gamma=1.0` | **KILLED** | 86.0 | `[reset_5phase_recovery] 11376 elements exceed tolerance (max_abs=5.158e+00)` |
| 06 | `m06_b2b_stale_first_page` | `msa2_ctrl_fsm.sv` | 事务间忘记复位 `first_page <= 1`（仅 B2B Q2 触发） | **KILLED** | 95.6 | `[prop_zero_q_uniform_mean] 24576 elements exceed tolerance (max_abs=1.220e+00)` |
| 07 | `m07_score_wrong_scale` | `msa2_mac_lane.sv` | `1/sqrt(256)` 缩放移位错 1 bit（`>>> 9` 替代 `>>> 10`） | **KILLED** | 98.8 | `[reset_5phase_recovery] 24278 elements exceed tolerance (max_abs=2.347e+00)` |
| 08 | `m08_drain_bp_overwrite` | `msa2_out_drain.sv` | `m_o_tready=0` 反压期间忽略 `out_hold` 覆写输出 | **KILLED** | 95.8 | `AXI4-Stream violation: m_o_tdata changed under backpressure (cyc 16650)` |
| 09 | `m09_drain_reset_tvalid` | `msa2_out_drain.sv` | `rst_n=0` 期间拉高 `m_o_tvalid=1`（违反复位卫生） | **KILLED** | 4.7 | `Reset hygiene violation: m_o_tvalid != 0 at reset cycle 2` |
| 10 | `m10_drain_wrong_tlast` | `msa2_out_drain.sv` | `m_o_tlast` 提前 1 拍拉高（`b_cnt==4` 替代 `5`） | **KILLED** | 42.2 | `Output byte count mismatch: expected 49152, got 49088` |

> **关键方法论验证**：`m02_bf16_drop_rne` 单元素误差完全落在 `1% rtol` 容差之内，但在 `gain_err <= 5e-4` 系统增益门禁下（实测 `2.709e-3`）被一击必杀——直接印证了 BF16 输出规格必须保留 `gain_err <= 5e-4` 门禁的必要性！

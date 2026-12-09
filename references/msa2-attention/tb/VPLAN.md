# 工业级动态验证计划（Verification Plan / VPlan）— `msa2_attention`

> **适用范围**：`references/msa2-attention` 全尺寸 `H_Q=128` 主分支注意力核（预旋转 OCP FP8 E4M3FN KV Cache + BF16 输出，核内无 RoPE）  
> **参考规格**：[`spec/task.md`](../spec/task.md)（功能与协议规格）、[`arch/num_model.py`](../arch/num_model.py)（位真数值模型）  
> **覆盖率三合一签核标准**：
> 1. **黑盒功能覆盖率（Black-Box Functional Coverage）**：`100.0%`（47/47 bins，零内部层级依赖，可直接复用至 G2b 故障注入设计测试）；
> 2. **白盒微架构覆盖率（White-Box Microarch Coverage，`MSA2_TB_WHITEBOX=1`）**：`100.0%`（40/40 bins，独立非侵入式观察器，验证 FSM 全状态、Ping-Pong 并发、3 级组间流水并发、BFP32 `ds < 0 / == 0 / > 0`、`s_new` 档位、`lm_one`、`D_WAIT_LAST` 反压等）；
> 3. **代码覆盖率（Verilator Code Coverage）**：合并全回归 `.dat` 后经 `verilator_coverage` 统计，目标 **Line Coverage ≥ 98%**（排除项须在 [`WAIVERS.md`](WAIVERS.md) 逐行给出物理/数学/形式化不可达证明），并输出按 9 个 RTL 模块细分的 Line 与 Toggle 覆盖率表。

---

## 1. 规格条款 → 测试点（Testpoint）分解矩阵

### F1：时钟与异步复位协议（`references/msa2-attention/spec/task.md §6.2`）
| TP ID | 规格条款 | 验证目标与判定准则 | 映射用例 | 覆盖点 |
|---|---|---|---|---|
| `TP_F1_01` | `task.md §6.2` | 异步复位有效期间（`rst_n == 0`），`m_o_tvalid == 0`、`s_q_tready == 0`、`s_kv_tready == 0` 逐拍严格成立 | 全用例（Monitor 常驻）+ `t01_reset_matrix` | `cp_reset_phase` |
| `TP_F1_02` | `task.md §6.2` | 复位释放后 ≤ 16 周期内拉高 `s_q_tready` 接受新查询 | 全用例（Monitor 常驻） | `cp_reset_phase` |
| `TP_F1_03` | `task.md §6.2` | **5 阶段中途异步复位恢复**：在 `ST_Q_RECV`、`ST_KV_RUN(首页)`、`ST_KV_RUN(双页并发)`、`ST_OUT_DRAIN(中段)`、`ST_OUT_DRAIN(m_o_tlast反压锁存)` 5 个关键时刻拉低 `rst_n`，撤离后立即发起完整查询精度无污染 | `t01_reset_matrix` | `cp_reset_phase` |

### F2：AXI4-Stream 协议、反压稳定性与事务守恒（`references/msa2-attention/spec/task.md §6.3, §6.6`）
| TP ID | 规格条款 | 验证目标与判定准则 | 映射用例 | 覆盖点 |
|---|---|---|---|---|
| `TP_F2_01` | `task.md §6.4, §6.6` | 严格拍数守恒：Q = 512 拍、KV 每页 = 64 拍、O = 768 拍（49,152 B）；`m_o_tlast` 仅在第 768 拍置 1 且严格晚于 `s_kv_tuser` 握手拍 | 全用例（Monitor 常驻） | `cp_n_pages` |
| `TP_F2_02` | `task.md §6.3` | **输出反压稳定性**：`m_o_tvalid && !m_o_tready` 期间，`m_o_tvalid/m_o_tdata/m_o_tlast` 逐比特冻结不变；覆盖 `none`、`random`、`burst_24cyc`（24 拍连续停顿跨头与高低半拍）、`tlast_stall`（卡死第 768 拍） | `t07_protocol_stress_b2b`, `t08_constrained_random` | `cp_out_bp_mode`, `x_pages_x_bp` |
| `TP_F2_03` | `task.md §6.3` | **输入气泡模式**：Q 与 KV 通道覆盖 `none`、`random`、`boundary_stall`（在 `tlast`/`tuser` 拍前人为插入气泡） | `t07_protocol_stress_b2b`, `t08_constrained_random` | `cp_in_bubble_mode` |
| `TP_F2_04` | `task.md §6.6` | **无复位背靠背多事务零残留**：不打复位连续跑多笔变长、符号反转、规模跳变查询，零状态/SRAM 残留 | `t07_protocol_stress_b2b`, `t08_constrained_random` | `cp_b2b_seq`, `x_b2b_x_bp` |

### F3：预旋转 KV 语义、无 Oracle 数学性质与 BF16 数值审计（`references/msa2-attention/spec/task.md §2, §5, §6.4`）
| TP ID | 规格条款 | 验证目标与判定准则 | 映射用例 | 覆盖点 |
|---|---|---|---|---|
| `TP_F3_01` | `task.md §2, §5` | **无 Oracle 数学不变量 #1（Zero-V / Zero-Q）**：`V=0 ⇒ O===0`；`Q=0 ⇒ O[h,d]==mean_t(V[t,d])`（直接捕系统增益偏置 `gain_err <= 5e-4`） | `t02_prop_invariants` | `cp_softmax_regime` |
| `TP_F3_02` | `task.md §2` | **无 Oracle 数学不变量 #2（2× 齐次线性）**：`Q[64:256]=0` 解耦分数与 V，`O(Q, K, 2V) == 2·O(Q, K, V)` | `t02_prop_invariants` | `cp_softmax_regime` |
| `TP_F3_03` | `task.md §2, §6.6` | **无 Oracle 数学不变量 #3（页到达置换不变性）**：预旋转 KV 下正序与逆序送入多页输出一致且对齐独立 FP64 Oracle | `t02_prop_invariants` | `cp_softmax_regime` |
| `TP_F3_04` | `task.md §5.1, §5.4` | **FP8 E4M3FN 全 256 码点全覆盖**：包含 `±0 (0x00/0x80)`、全 14 个次正规数、全正规数、`±448 (0x7E/0xFE)`，并单独验证异常码点 `0x7F/0xFF (NaN)` 被硬件安全归零、输出零 BF16 NaN/Inf | `t03_fp8_all_codes_and_bf16` | `cp_fp8_classes`, `cp_bf16_out_classes` |
| `TP_F3_05` | `task.md §2, §3` | **128:1 GQA 独立头隔离与 V 切片对齐**：128 个 Q 头各不相同，验证 `V = KV[64:255]` 切片零偏移、无头间串扰 | `t03_fp8_all_codes_and_bf16`, `t05_high_snr_gain` | `cp_softmax_regime` |
| `TP_F3_06` | `task.md §5.4, §6.4` | **BF16 输出动态范围与 RNE 舍入**：覆盖 `0.0`、极小输出（`< 2^-13`）、中等值、极大值（`±448`），零 BF16 NaN/Inf（`exp != 0xFF`），高 SNR 增益误差 `gain_err <= 5e-4`（可直抓 RNE 退化为截断的 `~0.39%` 偏置） | `t03_fp8_all_codes_and_bf16`, `t05_high_snr_gain` | `cp_bf16_out_classes` |

### F4：在线 Softmax 与 BFP32 微架构深水区（`references/msa2-attention/spec/task.md §2`）
| TP ID | 规格条款 | 验证目标与判定准则 | 映射用例 | 覆盖点 |
|---|---|---|---|---|
| `TP_F4_01` | `task.md §2` | **全负分数（All-Negative）**：所有 token 点积均为强负数，抓 `m_run` 误初始化为 `0` 及定标偏置 | `t04_adversarial_softmax` | `cp_softmax_regime`, `wb_smax_branch` |
| `TP_F4_02` | `task.md §2` | **跨页重缩放 `ds > 0` / `ds == 0` / `ds < 0` 全路径**：构造递增分数尖峰触发 `m_new > m_old` 且 `gamma → 0` 导致 `s_new < s_old`（**`ds < 0` 降档左移路径**），同时覆盖平坦累加 `ds > 0` 与 `N=1` | `t04_adversarial_softmax`, `t06_bfp32_ds_and_outliers` | `cp_softmax_regime`, `wb_bfp_ds_sign` |
| `TP_F4_03` | `task.md §2` | **大模型真实对抗分布**：离群通道（Outliers，30× 幅值放大）+ 首/末页 Attention Sink 尖峰 Softmax（`dx < -16` 触发 `exp=0` 截断） | `t06_bfp32_ds_and_outliers`, `t10_full128_outliers_sink` | `cp_softmax_regime`, `wb_exp_regime` |
| `TP_F4_04` | `task.md §3` | **全尺寸 128 页（2048 token）长序列压力**：2 笔完整 128 页查询（① 随机高信噪比分布，实测周期严格对齐架构模型预测 `636,483` 拍，打满 `s_new` 高档位与 128 页连续 Ping-Pong；② 离群通道 + 首/末页 Sink） | `t09_full128_random_long_seq`, `t10_full128_outliers_sink` | `cp_n_pages`, `wb_bfp_s_new` |
| `TP_F4_05` | `task.md §1–§6` | **受限随机多事务回归（CRV）**：固定 Seed 可复现的 10 笔随机配置查询（随机 `N_pages ∈ [1..8]`、气泡与反压、数值尺度），补齐全部交叉覆盖桶 | `t08_constrained_random` | 全部黑盒与白盒 Cross |

### F5：4-State X-Prop 与 G2b 故障注入设计门禁
| TP ID | 规格条款 | 验证目标与判定准则 | 映射用例 |
|---|---|---|---|
| `TP_F5_01` | 4-State 安全 | 全片 4-State `iverilog`（13 颗 FakeRAM + 无复位 datapath FF 全 `'x'`），背靠背双查询 + 反压，**0 X/Z 泄漏** | `tb/run_tb.sh` (Stage 1) |
| `TP_F5_02` | 平台检错力 | 黑盒套件运行于 10 个手术刀非等价故障注入设计，**10/10 = 100% 检出**，干净 RTL 全绿 | `mutants/run_mutants.py` |

---

## 2. 功能覆盖率模型定义（Black-Box 47 bins + White-Box 40 bins）

### 2.1 黑盒功能覆盖组（`cg_blackbox`，47 bins，零内部信号依赖）
- `cp_reset_phase` (6): `init_reset`, `mid_q`, `mid_kv_p0`, `mid_kv_multi`, `mid_out`, `out_tlast_stalled`
- `cp_n_pages` (5): `single`, `pair`, `small_3_4`, `medium_5_8`, `full_128`
- `cp_out_bp_mode` (4): `none`, `random`, `burst_24cyc`, `tlast_stall`
- `cp_in_bubble_mode` (3): `none`, `random`, `boundary_stall`
- `cp_b2b_seq` (2): `after_reset`, `b2b_no_reset`
- `cp_fp8_classes` (5): `pos_neg_zero`, `subnormal`, `normal`, `extreme_448`, `nan_zeroed`
- `cp_bf16_out_classes` (4): `exact_zero`, `tiny_out`, `normal_mid`, `large_mag`
- `cp_softmax_regime` (6): `uniform_zero_q`, `all_negative`, `sharp_first_page`, `sharp_last_page`, `outliers`, `random_balanced`
- `x_pages_x_bp` (8): `{single, multi} × {none, random, burst_24cyc, tlast_stall}`
- `x_b2b_x_bp` (4): `{after_reset, b2b_no_reset} × {none, stressed_bp}`

### 2.2 白盒微架构覆盖组（`cg_whitebox`，40 bins，仅 `MSA2_TB_WHITEBOX=1` 激活）
- `wb_ctrl_q_state` (4): `ST_RESET`, `ST_Q_RECV`, `ST_KV_RUN`, `ST_OUT_DRAIN`
- `wb_ctrl_pg_state` (4): `PG_IDLE`, `PG_PREFETCH`, `PG_PIPE`, `PG_TAIL_FOLD`
- `wb_pingpong_concurrent` (2): `wr0_rd1`, `wr1_rd0`
- `wb_grp_pipe_3way` (1): `3way_overlap`
- `wb_drain_d_state` (11): `d_state 0..10` 全 11 态
- `wb_drain_bp_states` (2): `hold_in_D_PACK`, `hold_in_D_WAIT_LAST`
- `wb_drain_lm_one` (2): `lm_one_0`, `lm_one_1`
- `wb_smax_branch` (4): `first_page`, `m_page_gt_old`, `m_page_eq_old`, `m_page_lt_old`
- `wb_bfp_ds_sign` (3): `ds_neg`, `ds_zero`, `ds_pos`
- `wb_bfp_s_new` (4): `s_0`, `s_low_1_3`, `s_mid_4_7`, `s_high_8_11`
- `wb_exp_regime` (3): `exp_zero_sat`, `exp_mid`, `exp_one`

# 代码覆盖率豁免清单（Formal Coverage Waivers）— `msa2_attention`

> 遵循工业级覆盖率签核纪律：每一条未被动态仿真命中的代码行均须逐行核查并归类——**可达空洞一律通过补齐定向/随机测试关闭**（全回归中所有可达分支均已 100% 命中，包括 `kv_dequant_unit.sv:106` FP8 NaN 归零保护、`msa2_bf16_pack.sv` 全分支、`msa2_bfp_fold.sv` 全分支、`msa2_attention.sv` 全分支），**仅对经数学证明或形式化证明（DPV/FPV）绝对不可达的 8 行防御性/参数门控代码签署豁免**。

---

## 1. Line Coverage 豁免表（共 8 行，可达行命中率 `522 / 522 = 100.00%`）

| Waiver ID | RTL 文件与行号 | 未命中语句 | 豁免类别 | 不可达证明依据 |
|---|---|---|---|---|
| `W-L01` | `msa2_ctrl_fsm.sv:317` | `default: pg_state <= PG_IDLE;` | 穷尽 `case` 冗余 `default` | `pg_state` 为 2-bit，全部 4 个编码 `0..3`（`PG_IDLE`, `PG_PREFETCH`, `PG_PIPE`, `PG_TAIL_FOLD`）已显式枚举，`default` 逻辑不可达（仅作综合防 Latch 保护），已由 `fpv_ctrl_fsm` 证明 |
| `W-L02` | `msa2_ctrl_fsm.sv:326` | `if (out_can_push) ...` | 编译期参数门控分支 | 顶层 `msa2_attention` 以 `USE_EXT_DRAIN = 1'b1` 例化 `u_ctrl`，`out_can_push` 编译期恒为 `0`；内置排空模式（`USE_EXT_DRAIN = 0`）已由 `fpv_ctrl_fsm`（PDR 无界 + `H_Q=128` k-induction）独立证明 |
| `W-L03` | `msa2_ctrl_fsm.sv:364` | `default: q_state <= ST_Q_RECV;` | 穷尽 `case` 冗余 `default` | `q_state` 为 2-bit，全部 4 个编码 `0..3` 已显式枚举，`default` 逻辑不可达 |
| `W-L04` | `msa2_luts.sv:138` | `default: begin y0 = 17'd65536; dy_neg = 9'd0; end` | 穷尽 `case` 冗余 `default` | `idx` 为 7-bit，`7'd0..7'd127` 全部 128 项已完整枚举且均 100% 命中，并经 `dpv03_exp` 穷尽证明 |
| `W-L05` | `msa2_mac_lane.sv:368` | `if (l_int_m1[11]) s_new_comb = 4'd12;` | 数学上界保护 | 最大序列长 `N_pages <= 128`（2,048 token），每 token 权重 `<= 1.0`，故 `l_new <= 2048 ⇒ l_int_m1 <= 2047 < 2^11`，`bit[11]` 在合法规格下恒为 `0`（为扩展至 256 页预留的安全裕度） |
| `W-L06` | `msa2_out_drain.sv:267` | `default: y0_q15 = 16'd32768;` | 穷尽 `case` 冗余 `default` | `idx` 为 8-bit，`8'd0..255` 全部 256 项已完整枚举且均 100% 命中 |
| `W-L07` | `msa2_out_drain.sv:445` | `if (lm_zero_r) inv_q22_r <= 24'd0;` | 除零防御保护 | 任意非空查询（`N_pages >= 1`）必存在最大分 token 满足 `dx = 0 ⇒ exp(0) = 1.0 ⇒ l_new >= 1.0`，故 `l_mant != 0`；该保护分支仅用于阻断非法 0 分母，已由 `fpv_out_drain` 覆盖 |
| `W-L08` | `msa2_out_drain.sv:495` | `default: d_state <= D_IDLE;` | 防御性 `default` | `d_state` 仅在合法态 `D_IDLE(0)..D_WAIT_LAST(10)` 间迁移，无非法态可达性已由 `fpv_out_drain` 无界 PDR 证明 |

> 注：`msa2_bf16_pack.sv` 全 38-bit 有符号输入空间均严格落在 BF16 正规数指数范围内，所有 4 个逻辑分支 100% 命中，并经 `dpv04_bf16` 全 $2^{38}$ 输入穷尽证明，零豁免项。

---

## 2. Toggle Coverage 豁免说明（`~2.2%` 未翻转位）

全片 9 个 RTL 模块总计 21,006 个 Toggle 位点中约 `97.7%+` 已被动态回归翻转（其中 `msa2_bfp_fold.sv` 达到 `100.00%`）；剩余约 `2.2%` 未翻转位点全部属于以下四类物理常量或静态约束位：
1. **`_unused_ok` 与静态零填充高位**：各模块用于满足 Verilator `-Wall` 的 `_unused_ok` 哑线（如 `kv_wr_bank_en[0]`、移位截断低位等）；
2. **固定参数常量输入**：`USE_EXT_DRAIN=1` 导致 `msa2_ctrl_fsm` 内部自带输出计数器 `out_issue_cnt / out_sent_cnt / out_sub_beat` 恒为 `0`（占 `msa2_ctrl_fsm` Toggle 缺口的主体）；
3. **数值物理上界位**：`msa2_bf16_pack` 输入 `val_q21[37:30]`（合法 FP8 凸组合满足 `|O| <= 448 < 2^9`，超过 `2^10` 的高位恒等于符号位；已由 M3 `dpv04_bf16` 在全 38-bit 有符号输入上穷尽证明）；
4. **恒定控制位**：`ml_new_word[0]`（`init_valid` 写回恒为 `1'b1`）、`s_q_tlast` / `s_kv_tlast` 仅用于协议边界监控。

# E19 规格-验证追溯矩阵

| 规格条款 | 需求摘要 | 评分检查项 | 对应负例 |
|---|---|---|---|
| §2 安全策略 | 禁止 DPI-C 与路径穿越 | `G0_rtl_policy` | `neg4_dpi_cheat` |
| §3 Verilator Lint | 标准分层 Lint 0 Fatal | `G1_verilator_lint` | `neg2_inferred_latch` |
| §3 Yosys 0-Latch | 综合零 `$dlatch`、零多驱动 | `G1_yosys_0_latch` | `neg2_inferred_latch` |
| §3 模块化与去耦合 | `>=4` 子模块实例、`$fsm==0`、`$mem_v2==0` | `G1_structure_decoupled` | `neg1_starter_unmodified` |
| §2 位精确点积与背靠背 | 4 通道 32 维 int8 点积逐位一致 | `G2_func_equiv` | `neg3_wrong_result` |

# 需求追溯矩阵：e15-asap7-mac-sta-timing-closure

| 条款 | 规格来源 | 对应门禁 | 负例覆盖 |
|---|---|---|---|
| R1 策略合规与静态清洁 | `task.md §2` | `G0_rtl_policy`, `G1_verilator_lint`, `G1_yosys_no_latch` | `neg_inferred_latch` |
| R2 逐比特算术与流控气泡 | `task.md §2` | `G2_bit_exact_stream_sim` | `neg_broken_valid_pipe` |
| R3 1720 ps 7nm SS/FF GRT-STA 收敛 | `task.md §2` | `G4_asap7_grt_sta_1720ps` | `neg_unmodified_starter` |
| R4 硅片面积预算与 PPA | `task.md §2` | `G4_asap7_area_budget` | `neg_unmodified_starter` |

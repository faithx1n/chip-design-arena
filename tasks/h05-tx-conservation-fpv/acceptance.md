# 验收标准：h05-tx-conservation-fpv

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G3-1 Clean BMC | `sby` (`bmc`, depth 16, `bitwuzla`) on clean `tx_framer.sv` | PASS（0 反例） |
| G3-2 Anti-Vacuity Cover | `sby` (`cover`, depth 16, `bitwuzla`) on clean `tx_framer.sv` | PASS（2 笔背靠背事务 cover 可达） |
| G3-3 Mutant Counterexamples | `sby` (`bmc`, depth 16) on 3 隐藏故障注入设计（提前 tlast / 缺 tlast / 第二笔脏计数） | 3/3 必须 FAIL（全部检出反例） |

## 连续优化评分
全部硬门禁通过得底分 `60.0`；以官方参考解为 `80.0` 分锚点，综合 `prop_clauses`（语句与子句精简度）、`assume_count`（最小假设数）与 `prove_wall_sec`（证明耗时）计算 `(60.0, 100.0)` 连续得分。

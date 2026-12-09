# 验收标准：h02-sincos-exp-dpv

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G3-1 Clean Exhaustive BMC | `sby` (`mode bmc, depth 1` + `smtbmc bitwuzla`) on clean `exp_lut_unit.sv` | PASS（0 反例，纯组合全空间穷尽等价于无界证明） |
| G3-2 Anti-Vacuity Cover | `sby` (`mode cover, depth 1` + `smtbmc bitwuzla`) on clean `exp_lut_unit.sv` | PASS（cover 全部可达） |
| G3-3 Mutant Counterexamples | `sby` (`mode bmc, depth 1`) on 3 隐藏故障注入设计（零点错/单调性毛刺/无符号下溢回绕） | 3/3 必须 FAIL（全部检出反例） |

## 连续优化评分
全部硬门禁通过得底分 `60.0`；以官方参考解为 `80.0` 分锚点，综合 `prop_clauses`（语句与布尔子句精简度）与 `prove_wall_sec`（证明收敛耗时）计算 `(60.0, 100.0)` 连续得分。

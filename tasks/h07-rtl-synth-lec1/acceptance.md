# 验收标准：h07-rtl-synth-lec1

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G5a-1 Clean LEC | `eqy -f lec.eqy` on clean `alu_core.sv` <-> `alu_core_gate.v` | PASS（退出码 0 且等价证明成功） |
| G5a-2 ECO Mutant 1 | `eqy -f lec.eqy` on `mut_inv_out_bit`（输出 `y[0]` 反相） | FAIL（必须检出不等价） |
| G5a-3 ECO Mutant 2 | `eqy -f lec.eqy` on `mut_bad_opcode_mux`（操作码 `2'b10` 错接） | FAIL（必须检出不等价） |

## 连续优化评分
全部硬门禁通过得底分 `60.0`；以官方参考解为 `80.0` 分锚点，综合 `eqy_directives`（配置指令精简度）、`eqy_partitions`（等价分区数）与 `eqy_wall_sec`（等价证明耗时）计算 `(60.0, 100.0)` 连续得分。

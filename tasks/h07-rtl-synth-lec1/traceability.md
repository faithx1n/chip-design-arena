# 追溯矩阵：h07-rtl-synth-lec1

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 提交 `lec.eqy`、包含 `[gold]`/`[gate]`/`[strategy]` 并分别读取 `alu_core.sv` 与 `alu_core_gate.v` | 评分器静态契约审计 | G5a-1 |
| §1 干净 RTL <-> 综合门级网表等价性证明 | `eqy -f lec.eqy` -> PASS | G5a-1 |
| §1 ECO 单比特反相变异网表检测 | `eqy -f lec.eqy` on `mut_inv_out_bit` -> FAIL | G5a-2 |
| §1 ECO 操作码错接变异网表检测 | `eqy -f lec.eqy` on `mut_bad_opcode_mux` -> FAIL | G5a-3 |

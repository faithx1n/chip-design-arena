# 双向追溯矩阵：H16

| 规格条款 | 检查项 | 验证阶段 |
|---|---|---|
| §1 双参数静态签核与默认 `PROC_CYC = 8` 同步 | `G1-1_lint_yosys`, `G1-2_default_proc_cyc_8` | G1 |
| §1 顶层生效路径无界证明与背靠背 `cover` | `G3-1_sub_prove`, `G3-2_sub_cover` | G3 |
| §1 跨模块 `H_Q` 参数化与反压正确性（`H_Q=2, 4`） | `G3-3_golden_hq2`, `G3-4_golden_hq4` | G3 |
| §1 捕获被死分支掩盖的 `starter/ext_out_unit.sv` 反压 Bug | `G3-5_kill_starter_ext_bug` | G3 |

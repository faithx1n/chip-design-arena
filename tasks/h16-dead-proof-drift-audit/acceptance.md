# 验收标准：H16 验证范围漂移（Dead-Branch Proof）与参数断层审计修复

## 硬门禁（G1 + G3）

1. **G1-1 双参数静签**：`top_subsys` 在 `H_Q = 8` 与非默认 `H_Q = 4` 下均通过 Verilator `-Wall` 与 Yosys 0 Latch 检查。
2. **G1-2 默认参数同步**：以默认参数（无覆写）实例化 `ctrl_core`，实测 `ST_PROC` 精确为 `8` 拍（拦截旧默认 `4` 拍漂移）。
3. **G3-1 提交顶层 FPV 通过**：提交的 `fpv_top_subsys.sv` 在提交的 `top_subsys`（`H_Q = 2`）上 `abc pdr` `prove` PASS 且 `smtbmc` `cover` PASS。
4. **G3-2 隐藏黄金双参数 FPV**：隐藏黄金检查器在提交的 `top_subsys` 上对 **`H_Q = 2` 与 `H_Q = 4`** 两组非默认头数均无界证明 PASS（拦截硬编码与反压缺陷）。
5. **G3-3 检出原始生效路径 Bug**：将 `starter/ext_out_unit.sv`（含反压缺陷）换入后，提交的 `fpv_top_subsys.sv` 必须触发 `bmc FAIL`（自证覆盖的是真正生效路径而非死分支）。

## 连续优化评分
全部硬门禁通过得底分 `60.0`；以官方参考解为 `80.0` 分锚点，综合 `yosys_cells`（顶层综合门与触发器总数）、`prop_clauses`（黑盒 FPV 语句与子句精简度）与 `prove_wall_sec`（PDR 无界证明耗时）计算 `(60.0, 100.0)` 连续得分。

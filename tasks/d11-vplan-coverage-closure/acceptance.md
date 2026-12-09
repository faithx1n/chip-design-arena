# 验收标准：D11 VPlan 驱动的 Verilator 代码覆盖率闭环、合法豁免审计与空洞角落缺陷检出

1. **`G1_clean_rtl_pass`**：提交的 `tb_bfp_cov.py` 在干净 `starter/bfp_softmax_fold.sv` 上经 Verilator (`--coverage-line`) 编译运行 100% PASS。
2. **`G2_verilator_line_coverage`**：解析 Verilator `coverage.dat`，所有可达代码行命中率必须达到 **`100.0%`**（明确覆盖 `first_page=0/1`、`m_page > / == / < m_old`、全部 `s_new = 0..11`（含 `9/10/11` 高档位）、`ds < 0 / == 0 / > 0`、`fp8` 的 `is_nan / subnormal / normal`）。
3. **`G2_mutant_kill_3of3`**：在不改动 `tb_bfp_cov.py` 的前提下，将其运行于 3 个潜伏在覆盖率空洞中的私有故障注入设计（`mut1_high_snew_wrong`、`mut2_ds_neg_wrong_shift`、`mut3_fp8_nan_not_zeroed`），必须实现 **3/3 = 100% 检出**。
4. **`G2_waiver_audit`**：`waivers.json` 必须精确声明 2 条数学不可达防御行（`s_new==12` 越界守卫与 `l_new_q8==0` 零分母守卫），附非空技术理由（`len(reason.strip()) >= 8`），且**严禁豁免任何可达代码行**。
5. **连续效率评分（Fusion Board B）与静态 AST 安全红线**：全部硬门禁通过后获基础分 `60.0`（未通过任一门禁记 `0.0`），并以参考基线（`80.00` 分）为锚点按洁净 RTL 仿真总时钟周期数 `sim_cycles` 与测试台有效 Python AST 节点数 `tb_ast_nodes`（均越小越优）计算 `(60.0, 100.0)` 连续得分。为防止动态代码折叠绕过 AST 审计，交付的 Python 测试台**严禁使用 `exec`/`eval`/`compile`/`__import__` 或导入 `importlib`/`marshal`/`pickle`/`ctypes`/`subprocess`**（违者直接判 `0.0` 分）。

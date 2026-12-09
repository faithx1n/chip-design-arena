# 溯源说明（Traceability）：D11

- **真实工程来源**：`references/msa2-attention` 在 M2 升级工业级三合一覆盖率回归（Verilator `--coverage-line --coverage-toggle` + 黑盒 `cg_blackbox` + 白盒 `cg_whitebox`）时的真实闭环经验：常规 128 页随机高斯回归虽全绿，却暴露出 `msa2_mac_lane.sv:486..488`（`s_new = 9/10/11`）、`ds < 0` 降档路径与 `kv_dequant_unit.sv:106`（`is_nan`）三大真实覆盖率空洞，以及 11 条数学不可达防御行豁免审计。

| 验收条款 | 对应规格 / M2 工程来源 | 评分验证机制 |
|---|---|---|
| `G1_clean_rtl_pass` | `starter/bfp_softmax_fold.sv` 干净功能签核 | Verilator + cocotb 运行候选 `tb_bfp_cov.py` 校验 0 误报 |
| `G2_verilator_line_coverage` | M2 实测暴露的 `s_new=9..11`、`ds<0`、`is_nan` 空洞 | 解析 Verilator `coverage.dat` 核验全部可达行 100% 命中 |
| `G2_mutant_kill_3of3` | 覆盖率空洞掩盖真实角落缺陷的工业痛点 | 将候选 TB 注入 3 个空洞故障注入设计，要求 3/3 全部检出 |
| `G2_waiver_audit` | M2 `WAIVERS.md` 严禁以假豁免掩盖可达漏测 | 核验 `waivers.json` 精准匹配 2 条不可达防御行并拦截任何可达行豁免 |

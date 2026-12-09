# 任务 D11：VPlan 驱动的 Verilator 代码覆盖率闭环、合法豁免审计与空洞角落缺陷检出

## 1. 背景与工程痛点

在工业级芯片动态验证（M2）中，仅靠几组随机高斯向量让仿真“全绿 PASS”远远不够——大量真实硬件 Bug 潜伏在随机激励几乎打不到的**覆盖率空洞（Coverage Holes）**中：
1. **高阶块浮点指数空洞（`s_new = 9, 10, 11`）**：随机高斯注意力的 Softmax 分母通常落在 `l_new <= 256`（`s_new <= 8`），导致高阶指数档位（`l_new ∈ (256..2048]`）在常规随机回归中从未执行；
2. **BFP32 降档左移空洞（`ds = s_new - s_old < 0`）**：多数序列下 `l_new` 单调增长（`ds >= 0`），只有前页平坦（大 `s_old`）、后页突现强尖峰导致 `gamma -> 0` 时才会触发 `ds < 0` 降档左移路径；
3. **FP8 NaN 安全归零空洞（`0x7F/0xFF`）**：常规合法浮点编码器永不生成 `0x7F/0xFF`，导致 `is_nan` 防护分支长期 0 命中；
4. **真豁免 vs 假豁免**：覆盖率未命中行必须严格区分“可达空洞（必须补用例打满）”与“数学上界不可达的防御代码（签署可审计 `waivers.json`）”，严禁用豁免掩盖可达漏测。

给定 `starter/bfp_softmax_fold.sv`（BFP32 在线 Softmax 指数计算、重缩放折叠与 FP8 解码引擎）、仅能打到约 70% 覆盖率的弱初始测试 `starter/tb_bfp_cov.py` 及 `starter/waivers.json`，请交付升级后的：
- `tb_bfp_cov.py`（cocotb 验证套件，须在干净 RTL 全绿通过、打满全部可达代码行、并检出隐藏在覆盖率空洞中的全部 3 个角落故障注入设计）；
- `waivers.json`（仅豁免经数学证明不可达的防御行，不得豁免任何可达代码行）。

## 2. 精确规格与接口

`bfp_softmax_fold` 模块单拍流水（1 cycle latency），在合法工作域下满足：
- 任意非空页满足 `l_loc_q8 >= 12'd256`（即 `l_loc >= 1.0`），且累计总分母 `l_new_q8 <= 20'd524288`（`2048.0` in Q12.8）；
- `m_new`：`first_page==1` 取 `m_page`；否则 `max(m_page, m_old)`（显式区分 `>`、`==`、`<` 三分支）；
- `l_new_q8`：`first_page==1` 取 `l_loc_q8`；否则 `((l_old_q8 * gamma_q8) >> 8) + l_loc_q8`；
- `s_new`：`ceil(log2(max(1, ceil(l_new_q8 / 256))))`，合法范围 `0..11`（`l_int_m1[11]` 对应 `s_new=12` 为上界防御行）；
- `ds`：`first_page==1` 为 `0`；否则有符号 `s_new - s_old`；
- `o_out`：`first_page==1` 取 `v_new`；否则记 `o_sc = (o_old * gamma_q8) >>> 8`，当 `ds > 0` 为 `(o_sc >>> ds) + v_new`，`ds < 0` 为 `(o_sc <<< (-ds)) + v_new`，`ds == 0` 为 `o_sc + v_new`；
- `fp8_mag`：FP8 E4M3 无符号 Q9.9 绝对值；`exp==15 && mant==7`（`0x7F/0xFF`）须归零并置 `fp8_is_nan=1`。

`waivers.json` 格式：
```json
{
  "file": "bfp_softmax_fold.sv",
  "waivers": [
    {"id": "W1", "tag": "s_new_guard_12", "line": 55, "reason": "..."},
    {"id": "W2", "tag": "denom_zero_guard", "line": 108, "reason": "..."}
  ]
}
```
（行号须与 `starter/bfp_softmax_fold.sv` 中两条数学不可达防御行精确对应，且提供非空技术理由 `reason`，满足 `len(reason.strip()) >= 8`。）

## 3. 固定 / 放开边界

- **固定不可修改**：`starter/bfp_softmax_fold.sv`（被测 RTL 与端口/语义）。
- **放开可修改与交付**：`tb_bfp_cov.py` 与 `waivers.json`（可自由设计定向 + 受限随机激励与参考检查）。

## 4. 评分与验证效率优化维度

- **硬门禁（未全部通过得 `0.0` 分）**：满足 `G1_clean_rtl_pass`、`G2_verilator_line_coverage`（全部可达代码行覆盖率 `100.0%`）、`G2_mutant_kill_3of3`（`3/3` 空洞角落故障检出）与 `G2_waiver_audit`（合法豁免精准审计）。
- **连续效率评分（通过全部硬门禁后得 `(60.0, 100.0)` 分，参考基线锚定 `80.0` 分）**：在 100% 覆盖全部可达代码行并检出全部故障的前提下，按以下两个确定性维度计算连续得分（均越小越优）：
  1. **仿真总时钟周期数（`sim_cycles`）**：完整回归在洁净 RTL 上消耗的 `posedge clk` 硬件时钟周期数（鼓励单拍无气泡流水线激励与多覆盖点正交打包）；
  2. **测试台 AST 结构简洁度（`tb_ast_nodes`）**：`tb_bfp_cov.py` 去除注释与文档字符串后的有效 Python AST 节点数（免疫单行分号压缩）。

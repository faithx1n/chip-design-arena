# 评测方法学

## 1. 核心目标

Chip Design Arena 面向数字芯片工程全流程，遵循两条基本原则：**先通过双向追溯与形式化校验保证试卷公平无歧义，再通过跨赛道硬门禁与无饱和多维优化加权拉开真实工程能力梯度**。

---

## 2. 三个质量支柱

| 维度 | 核心问题 | 保障手段 |
|---|---|---|
| **有效性（Validity）** | 是否真实衡量目标硬件工程能力 | 固定顶层接口、放开微架构与物理实现自由度 + 7 大工业赛道覆盖 |
| **公平性（Fairness）** | 规格是否写全了评分器检查的一切 | 双向追溯矩阵 `traceability.md` + 静态审计 `audit_tasks.py --strict` + 透明契约 |
| **严格性（Rigor）** | 能否放行合法方案并拦截缺陷与作弊 | 多类对抗负例、故障注入测试、有界响应窗口与物理隔离盲测集 |

- **功能/事务级边界**：固定模块名、端口协议、量化与误差预算；放开流水深度、并行度、查表压缩、缓存/仲裁与物理布局策略。
- **零主观判分**：全部赛道由确定性 Oracle、变异测试或签核级开源 EDA 工具自动裁决，不引入 LLM 主观打分。

---

## 3. 硬门禁与抗饱和融合评分（Fusion Board B）

### 3.1 硬门禁一票否决（G0–G5）
每道题声明所属硬门禁子集（`G0` 安全策略/建模相关性、`G1` 分层 Lint 与 0-Latch 综合、`G2/G2b` 功能与故障注入/覆盖率、`G3` 形式化 DPV/FPV 防空证、`G4` 多工艺 STA/布线/DRC、`G5` LEC 与 4-State GLS）。**任一硬门禁未通过，单题严格记 `0.0` 分**。

### 3.2 参考解锚定无饱和单题得分
- **纯确定性题（22 题）**：全部硬门禁通过即得满分 `100.0`。
- **多维优化题（51 题）**：覆盖面积、$f_{\max}$、功耗、延迟/吞吐、绕线线长、门数/备用单元、形式化子句复杂度与 CDV 仿真周期等维度。通过硬门禁获底分 `60.0`，以官方第一性原理 SOTA 参考解锚定 **`80.0`** 分，按双曲渐近曲线无封顶映射至 `(60.0, 100.0)`：
  $$S_i = 60.0 + 40.0 \times \frac{R^\alpha}{R^\alpha + 1}, \quad \alpha = 2.0$$
  其中 $R > 0$ 为相对参考解的综合改进比（与参考解持平 $R = 1 \Rightarrow S_i = 80.0$）。

### 3.3 难度加权融合总榜（`ArenaScore`）
按实证难度分为 `easy`（权重 `1.0`）、`medium`（权重 `2.0`）、`hard`（权重 `3.0`），目标比例 `20% : 50% : 30%`，聚合唯一主榜得分：
$$\text{ArenaScore} = \frac{\sum_{i=1}^{N} w_i \cdot S_i}{\sum_{i=1}^{N} w_i} \in [0, 100]$$
API 成本与墙钟耗时独立输出为工程性价比帕累托报告，不混入能力总分。

---

## 4. 防污染切分与沙箱隔离

- **双仓物理隔离**：公开仓仅存 36 道公开题面（含 7 道开箱即跑 Demo）与开源参考核；私有仓保存所有私有评分器、保留集、参考/负例以及 37 道全隐藏盲测题（公开仓零文件、零历史记录）。
- **断网容器执行**：通过 `harness/export_harbor.py` 导出标准 Harbor 任务包，Agent 在 `--network none` 沙箱内仅见公开规格与 `starter/`；评测结束由独立 Verifier 阶段执行 Fail-Closed 打分。

---

## 5. 参考文献

1. ChipAgents, *The Current Open RTL Benchmarks Are Finished*, 2026. https://chipagents.ai/research/open-rtl-benchmarks
2. ChipAgents & NVIDIA, *Build-A-Chip-Bench: From Workload Specification to GDS*, 2026. https://www.chipagents.ai/research/build-a-chip-bench

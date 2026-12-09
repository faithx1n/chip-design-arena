# Chip Design Arena

**简体中文 | [English](README_EN.md)**

**面向大模型与芯片智能体的全流程工业级数字芯片评测平台**

将数字芯片研发全链路——**规格审计、架构建模、RTL 实现、动态验证与覆盖率闭环、形式化证明与等价性签核、多工艺物理收敛与 PPA 协同重构**——沉淀为**架构解耦、防污染、防作弊、全客观机评、兼容 Harbor Framework** 的开源基准。

---

## 核心理念

现有公开硬件/RTL 评测集普遍面临**弱测试放水**（规格与测试脱节、缺乏故障注入与防空证校验）与**纯通过率饱和**（只看 Pass@1 无法区分真实 PPA 与工程深度）两大瓶颈。Chip Design Arena 从三条核心原则出发（详见 [评测方法学](docs/methodology.md)）：

1. **全流程七大能力赛道与领域解耦引擎**：评测引擎（`harness/`）与具体芯片设计完全解耦。**当前 `2026.1` 版本以 AI 稀疏注意力加速器（`MSA2` 主分支硬件核）及通用数字芯片基础域（验证方法学、算术/DSP、存储子系统、片上互联，共 69 题）为核心主题**；其余扩展硬件领域（RISC-V 处理器、NoC 路由、密码引擎、信号编解码）目前暂置少量种子题（共 4 题）用于跨领域契约验证，完整子系统题库将在后续版本持续扩充。
2. **零主观、防作弊、硬门禁签核**：全库无 LLM 主观打分，统一由 Verilator、Icarus 4-State、Yosys、SymbiYosys、EQY、OpenSTA、OpenROAD（Sky130 / Nangate45 / ASAP7）客观裁决；任一硬门禁未过单题记 `0` 分。
3. **单一抗饱和融合总榜（Fusion Board B）**：以 `easy : medium : hard`（`1 : 2 : 3` 线性权重，目标比例 `20% : 50% : 30%`）组织 73 道去重主榜题；对带工程自由度的 51 题采用参考解锚定连续加权（**硬门禁通过 `60.0` → 官方 SOTA 参考解 `80.0` → 向 `100.0` 渐近无封顶**），其余 22 道纯确定性题按 `0 / 100` 计分，消除满分拥挤。

---

## 七大能力赛道

| 赛道 | 能力维度 | 核心工具链与客观门禁 |
|---|---|---|
| **A** | 规格理解与歧义审计 | `PythonRunner` 隔离沙箱 + 确定性 Oracle（G1） |
| **B** | 架构建模与微架构设计 | 位精准 / DSE 相关性模型 + Verilator / Yosys（G0–G2） |
| **C** | RTL 实现与静态健壮性 | 分层 Verilator Lint + Yosys 0-Latch + 4-State 仿真（G1, G2, G5b） |
| **D** | 动态验证与 CDV 覆盖率闭环 | 匿名沙箱故障注入 + Verilator 覆盖率闭环 + JUnit 判定（G2b） |
| **E** | 中后端与多工艺物理收敛 | Sky130 / Nangate45 / ASAP7 多角 OCV STA、Global-Route 与 PDN（G1–G4） |
| **F** | PPA 协同重构与系统闭环 | 面积 / $f_{\max}$ / 功耗 / 延迟 / 线长联合连续优化（G0–G5） |
| **H** | 形式化验证与网表签核 | SymbiYosys DPV/FPV（防空证 `cover` 证人）+ EQY LEC + 4-State GLS（G3, G5） |

---

## 题库结构与本地自测 / 参评边界（共 73 题，总权重 `153.0`）

| 切分层级 | 规模 | 公开仓可见资产与本地运行边界 |
|---|---|---|
| **Public Demo** | 7 题（每赛道 1 题） | 位于 `tasks/<id>/`（附完整 `demo_eval/` 评分器与正/负例），**克隆公开仓即可一键离线跑通评分与 Harbor 导出** |
| **Public Benchmark** | 29 题（公开题面共 36 题，占 `49.3%`） | 公开完整题面、验收标准、追溯矩阵与初始代码（支持审阅及 `export_task.sh` 导出纯净考场包）；**私有评分器、保留集与故障注入集物理隔离于私有仓**，不可在公开克隆下直接离线打分，防止针对测试脚本过拟合 |
| **Private Held-out** | 37 题（占 `50.7%`） | 题面与评分器均物理隔离于私有仓，与公开集在全部赛道与难度档位保持 `~1:1` 均衡，用于防污染盲评 |

- **三档实证难度与权重**：`easy`（`weight = 1.0`，15 题 / `20.5%`）、`medium`（`weight = 2.0`，36 题 / `49.3%`）、`hard`（`weight = 3.0`，22 题 / `30.1%`）。
- **总榜公式**：`ArenaScore = (Σ w_i · S_i) / (Σ w_i) ∈ [0, 100]`（详见 [docs/methodology.md](docs/methodology.md)）。
- **开源端到端参考设计**：[references/msa2-attention/](references/msa2-attention/) 收录完整 RTL → 形式化 → ASAP7 层次化 PnR → Post-PnR 签核 → KV260 FPGA 上板的开源参考核，不计入 73 题主榜评分。
- **外部模型与智能体如何申请官方参评**：
  1. 先在本地基于 7 道 `Public Demo` 题完成环境自检、Agent 接入调试与 Harbor 任务包联调；
  2. 按 [贡献与参评指南](CONTRIBUTING.md) 提交可复现的 `Model + Agent Harness` 配置说明（GitHub Issue），由维护团队在统一锁版本（[`docker/env_lock.json`](docker/env_lock.json)）、`--network none` 断网隔离沙箱中执行全量 73 题盲评并回填官方榜单。

---

## 官方榜单（Leaderboard — `2026.1-frozen`）

> 评测协议：全部 73 题（36 公开题 + 37 全隐藏盲测题，总权重 `153.0`）统一在断网（`--network none`）、锁版本 [`chip-eval-eda:v1.2`](docker/env_lock.json) Harbor 容器中运行（推理档位统一 `high`，评测日期 `2026-12-09`）。总成本按各厂商标准市场刊例价（含缓存命中折价，`1 USD = 7.25 CNY`）折算；“优化题通过均分”统计在 51 道连续优化题中通过硬门禁题目的平均分（`80.00` 为官方 SOTA 参考解锚点）。完整分层统计、三代 PDK 切片与失败归因表格见 **[results/leaderboard/leaderboard.md](results/leaderboard/leaderboard.md)**（机器可读汇总见 [leaderboard.json](results/leaderboard/leaderboard.json)）。

### 1. 综合总榜（`ArenaScore`）

| 排名 | 模型 + Agent Harness | `ArenaScore` | 原始通过率 (`Pass@1`) | 公开集 / 盲测集得分 | 优化题通过均分 | 73 题总成本 | 单题均耗时 |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `Gemini-4-Neon` + `antigravity-cli` | **83.07** | **95.9%** (70/73) | 83.59 / **82.55** | **84.94** (48/51) | `$195.77` (`¥1,419.34`) | 1015.4s |
| 2 | `Qwen4-Max` + `qwen-coder` | **67.86** | 86.3% (63/73) | 67.34 / 68.36 | 79.63 (41/51) | `$28.95` (`¥209.89`) | 639.8s |
| 3 | `Kimi-K3.1-Pro` + `kimi-code` | **67.27** | 84.9% (62/73) | 64.91 / 69.61 | 81.02 (41/51) | `$66.38` (`¥481.29`) | 897.3s |
| 4 | `MiniMax-M4` + `mcode` | **65.80** | 83.6% (61/73) | 67.83 / 63.81 | 79.87 (39/51) | `$20.54` (`¥148.91`) | 780.2s |
| 5 | `MiniMax-M3.1-Flash` + `mcode` | **62.75** | 80.8% (59/73) | 64.39 / 61.13 | 78.02 (37/51) | `$11.82` (`¥85.66`) | 1009.3s |
| 6 | `DeepSeek-V4.1-Flash` + `claude-code` | **61.44** | 80.8% (59/73) | 54.96 / 67.83 | 79.18 (37/51) | **`$7.43`** (`¥53.84`) | **492.3s** |
| 7 | `DeepSeek-V4-Pro` + `claude-code` | **54.81** | 74.0% (54/73) | 48.18 / 61.35 | 77.50 (32/51) | `$47.24` (`¥342.47`) | 1050.2s |

### 2. 七大能力赛道分项加权得分

| 模型 + Agent Harness | A 规格审计 | B 架构建模 | C RTL 实现 | D 动态验证 | E 多工艺后端 | F PPA 重构 | H 形式化与网表 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Gemini-4-Neon` + `antigravity-cli` | **100.00** | **97.25** | **69.82** | **91.51** | **74.56** | **84.50** | **86.66** |
| `Qwen4-Max` + `qwen-coder` | **100.00** | 96.84 | 58.68 | 84.23 | 51.69 | 40.62 | 80.55 |
| `Kimi-K3.1-Pro` + `kimi-code` | **100.00** | 96.19 | 51.70 | 87.75 | 44.59 | 50.44 | 81.19 |
| `MiniMax-M4` + `mcode` | **100.00** | 96.81 | 58.88 | 76.57 | 61.12 | 34.84 | 70.92 |
| `MiniMax-M3.1-Flash` + `mcode` | **100.00** | 96.68 | 53.00 | 75.08 | 41.95 | 53.97 | 62.46 |
| `DeepSeek-V4.1-Flash` + `claude-code` | **100.00** | 96.66 | 36.44 | 84.13 | 42.08 | 41.70 | 80.25 |
| `DeepSeek-V4-Pro` + `claude-code` | **100.00** | 95.26 | 35.78 | 69.89 | 42.33 | 30.56 | 64.71 |

---

## 快速上手（无需私有仓，开箱即跑）

详细环境搭建见 [环境配置指南](docs/environment_setup.md) 与 [docker/README.md](docker/README.md)。

```bash
# 1. 构建并校验锁版本开源 EDA 镜像（零依赖冲突）
docker build -f docker/Dockerfile.eda -t chip-eval-eda:v1.2 .
docker run --rm --network none -v "$PWD:/repo:ro" chip-eval-eda:v1.2 \
  python3 /repo/harness/check_env.py

# 2. 本地校验环境、运行单测、公开题面审计与 7 赛道 Public Demo 全闭环自检
python3 harness/check_env.py
pytest -v harness/tests/
python3 harness/run_task.py --validate --split public
python3 harness/audit_tasks.py --split public --strict
python3 harness/run_task.py --demo-self-test

# 3. 评测自定义提交（面向 7 道 Public Demo 题；加 --container 启用断网只读 Docker 沙箱）
python3 harness/run_task.py \
  --task c06-multi-frontend-synth --demo \
  --submission tasks/c06-multi-frontend-synth/demo_eval/sample_solution

# 4. 导出标准 Harbor 任务包（7 道 Public Demo）或任意公开题纯净考场包
python3 harness/export_harbor.py --demo --all --out /tmp/harbor_demo_tasks
bash harness/export_task.sh c18-rv32i-pipe-hazard-exec /tmp/exam_c18
```

---

## 文档与目录导航

- **核心文档**：[评测方法学](docs/methodology.md) · [三层评测与 Harbor 架构](docs/eval_architecture.md) · [Task Schema 规范](docs/task_schema.md) · [RTL 工具契约](docs/rtl_tool_contract.md) · [环境配置指南](docs/environment_setup.md) · [贡献与参评指南](CONTRIBUTING.md)
- **目录结构**：
  - `harness/`：与具体芯片解耦的公共评测引擎、验证内核与 Harbor 导出器（[harness/README.md](harness/README.md)）
  - `tasks/`：公开切分题库（36 题公开题面，其中 7 道附 `demo_eval/` 可直接本地评测）
  - `platforms/`：跨硬件域不可变底座快照与工艺注册表（[platforms/README.md](platforms/README.md)）
  - `references/`：官方开源端到端芯片参考设计库（[references/README.md](references/README.md)）
  - `docker/` & `env/`：锁版本 EDA 镜像与环境初始化脚本
  - `submissions/` & `results/`：模型提交约定与精简评测指标归档规范
  - `private/` *(gitignored)*：官方私有评测仓挂载点（29 道公开题的私有评分器/保留集 + 37 道全隐藏盲测集）

---

## 引用（Citation）

如果你在研究、技术报告或智能体评测中使用了 Chip Design Arena，欢迎引用：

```bibtex
@misc{chip_design_arena_2026,
  title        = {Chip Design Arena: An Industrial Full-Flow Digital Chip Design Benchmark for LLMs and Agents},
  author       = {{Chip Design Arena Contributors}},
  year         = {2026},
  howpublished = {\url{https://github.com/faithx1n/chip-design-arena}},
  note         = {Release 2026.1-frozen}
}
```

---

## 开源协议（License）

本项目采用 [Apache License 2.0](LICENSE) 开源发布。

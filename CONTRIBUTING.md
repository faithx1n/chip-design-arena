# 贡献与官方榜单参评指南（Contributing & Leaderboard Submission）

感谢关注与参与 **Chip Design Arena**！为保证基准的**公平性（Fairness）**、**防污染性（Anti-Contamination）**与**跨环境可复现性（Reproducibility）**，请遵循以下约定。

---

## 1. 申请官方总榜（73 题）评测（Leaderboard Submission）

公开仓库包含全部 36 道公开题面（其中 7 道 `Public Demo` 附带 `demo_eval/` 评分器可在本地离线闭环运行）；其余 29 道 `Public Benchmark` 的私有评分器及 37 道 `Private Held-out` 全盲测题由维护团队在断网（`--network none`）锁版本沙箱中统一评测。

提交模型或智能体参评前，请先在本地完成自检：

```bash
python3 harness/run_task.py --demo-self-test
python3 harness/export_harbor.py --demo --all --out /tmp/harbor_demo_tasks
```

确认您的 Agent Harness 能正常消费导出的 Harbor 任务包并通过 Demo 验证后，欢迎提交标题以 `[Leaderboard Submission]` 开头的 GitHub Issue，附上：
1. **Model 名称与精确版本标识**（如 API model ID 或开源权重 HuggingFace 链接与量化精度）；
2. **Agent Harness 名称、版本号及复现仓库/镜像说明**（遵循透明披露原则，榜单显式绑定 `Model + Agent Harness`）；
3. **推理超参数与资源配置**（如 `temperature`、单题最大步数/预算、是否需要特定 API 端点接入指引）。

---

## 2. 报告题目歧义或工具契约问题（防剧透原则 / Anti-Spoiler Policy）

- **严禁在公开 Issue 或 PR 中贴出完整参考解（Reference Solution）或针对某题的完整通关代码**，以免被爬虫采集进入预训练语料污染基准（见 [`BENCHMARK_CANARY.json`](BENCHMARK_CANARY.json)）。
- 若怀疑某道公开题存在**规格与测试脱节、接口描述歧义或工具链误杀合法实现**，请在 Issue 中仅贴出：
  - 题目 ID（如 `c06-multi-frontend-synth`）与对应条款编号（如 `task.md §2.1`）；
  - 最小化复现片段（MRE）及工具链版本指纹（`python3 harness/check_env.py --json`）。

---

## 3. 贡献新题目或新硬件领域扩展（Contributing New Tasks / Domains）

`harness/` 与具体芯片架构解耦，非常欢迎社区贡献 RISC-V、NoC、密码安全、编解码、存储控制器或高速接口等领域的新题：

1. 阅读 [`docs/task_schema.md`](docs/task_schema.md)、[`docs/rtl_tool_contract.md`](docs/rtl_tool_contract.md) 与 [`docs/eval_architecture.md`](docs/eval_architecture.md)；
2. 新题须包含完整的 `task.json`、`task.md`（明确“固定/放开”边界）、`acceptance.md`、`traceability.md`（条款级双向追溯 $\ge 4$ 行），以及基于 `harness/verifier/` 编写的评分器、参考解与 $\ge 3$ 类对抗负例（若是公开 Demo 题则置于 `demo_eval/`）；
3. 提交 PR 前必须在本地通过以下全部门禁：
   ```bash
   pytest -v harness/tests/
   python3 harness/run_task.py --validate --split public
   python3 harness/audit_tasks.py --split public --strict
   python3 harness/run_task.py --demo-self-test
   bash harness/check_no_hidden.sh
   ```

提交代码或题目即代表您同意按本仓库 [Apache License 2.0](LICENSE) 协议授权您的贡献内容。

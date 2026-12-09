# 三层评测架构与 Harbor 集成规范

本平台采用 **“外层 Harbor 标准化封装 + 内层芯片专用验证内核”** 架构，兼顾容器级隔离调度与芯片领域深度签核。

```text
第 1 层：题目资产层（三层防污染切分）
  Public Demo (7)      : tasks/<id>/（含 demo_eval/，clone 即跑）
  Public Benchmark (29): tasks/<id>/ + private/tasks/<id>/
  Private Held-out (37): private/heldout_tasks/<id>/（全隐藏盲测）

第 2 层：公共验证内核 harness/verifier/
  contracts.py / scoreboard.py : FailureCategory、ToolContract、Scoreboard、融合评分
  runners/                     : PythonRunner / RtlRunner / FormalRunner / TbMutantRunner / StaRunner

第 3 层：调度、隔离与质检层
  run_task.py      : 本地自检与 --container 断网只读容器评分
  export_harbor.py : 一键导出标准 Harbor 任务包（task.toml / instruction.md / solve.sh / test.sh）
  audit_tasks.py   : 静态质检门禁（防剧透、防作弊、公平性契约审计）
  leaderboard.py   : 聚合 Harbor 结果生成 ArenaScore 与成本帕累托报告
```

## 核心架构原则

1. **零信任隔离与 Fail-Closed**：正式评测在 `--network none` 容器内运行，预检拦截越界软链与只读契约篡改；任一硬门禁失败或验证异常一律输出 `0.0`。
2. **公平性优先的契约统一**：Verilator 分层 Lint、4-State Icarus 仿真、形式化 DUT 侧 `cover` 证人注入（不绑定内部实例名）与安全红线均由 `ToolContract` 与公开文档统一声明。
3. **标准化输出**：全库统一产出 `passed`、`score`（0–100）、`reward`（0.0–1.0）、`failure_category`（受控枚举）、`checks`、`metrics` 与 `errors`，无缝接入 Harbor。

## 新题签核 4 步闭环

1. 编写 `task.json`、`task.md`、`acceptance.md`、`traceability.md` 与 `starter/`；
2. 基于 `harness/verifier/` 编写私有 `grade.py`、官方参考解 `reference_solution/` 与多类对抗负例 `negative_solutions/`；
3. 执行全量门禁：`run_task.py --validate`、`--self-test`、`audit_tasks.py --strict`；
4. 推送公开仓前执行 `bash harness/check_no_hidden.sh`。

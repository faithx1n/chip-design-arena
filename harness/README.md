# harness：领域无关的芯片评测引擎与验证内核

本目录提供与具体芯片设计完全解耦的通用评测基础设施，接入新芯片领域或新任务无需修改公共引擎：

| 模块 | 核心职责 |
|---|---|
| `run_task.py` | 跨赛道/跨领域任务发现、Schema 强校验、本地/容器打分与正负例自检 |
| `verifier/` | 公共验证内核（`PythonRunner`、`RtlRunner`、`FormalRunner`、`TbMutantRunner`、`StaRunner`、`Scoreboard`） |
| `export_harbor.py` / `export_task.sh` | 一键导出零信任标准 Harbor 任务包与纯净考场包 |
| `audit_tasks.py` | 静态质检门禁（公平性契约、防作弊与防剧透检查） |
| `check_env.py` / `check_no_hidden.sh` | 工具链零漂移校验与推送前防泄漏/中间产物卫生门禁 |
| `metrics/` | 指标提取（`collect.py`）、多轮聚合（`aggregate.py`）与融合单榜汇总（`leaderboard.py`） |
| `sim/` / `pnr/` / `fpga/` | 通用 RTL 安全策略与仿真模型、锁版本 ORFS 物理实现驱动、KV260 FPGA 原型驱动 |
| `tests/` | 框架与验证内核单元测试套件（`pytest -v harness/tests/`） |

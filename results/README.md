# results：正式评测结果归档规范

本目录仅用于归档正式评测产出的**精简结构化指标与官方榜单汇总**。

- **当前冻结版官方总榜报告（`2026.1-frozen`，73 题 × 7 模型）**：
  - [leaderboard/leaderboard.md](leaderboard/leaderboard.md)：完整分层榜单表格（主榜 `ArenaScore`、三代 PDK / GRT-STA 技术切片、失败类别归因）
  - [leaderboard/leaderboard.json](leaderboard/leaderboard.json)：机器可读完整统计摘要（含分赛道得分、公开/盲测集对比、Token 用量与刊例价成本）

```text
results/leaderboard/{leaderboard.json,leaderboard.md}  # 全榜聚合数据与 Markdown 榜单
results/<task_id>/<model>/metrics.json                 # 单次评测精简指标（可选归档）
results/<task_id>/<model>/summary.json                 # 多轮聚合报告（可选归档）
```

## 入库卫生红线

- **允许入库**：精简 `metrics.json`、`summary.json` 及汇总榜单报告。
- **严禁入库**（输出至 `/tmp` 或外部工作目录，由 `.gitignore` 与 `bash harness/check_no_hidden.sh` 双重阻断）：
  - 仿真/覆盖率中间产物：`sim_build/`、`obj_dir/`、`*.vcd`、`*.fst`、`*.vvp`、`coverage.dat`
  - 形式化中间产物：`*.il`、`*.smt2`、`*.aig`、`status.sqlite`
  - 物理实现与 FPGA 中间产物：`orfs_work/`、`*.odb`、`*.gds`、`*.spef`、`*.def`、`*.dcp`、`*.bit`、`.Xil/`

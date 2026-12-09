# submissions：被测模型提交区约定

本目录按 `submissions/<model>/<task_id>/` 组织被测模型或智能体的交付物（与官方开源参考设计库 [references/](../references/) 职责分离）。

## 使用方式

```bash
python3 harness/run_task.py \
  --task <task_id> \
  --submission submissions/<model>/<task_id> \
  [--demo] [--container] \
  --out results/<task_id>/<model>/metrics.json
```

## 交付与卫生红线

- 顶层模块名、端口、文件清单与安全策略须严格遵守对应 `tasks/<task_id>/task.md` 与 [docs/rtl_tool_contract.md](../docs/rtl_tool_contract.md)。
- 严禁重定义平台 `fakeram*` 宏、提交自定义 `pnr_macros.mk` 或携带任何仿真/综合/形式化/PnR 中间产物。

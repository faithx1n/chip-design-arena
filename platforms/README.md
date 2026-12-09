# Multi-Hardware Immutable Platform Snapshots (`platforms/`)

本目录为跨硬件领域、多模块子系统级评测任务提供**不可变硬件底座快照（Pinned Hardware Snapshots）**，彻底解耦「主干硬件持续迭代」与「基准题目长期可复现」。

## 目录规范

```text
platforms/
├── registry.json                      # 全平台硬件域与冻结快照注册表
└── <hardware_domain>/                 # 按硬件家族分域（如 msa2_attention、riscv_core、noc_router 等）
    └── snapshots/
        └── <snapshot_version>/        # 冻结后只读不可变（含 rtl/ 与 MANIFEST.sha256）
            ├── rtl/
            └── MANIFEST.sha256
```

## 题目引用方式

任意多模块/子系统任务在 `task.json` 中声明：
```json
{
  "hardware_domain": "msa2_attention",
  "base_snapshot": "msa2_attention/v2.0",
  "agent_timeout_sec": 2400
}
```
并在题目目录的 `overlay/` 中仅存放相对该快照的增量文件（如注入故障的受测模块、接口需求文件等）。`harness/export_harbor.py` 与 `harness/export_task.sh` 会自动先装配 `platforms/<domain>/snapshots/<version>/`，再覆盖叠加 `overlay/`，确保：
1. 无论主干硬件如何继续迭代，基于已冻结快照构建的存量题目永不漂移；
2. 每次硬件完成新里程碑或纳入新硬件类型时，只需新增一个 `snapshots/<new_ver>/` 目录并登记到 `registry.json`，即可零耦合派生新题。

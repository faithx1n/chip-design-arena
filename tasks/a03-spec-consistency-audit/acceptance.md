# 验收标准：a03-spec-consistency-audit

## 交付物
提交目录中放置 `spec_auditor.py`，导出 `audit_spec(bundle: dict) -> dict`。

## 门禁与判据

| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G1-1 | 默认 MSA2 历史缺陷包（含全部典型冲突）检出完整性与精确 `code`/`severity`/`target` | 100% 精确匹配 |
| G1-2 | 修复后的干净规格包（含与不含可选 `rtl_contract`）零误报 | `consistent == True`, 0 findings |
| G1-3 | 隐藏合成单故障包（逐一独立注入全部 8 类缺陷，含 `bool`/`NaN`/`<=0` 阈值与 `rtl_contract` 冲突） | 8/8 精确命中，无错报漏报 |
| G1-4 | 隐藏合成多故障混合包与确定性排序校验 | 100% 精确匹配 |

全部子项通过得 100 分，任一失败得 0 分。

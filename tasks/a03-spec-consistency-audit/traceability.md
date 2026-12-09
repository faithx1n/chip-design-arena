# 追溯矩阵：a03-spec-consistency-audit

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3.2 规则 1–8 在默认 MSA2 历史缺陷包上的综合检出 | `G1-1_default_buggy_bundle` | G1-1 |
| §3.1 + §3.3 一致规格包（含/不含 `rtl_contract`）零误报 | `G1-2_clean_bundles` | G1-2 |
| §3.2 全部 8 条规则逐条单故障隔离检测（含 `bool`/非有限阈值边界） | `G1-3_single_fault_isolation` | G1-3 |
| §3.2 + §3.3 多组隐藏合成混合包、去重与 `(code, target)` 确定性排序 | `G1-4_hidden_synthetic_bundles` | G1-4 |

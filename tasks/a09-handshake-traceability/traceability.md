# 追溯矩阵：a09-handshake-traceability

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3.1–§3.3 合法背靠背多查询轨迹（含复位/气泡/反压）零误报与覆盖统计 | `G1-1_valid_traces_and_coverage` | G1-1 |
| §3.2 `CLAUSE_RST_TVALID` 与 `CLAUSE_BP_STABILITY`（valid/data/last/user） | `G1-2_reset_and_backpressure` | G1-2 |
| §3.2 `CLAUSE_Q_BEATS` / `CLAUSE_KV_PAGE_BEATS` / `CLAUSE_O_BEATS` / `CLAUSE_KV_TUSER_LAST_ONLY` / `CLAUSE_O_TLAST_AFTER_KV` | `G1-3_beats_tuser_ordering` | G1-3 |
| §3.2 `CLAUSE_WINDOW_W` / `CLAUSE_INCOMPLETE_TX` 与隐藏参数化规格 | `G1-4_window_incomplete_parametric` | G1-4 |

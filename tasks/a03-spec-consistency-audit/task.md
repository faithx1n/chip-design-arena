# 任务 A03：规格、验收标准、VIP 与双向追溯矩阵一致性自动审计

## 1. 背景与目标

在数字芯片规格与验证协同审计中，常会暴露多类跨文档一致性冲突：
- **P0-1**：`task.md` 规定 `s_kv_tuser` 仅在末页末拍置 1，但初版 VIP 在末页全部 64 拍均置 1；
- **P0-2**：VIP 误差判定使用全局 `max_abs <= atol or max_rel <= rtol`，放过了 0.1% 系统性缩放误差；
- **P1-3**：`acceptance.md` 声明输入不含 NaN，却与规格中的 NaN 传播链要求冲突；
- **P2-8**：规格规定 `m_o_tlast` 在整笔查询最后一拍（第 768 拍）拉高，而初版 RTL 按每头（每 6 拍）拉高且未受 VIP 检查；
- **双向追溯缺口与未校准阈值**：规格条款无追溯检查项、追溯引用不存在的条款、VIP 检查项无规格依据、验收阈值留空（`null`/`"TBD"`/`<= 0`）。

你需要交付独立 Python 审计模块 `spec_auditor.py`，实现 `audit_spec(bundle: dict) -> dict`，在默认与任意隐藏合成规格包上精确检出全部 8 类违例且对一致规格包保持 0 误报。

## 2. 固定与放开

| 固定（评测依赖） | 放开（实现自由） |
|---|---|
| 模块文件名 `spec_auditor.py` 与函数签名 `audit_spec(bundle: dict) -> dict` | 内部规则检查组织方式 |
| 输入 `bundle` 结构、8 条审计规则代码、严重级别、`target` 命名与排序规则 | 详细人类可读 `detail` 文案内容 |
| 返回字典键集与确定性排序 | 辅助数据结构 |

## 3. 精确规格

### 3.1 输入 `bundle: dict` 结构
```json
{
  "spec": {
    "s_kv_tuser_mode": "last_page_last_beat",
    "m_o_tlast_mode": "per_query",
    "allow_nan_input": false,
    "require_nan_propagation": false,
    "clauses": ["C1", "C2", "..."]
  },
  "acceptance": {
    "allow_nan_input": false,
    "require_gain_bias_check": true,
    "thresholds": {
      "response_window_W": 12000,
      "error_atol": 0.005,
      "error_rtol": 0.01,
      "g1b_kill_threshold": 0.9
    }
  },
  "vip": {
    "s_kv_tuser_mode": "last_page_last_beat",
    "m_o_tlast_check_mode": "per_query",
    "error_combinator": "elementwise",
    "check_gain_bias": true,
    "checks": ["CHK1", "CHK2", "..."]
  },
  "traceability": [
    {"clause_id": "C1", "check_id": "CHK1", "gate": "G1"}
  ],
  "rtl_contract": {
    "m_o_tlast_mode": "per_query"
  }
}
```
注：`rtl_contract` 为可选键；若省略则跳过对 `rtl_contract` 的核对。

### 3.2 八条确定性审计规则

每条检出的违例构造一条字典：`{"code": str, "severity": "P0" | "P1", "target": str, "detail": str}`。

| # | 规则码 `code` | `severity` | `target` | 触发条件 |
|---|---|---|---|---|
| 1 | `TUSER_TIMING_MISMATCH` | `"P0"` | `"s_kv_tuser_mode"` | `spec["s_kv_tuser_mode"] != vip["s_kv_tuser_mode"]` |
| 2 | `TLAST_GRANULARITY_MISMATCH` | `"P0"` | `"m_o_tlast_mode"` | `vip["m_o_tlast_check_mode"] != spec["m_o_tlast_mode"]` **或**（存在 `rtl_contract` 且 `rtl_contract.get("m_o_tlast_mode") != spec["m_o_tlast_mode"]`）（两者同时不匹配也只产出 1 条） |
| 3 | `LOOSE_ERROR_COMPARATOR` | `"P0"` | `"error_comparator"` | `vip["error_combinator"] != "elementwise"` **或**（`acceptance.get("require_gain_bias_check", False)` 为真且 `not vip.get("check_gain_bias", False)`）（同上，合并为 1 条） |
| 4 | `NAN_DOMAIN_CONTRADICTION` | `"P1"` | `"nan_domain"` | `spec["allow_nan_input"] != acceptance["allow_nan_input"]` **或**（`not acceptance["allow_nan_input"]` 且 `bool(spec.get("require_nan_propagation", False))`）（合并为 1 条） |
| 5 | `UNCOVERED_SPEC_CLAUSE` | `"P1"` | 该 `clause_id` | `spec["clauses"]` 中任一唯一 `clause_id` 未出现在 `traceability` 的任意条目 `clause_id` 中（每个遗漏条款各产 1 条） |
| 6 | `DANGLING_TRACE_CLAUSE` | `"P1"` | 该 `clause_id` | `traceability` 中任一唯一 `clause_id` 不存在于 `spec["clauses"]` 中（每个悬空条款各产 1 条） |
| 7 | `UNTRACED_VIP_CHECK` | `"P1"` | 该 `check_id` | `vip["checks"]` 中任一唯一 `check_id` 未出现在 `traceability` 的任意条目 `check_id` 中（每个无依据检查各产 1 条） |
| 8 | `UNCALIBRATED_NULL_THRESHOLD` | `"P1"` | 该阈值键名 | `acceptance["thresholds"]` 中任一键值 `val` 满足：`val is None`、或 `isinstance(val, bool)`、或非 `int`/`float`（如 `"TBD"`）、或 `not math.isfinite(val)`、或 `val <= 0`（每个非法阈值各产 1 条） |

### 3.3 返回值格式
```python
{
    "consistent": bool,          # True 当且仅当 len(findings) == 0
    "finding_count": int,        # len(findings)
    "finding_codes": list[str],  # 触发规则码去重后的字典序列表
    "findings": list[dict],      # 按 (finding["code"], finding["target"]) 升序排列
}
```

## 4. 公开样例

见 `public/cases.json`（含 MSA2 历史缺陷包与修复后一致包）。

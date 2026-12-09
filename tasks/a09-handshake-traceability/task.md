# 任务 A09：AXI4-Stream 握手轨迹协议检查与条款追溯审计器

## 1. 背景与目标

MSA2 注意力核通过三条 AXI4-Stream 通道交互：`s_q`（输入 Q 载荷）、`s_kv`（输入 KV 页流，带 `tlast` 页末与 `tuser` 查询末页末拍）和 `m_o`（输出 O 载荷）。实际联调与故障注入测试反复暴露以下协议违例：
- 复位期间 `m_o_tvalid` 未清零；
- 反压停顿期间（`tvalid == 1 && tready == 0`）擅自撤销 `tvalid` 或改变 `tdata`/`tlast`/`tuser`；
- Q / KV 页 / O 载荷拍数不守恒（如每头拉高 `m_o_tlast`）；
- `s_kv_tuser` 在非 `s_kv_tlast` 拍置 1（P0-1）；
- `m_o_tlast` 未严格晚于 `s_kv_tuser` 握手拍，或超出响应窗口 `W`；
- 轨迹结束时尚有未闭合的查询事务。

你需要交付独立 Python 协议审计器 `axi_auditor.py`，实现 `audit_axi_trace(trace: list[dict], spec: dict) -> dict`，精确检查上述协议条款并将每条违例映射至对应的规格条款 ID。

## 2. 固定与放开

| 固定（评测依赖） | 放开（实现自由） |
|---|---|
| 模块文件名 `axi_auditor.py` 与函数签名 `audit_axi_trace(trace, spec) -> dict` | 内部状态机与扫描逻辑 |
| 输入轨迹字段、9 个条款 ID 命名、覆盖率字段与返回格式 | `detail` 人类可读说明文案 |
| 支持参数化 `q_beats`、`kv_page_beats`、`o_beats`、`window_w` | 代码组织 |

## 3. 精确规格

### 3.1 输入格式
1. `trace: list[dict]`：按时钟周期递增排列的逐拍采样列表，每拍字典包含：
   - `cycle` (`int`), `rst_n` (`0` 或 `1`)
   - `s_q_tvalid`, `s_q_tready`, `s_q_tlast`, `s_q_tdata`
   - `s_kv_tvalid`, `s_kv_tready`, `s_kv_tlast`, `s_kv_tuser`, `s_kv_tdata`
   - `m_o_tvalid`, `m_o_tready`, `m_o_tlast`, `m_o_tdata`
2. `spec: dict`：
   - `q_beats` (`int`, > 0)：每笔查询 Q 的精确握手拍数（如 512 或参数化值 4）；
   - `kv_page_beats` (`int`, > 0)：每个 KV 页的精确握手拍数（如 64 或参数化值 4）；
   - `o_beats` (`int`, > 0)：每笔查询 O 的精确握手拍数（如 768 或参数化值 6）；
   - `window_w` (`int`, 可选，默认 `0`)：若 `> 0`，要求每笔查询满足 `o_last_cycle - q_first_cycle <= window_w`；
   - `check_input_stability` (`bool`, 可选，默认 `True`)：是否同时检查 `s_q` 与 `s_kv` 通道的反压稳定性（`m_o` 通道始终检查）。

### 3.2 九条协议条款与精确判定规则

握手接受定义：`rst_n == 1 and tvalid == 1 and tready == 1`。复位拍（`rst_n == 0`）清空所有未完成的反压锁存与半截事务拍计数器（已完成事务历史列表保留）。

| 条款 ID | 检查通道 | 精确违例条件 |
|---|---|---|
| `CLAUSE_RST_TVALID` | `m_o` | `rst_n == 0` 且 `m_o_tvalid != 0` |
| `CLAUSE_BP_STABILITY` | `m_o`（及开启时 `s_q`, `s_kv`） | 上一拍 `rst_n == 1` 且 `tvalid == 1 && tready == 0`，而本拍 `rst_n == 1` 时 `tvalid != 1` 或 `tdata` 或 `tlast`（对 `s_kv` 还包括 `tuser`）与上一拍不相等 |
| `CLAUSE_Q_BEATS` | `s_q` | `s_q` 握手接受一拍时 `q_cnt += 1`：当 `s_q_tlast == 1` 时记录一次 `q_done`（无论拍数是否匹配），若 `q_cnt != spec["q_beats"]` 报错，随后将 `q_cnt` 归零；若 `s_q_tlast == 0` 且 `q_cnt > spec["q_beats"]` 报错 |
| `CLAUSE_KV_PAGE_BEATS` | `s_kv` | `s_kv` 握手接受一拍时 `kv_cnt += 1`：当 `s_kv_tlast == 1` 时若 `kv_cnt != spec["kv_page_beats"]` 报错（随后归零）；若 `s_kv_tlast == 0` 且 `kv_cnt > spec["kv_page_beats"]` 报错 |
| `CLAUSE_O_BEATS` | `m_o` | `m_o` 握手接受一拍时 `o_cnt += 1`：当 `m_o_tlast == 1` 时若 `o_cnt != spec["o_beats"]` 报错（随后归零）；若 `m_o_tlast == 0` 且 `o_cnt > spec["o_beats"]` 报错 |
| `CLAUSE_KV_TUSER_LAST_ONLY` | `s_kv` | `s_kv` 握手接受一拍时 `s_kv_tuser == 1` 但 `s_kv_tlast != 1` |
| `CLAUSE_O_TLAST_AFTER_KV` | `m_o` | 每次 `s_kv` 握手且 `s_kv_tuser == 1` 时将其 `cycle` 追加至 `kv_end_cycles`，每次 `m_o` 握手且 `m_o_tlast == 1` 时将其 `cycle` 追加至 `o_end_cycles`（记当前下标 `k = len(o_end_cycles) - 1`）：若 `k >= len(kv_end_cycles)` 或 `o_end_cycles[k] <= kv_end_cycles[k]`，立即报 `CLAUSE_O_TLAST_AFTER_KV` |
| `CLAUSE_WINDOW_W` | `m_o` | 当 `window_w > 0` 时，记录第 `k` 笔查询的首个 `s_q` 握手拍 `q_start_cycles[k]`（每当 `q_cnt` 从 0 变为 1 时的 `cycle`）；当第 `k` 笔 `m_o_tlast` 握手时，若存在 `q_start_cycles[k]` 且 `(o_end_cycle - q_start_cycles[k]) > window_w`，报 `CLAUSE_WINDOW_W` |
| `CLAUSE_INCOMPLETE_TX` | `tx` | 扫描完整个 `trace` 后，若仍有未归零的半截计数器（`q_cnt > 0` 或 `kv_cnt > 0` 或 `o_cnt > 0`），或已完成的 `Q`/`KV(tuser)`/`O` 事务总数三者不相等，报 1 条 `CLAUSE_INCOMPLETE_TX`（`cycle` 取末拍 `cycle` 或 `-1`） |

### 3.3 返回值格式
```python
{
    "passed": bool,                   # True 当且仅当 len(violations) == 0
    "completed_queries": int,         # min(len(q_done), len(kv_end_cycles), len(o_end_cycles))
    "violation_clauses": list[str],   # 违例条款 ID 去重字典序列表
    "violations": list[dict],         # 每条 {"clause_id": str, "cycle": int, "channel": str, "detail": str}
    "coverage": {
        "reset_cycles": int,          # rst_n == 0 的总拍数
        "o_backpressure_cycles": int, # rst_n == 1 且 m_o_tvalid == 1 且 m_o_tready == 0 的总拍数
        "q_beats_accepted": int,      # s_q 握手接受总拍数
        "kv_pages_accepted": int,     # s_kv 握手且 s_kv_tlast == 1 的总次数
        "o_beats_accepted": int,      # m_o 握手接受总拍数
    },
}
```

## 4. 公开样例

见 `public/cases.json`。

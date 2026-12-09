# 验收标准：a09-handshake-traceability

## 交付物
提交目录中放置 `axi_auditor.py`，导出 `audit_axi_trace(trace, spec) -> dict`。

## 门禁与判据

| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G1-1 | 合法轨迹（含复位、输入气泡、输出多拍反压、背靠背双查询）零误报与覆盖率统计精确 | `passed == True`, 覆盖率 100% 精确 |
| G1-2 | 复位违例与反压稳定性违例（`tvalid` 撤销、`tdata` 变化、`tlast` 变化、`s_kv_tuser` 变化）精准捕获 | 100% 匹配条款 ID |
| G1-3 | 拍数违例（Q/KV/O 过短或过长）、`s_kv_tuser` 非末拍置 1、`m_o_tlast <= kv_end` 时序违例 | 100% 匹配条款 ID |
| G1-4 | 响应窗口 `window_w` 超窗、未闭合残缺事务与隐藏参数化轨迹变体 | 100% 匹配条款 ID |

全部子项通过得 100 分，任一失败得 0 分。

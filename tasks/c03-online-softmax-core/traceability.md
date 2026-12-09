# 追溯矩阵：c03-online-softmax-core

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3 端口名、位宽与复位 | Verilator 编译与 cocotb 复位验证 | G1, G2 |
| §4 全负分数 `-inf` 初始化 | `test_online_softmax_all_cases`（`all_negative`） | G2 |
| §4 多页全局 `m_new` 权重更新 | `test_online_softmax_all_cases`（`sharp_softmax`） | G2 |
| §4 背靠背无复位查询隔离与随机多页验证 | `test_online_softmax_all_cases` | G2 |
| §4 可综合无 latch 与 `-Wall` 零错 | `verilator --lint-only -Wall` + `yosys` | G1 |

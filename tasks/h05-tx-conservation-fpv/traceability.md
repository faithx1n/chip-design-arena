# 追溯矩阵：h05-tx-conservation-fpv

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 顶层名 `fpv_tx_framer`、实例化 `tx_framer`、禁止重定义 DUT | 评分器静态拦截 + `sby` `prep -top fpv_tx_framer` | G3-1 |
| §1 4-beat 守恒、`m_tlast` 仅第 4 拍、严格晚于 `s_tlast`、背靠背洁净 | `sby bmc` (depth 16) on clean DUT -> PASS | G3-1 |
| §1 防虚假通过覆盖（至少 2 笔完整背靠背事务） | `sby cover` (depth 16) on clean DUT -> PASS | G3-2 |
| §1 故障注入反例检出（提前 tlast / 缺 tlast / 脏计数器） | `sby bmc` on 3 hidden mutants -> 3/3 FAIL | G3-3 |

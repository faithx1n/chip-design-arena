# 追溯矩阵：h09-gls-xprop-hunter

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 接口不变与 Verilator `-Wall` 洁净 | `verilator --lint-only -Wall` | G5b-1 |
| §1 禁止复位 256-bit `rf_mem` 与 0 latch | Yosys `memory_map; techmap; stat`（reset FF `<= 80`、latch `== 0`） | G5b-2 |
| §1 阻断 `0 * X = X`、阻断无效流水级 `X` 泄漏、两级流水前递位精确 | `iverilog -g2012` 4-state 全 X 初值测试台 | G5b-3 |
| 安全规范与交付边界 | 静态策略与禁用结构检查 | `G0_rtl_policy` |

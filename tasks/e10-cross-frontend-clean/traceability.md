# 追溯矩阵：e10-cross-frontend-clean

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §1 消除函数 `return` 以通过 `yosys read_verilog -defer -sv` | Yosys 前端综合 | G4 |
| §1 消除 `always_comb` latch 与位宽告警 | Verilator `-Wall` + Yosys 0-latch | G1, G4 |
| §2 累加/清零/饱和夹紧 `[-2048, +2047]` 功能等价 | cocotb 功能回归 | G2 |
| 安全规范与交付边界 | 静态策略与禁用结构检查 | `G0_rtl_policy` |

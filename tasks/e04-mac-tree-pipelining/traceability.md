# 追溯矩阵：e04-mac-tree-pipelining

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 顶层端口与 `rst_n`/`valid` 握手 | Verilator 编译与 cocotb 复位/气泡测试 | G1, G2 |
| §2 16x8x8 乘加精确性与 `<= 5` 拍固定延迟 | `test_mac16_tree_functional_and_throughput` | G2 |
| §3.1 `-Wall` 0 错与 Yosys 0 latch | `G1_verilator_lint`, `G1_yosys_no_latch` | G1 |
| §3.3 Yosys `ltp` 深度降幅 `>= 45%` | `G4_ltp_reduction_ge_45pct` | G4 |

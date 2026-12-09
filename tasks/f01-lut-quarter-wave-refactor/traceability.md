# 追溯矩阵：f01-lut-quarter-wave-refactor

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 顶层端口与位宽 | Verilator 编译与 cocotb 绑定 | G1, G2 |
| §3.1 静态 Lint 0 Error 与 Yosys 0 latch | 标准分层 Verilator Lint + `yosys` | G1 |
| §3.2 全 256 相位点 ≤ 1 LSB 误差 | `test_all_256_phases` | G2 |
| §3.3 展平综合门数降幅 ≥ 25% vs `starter/` | Yosys `abc` 门数对比 | G4 |
| 物理时序与面积签核（`5200 ps` / `<= 3500.0 um²`） | `G4_sky130hd_sta_5200ps_area` | G4 |

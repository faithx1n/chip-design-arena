# 追溯矩阵：c02-rope-phase-mod2pi

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3 端口名、位宽与复位清零 | Verilator 编译、cocotb 绑定与复位检查 | G1, G2 |
| §4 1M 上下文抗 FP32 坍塌精度（`< 2 LSB`） | `test_rope_phase_1m_and_alt_freqs` | G2 |
| §4 气泡与背靠背连续吞吐 | `test_rope_phase_1m_and_alt_freqs` | G2 |
| §4 可综合无 latch 与 `-Wall` 零错 | `verilator --lint-only -Wall` + `yosys` | G1 |

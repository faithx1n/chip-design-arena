# 追溯矩阵：c06-multi-frontend-synth

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3 端口名、位宽与复位 | Verilator 编译与 cocotb 绑定 | G1, G2 |
| §4 跨前端 `yosys read_verilog -defer -sv`（修复 M4 Bug #8） | `G1_yosys_defer_sv_no_latch` | G1 |
| §4 零推断 latch（修复 Neon Bug #3）与 `-Wall` 零警告 | `G1_verilator_lint` + `G1_yosys_defer_sv_no_latch` | G1 |
| §4 4 模式算术/饱和/平均/最大值语义 | `test_synth_clean_unit` | G2 |

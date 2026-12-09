# 验收标准：c06-multi-frontend-synth

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G1 Lint | `verilator --lint-only -Wall` | 退出码 0（0 Error / 0 Warning） |
| G1 Synth | `yosys` `read_verilog -defer -sv` + `check -assert` + latch 检查 | 退出码 0，0 latch，0 problems |
| G2 Func | Verilator + cocotb 4 模式功能与边界饱和测试 | 全部定向极值与随机向量 `y`、`sat_flag`、`out_valid` 比特精确一致；全门禁通过获 `60.0` 底分，以官方参考解（`80.0` 分）为锚点按 Yosys 映射门级单元数 `yosys_cells` 计算 `(60.0, 100.0)` 连续得分 |

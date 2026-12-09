# 验收标准：c18-rv32i-pipe-hazard-exec

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G0 Policy | `.check_policy` | 无禁止路径穿越、无 DPI-C / `$system` / `force` |
| G1 Lint | `verilator --lint-only`（标准分层契约） | 退出码 0，0 致命硬件告警 |
| G1 Synth | `yosys` 综合 + `check -assert` | 0 Latch，0 多驱动/组合环 |
| G2a ISS | Verilator + cocotb 外置多程序保留集逐指令退休比对 | 全部测试程序 `commit_*` 逐指令与 RV32I ISS 完全一致、最终 DMEM 逐字节一致，且基准程序综合 `CPI <= 1.60` |
| G2b X-Prop | Icarus Verilog (`iverilog -g2012`) 4-State 仿真 | 复位及运行全程控制/退休/访存端口 0 `X/Z`，`x0` 硬连线为 `0` |
| G4 GRT-STA | Nangate 45nm OpenROAD Global-Route + 8% OCV 多角 STA | `clk = 4200.0 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`grt_overflow == 0`、面积 `<= 23500.0 um²`；全门禁通过获 `60.0` 底分，以官方参考解（`80.0` 分）为锚点按面积、有效周期、功耗、基准程序周期数与线长计算 `(60.0, 100.0)` 连续得分 |

# 验收标准：c03-online-softmax-core

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G1 Lint | 标准分层 Verilator Lint | 退出码 0（0 Error） |
| G1 Synth | `yosys` 综合 + `check -assert` + latch 检查 | 0 latch，0 problems |
| G2 Func | Verilator + cocotb 多页流式 Online Softmax 验证 | `last_page` 后 `1..32` 拍内输出单拍 `out_valid`；全负分数、多页尖锐分布、均匀分布、背靠背查询及随机多页查询全部误差 `<= 4 LSB`，全零 `val_q8_8` 精确输出 `0`，随机回归 `gain_err <= 2e-3` 且 `bias_err <= 1.5 LSB` |
| G4 STA/PPA | Sky130HD 130nm OpenROAD Global-Route + 8% OCV 双角 STA 与多维 PPA 签核 | `clk = 42000 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`grt_overflow == 0` 且映射后总面积 `<= 55000.0 um²`；硬门禁全过后按面积、有效周期、功耗、全局绕线线长与响应拍数相对参考锚点（`80.0` 分）在 `(60.0, 100.0)` 连续计分 |

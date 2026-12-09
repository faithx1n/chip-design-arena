# 验收标准：c02-rope-phase-mod2pi

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G0 Policy | RTL 提交安全策略检查 | 无外部路径包含或违规系统调用 |
| G1 Lint | 标准分层 Verilator Lint | 退出码 0（0 Error） |
| G1 Synth | `yosys` 综合 + `check -assert` + latch 检查 | 0 latch，0 problems |
| G2 Func | Verilator + cocotb 1M 上下文相位约简、有界延迟与中途异步复位验证 | `1..8` 拍响应窗口、中途复位无脏状态，全量程与随机向量圆周误差 `< 2 LSB`（`< 2e-4 rad`） |
| G4 STA/PPA | 7nm ASAP7 OpenROAD Global-Route + `SS/FF` 双角 STA、面积与功耗签核 | `clk = 2600 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`grt_overflow == 0` 且面积 `<= 1400.0 um²`；通过后按面积、有效周期、功耗与线长计算 `(60.0, 100.0)` 连续得分（参考基线 `80.00` 分） |

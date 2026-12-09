# 验收标准：e15-asap7-mac-sta-timing-closure

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G0 Policy | RTL 静态安全与可综合性策略检查 | 无非法 `include` / DPI-C / `$system` / `force` |
| G1 Lint & Synth | Verilator 分层 Lint + Yosys 综合检查 | 0 Error、0 `$dlatch` |
| G2 Bit-Exact Sim | Verilator + cocotb（背靠背、随机气泡、中途异步复位、饱和极限） | 全部向量 100% 逐比特一致，响应延迟恒定且位于 `2..6` 拍 |
| G4 Timing Closure | ASAP7 7nm `SS/FF` 双角 Global-Route STA（`clk = 1720 ps`，`0 GRT overflow`） | `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps`、`grt_overflow == 0` |
| G4 Silicon Area | ASAP7 映射硅片面积（`um²`） | `area_um2 <= 680.0` |
| PPA Score | 多维物理 PPA 无饱和连续评分（`base_score = 60.0`） | 全部硬门禁通过后，按 `area_um2`、`T_eff = 1720.0 - wns_ps`、`power_mw`、`wirelength_um` 综合连续计分 `(60.0, 100.0)` |

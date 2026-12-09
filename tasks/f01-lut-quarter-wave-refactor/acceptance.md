# 验收标准：f01-lut-quarter-wave-refactor

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G1 Lint & Synth | 标准分层 Verilator Lint + `yosys` | 0 Error、0 latch、0 problems |
| G2 Functional | cocotb 全 256 相位点扫描 | 256/256 `sin_q14` 与 `cos_q14` 误差 ≤ 1 LSB |
| G4 PPA Gate Reduction | Yosys 统一展平 ABC 门级映射统计 | 总门数较 `starter/` 下降 ≥ 25% |
| `G4_sky130hd_sta_5200ps_area` | Sky130HD 130nm OpenROAD Global-Route + 8% OCV 静态时序与面积签核 | `5200 ps` 预算下 Setup/Hold `WNS >= 0.0 ps`、`grt_overflow == 0` 且映射面积 `<= 3500.0 um²` |

## 计分规则

- 任一硬门禁未通过总分记 `0.0`。
- 全部硬门禁通过后获得 `60.0` 基础分，并以官方参考解实测多维 PPA（标准单元面积、有效路径延迟 `5200 ps - WNS`、总功耗、全局绕线线长与 Yosys 综合门数）为 `80.0` 分锚点，采用无饱和 Sigmoid 曲线在 `(60.0, 100.0)` 区间连续映射得分。

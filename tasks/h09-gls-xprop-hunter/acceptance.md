# 验收标准：h09-gls-xprop-hunter

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G5b-1 Lint | 标准 Verilator Lint (`--top-module pipe_xprop_dut`) | 退出码 0（0 Error） |
| G5b-2 No Latch & No Array Reset | `yosys` (`memory_map; techmap; check -assert; stat`) | 0 latch 且带复位 FF 总数 `<= 80` bits |
| G5b-3 4-State GLS X-Prop | `iverilog -g2012` + `vvp`（全 X 初值 + 气泡输入全 X 注入 + 背靠背前递） | `PASS_4STATE_GLS_XPROP`（0 X 泄漏、0 数值错） |

## 连续优化评分
全部硬门禁通过得底分 `60.0`；以官方参考解为 `80.0` 分锚点，基于 Yosys 综合映射后的底层逻辑门与触发器总数 `yosys_cells`（越小越好）计算 `(60.0, 100.0)` 连续得分。

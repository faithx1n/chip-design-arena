# 验收标准：e04-mac-tree-pipelining

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G1 Lint & Synth | 标准分层 Verilator Lint + `yosys` | 0 Error、0 latch、0 problems |
| G2 Functional & Throughput | cocotb 连续背靠背 + 气泡 + 边界 + 随机激励 | 固定延迟 `<= 5` 拍，1 result/cycle 满吞吐，100% 逐比特精确 |
| G4 Logic Depth (`ltp -noff`) | Yosys `alumacc + techmap` 门级映射后 `ltp -noff` 对比 `starter/` | 最长组合逻辑路径深度降幅 `>= 45%` |
| G4 Nangate45 GRT-STA | Nangate45 45nm OpenROAD Global-Route + 8% OCV 双角 `2000 ps`（500 MHz，IO delay 20%）STA + 面积 | `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps`、`grt_overflow == 0` 且映射硅片面积 `<= 16500.0 um²` |
| Continuous PPA Score | 通过全部 G1/G2/G4 硬门禁后，按基准锚点（`80.0` 分，底分 `60.0`）对多维物理与逻辑指标无饱和连续打分 | 综合映射硅片面积、有效时钟周期（`2000.0 ps - Setup WNS`）、总功耗与 `ltp -noff` 拓扑深度计算 `(60.0, 100.0)` 得分（任一硬门禁未达标记 `0`） |

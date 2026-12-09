# 验收标准：c16-nonblocking-l1-cache-mshr

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| `G0_rtl_policy` | 提交物安全与可综合规范审计 | 合法纯 RTL，无禁止系统调用或外部包含 |
| `G1_verilator_lint` | 标准 Verilator Lint | 退出码 0，0 Error |
| `G1_yosys_synth_no_latch` | `yosys` 综合 + `check -assert` | 0 Latch，0 problems |
| `G2_nonblocking_mshr_sim` | Verilator + cocotb 黄金存储模型全场景压力测试 | 通过 Hit-Under-Miss、Miss-Under-Miss 乱序回填、Write-Allocate 字节合并、LRU 脏行写回、250+ 随机乱序反压压力测试与中途异步复位恢复，且全通道反压握手 100% 稳定 |
| `G4_nangate45_sta_2900ps_area` | Nangate45 45nm OpenROAD Global-Route + 8% OCV 双角 STA 与面积签核 | `clk = 2900 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`grt_overflow == 0` 且映射后总面积 `<= 11500.0 um²`；全门禁通过获 `60.0` 底分，以官方参考解（`80.0` 分）为锚点按面积、有效周期、功耗与线长计算 `(60.0, 100.0)` 连续得分 |

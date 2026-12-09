# 双向追溯矩阵：f16-axis-frame-arb-reset-closure

| 条款 ID | 规格条款摘要 | 对应验收门禁 | 验证手段 |
|---|---|---|---|
| `SPEC-F16-01` | 顶层文件 `axis_frame_arb_top.sv`、端口契约及可综合编码安全策略 | `G0_rtl_policy`, `G1_verilator_lint` | `RtlRunner.check_policy` + Verilator 分层 Lint |
| `SPEC-F16-02` | 纯同步可综合实现，零推断锁存器、零多驱动与零组合环 | `G1_yosys_no_latch` | Yosys `proc; opt; check -assert; stat` |
| `SPEC-F16-03` | 异步复位低电平期间及 `rst_n` 异步释放首拍前 `s*_tready == 0 && m_tvalid == 0` | `G2b_4state_xprop`, `G3_formal_protocol_fpv` | 4-State `iverilog` 时钟边沿间异步释放采样 + `sby` BMC 首拍释放断言 |
| `SPEC-F16-04` | 4-State 下空闲输入 `'x` 不向控制、状态及有效输出载荷传播 | `G2b_4state_xprop` | `iverilog -g2012` 4-State 注入 `'x` 与严格 `===` / `^sig === 1'bx` 校验 |
| `SPEC-F16-05` | 变长帧原子锁定（中途上游气泡不交错通道）与 `cfg_rr_mode` 严格优先/逐帧轮询 | `G2a_cdv_multiscenario_sim`, `G3_formal_protocol_fpv` | cocotb S03/S04/S05/S12/S14 场景 + `sby` 输出通道锁不变量 |
| `SPEC-F16-06` | 无反压条件下帧内、背靠背及跨通道切换 0-Bubble 连续吞吐 | `G2a_cdv_multiscenario_sim` | cocotb S01/S02/S03/S04/S07 逐拍周期差 `gap == 1` 校验 |
| `SPEC-F16-07` | 任意长反压及 `soft_abort` 期间严格满足 `m_tvalid && !m_tready` 载荷恒定 | `G2a_cdv_multiscenario_sim`, `G3_formal_protocol_fpv` | cocotb S06/S10/S13 突发射压 + `sby` 无条件反压稳定性证明 |
| `SPEC-F16-08` | 非 `tlast` 拍异常 `tuser` 屏蔽输出、锁存 `err_tuser_early` 且不卡死 FSM | `G2a_cdv_multiscenario_sim`, `G3_formal_protocol_fpv` | cocotb S08 场景 + `sby` `m_tvalid && !m_tlast -> !m_tuser` 断言与 `cover` |
| `SPEC-F16-09` | 粘滞 `soft_abort` 冲刷与 `abort_clr` 零残留恢复及中途异步复位清零 | `G2a_cdv_multiscenario_sim`, `G2b_4state_xprop` | cocotb S09/S10/S11 场景与 `frame_cnt` 精确校验 |
| `SPEC-F16-10` | Nangate45 Global-Route + 8% OCV 双角时序与面积收敛（0 GRT 溢出） | `G4_nangate45_grt_ocv_sta` | OpenROAD GRT + OpenSTA `1150.0 ps` SS/FF OCV 签核与 `compute_sta_ppa_score` |

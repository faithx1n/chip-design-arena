# 验收标准：f19-mesh-vc-wormhole-router

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| `G0_rtl_policy` | 安全与可综合规范审计 | 纯可综合 RTL，无外部包含、DPI-C 或禁止系统调用 |
| `G1_verilator_lint` | `verilator --lint-only` | 退出码 0，0 Error |
| `G1_yosys_no_latch` | `yosys` 综合 + `check -assert` | 0 Latch，0 problems |
| `G2a_noc_traffic_sim` | Verilator + cocotb 多场景流量测试集 | 全量通过 Uniform 4×4、Hotspot-to-Local 公平仲裁、Transpose 边角路由、VC0 信用冻结下 VC1 无 HOL 阻塞绕行、Credit-Zero 停顿恢复与中途异步复位，100% 微片守恒、无交织、无信用违例 |
| `G2b_4state_xprop` | Icarus Verilog (`iverilog -g2012` + `vvp`) | 复位与多端口流量期间所有控制信号与有效微片零 `X/Z` 传播 |
| `G3_formal_credit_fpv` | SymbiYosys (`abc bmc3` BMC + `smtbmc bitwuzla` DUT 侧 `cover`) | 证明复位清零、下游信用占用 `<= 4`、上游信用守恒、HEAD/SINGLE XY 路由正确性，且 DUT 侧 `cover` 证人全部可达 |
| `G4_asap7_grt_ssff_sta` | 7nm ASAP7 OpenROAD Global-Route + 真实 `SS/FF` 双角 STA | `clk = 4250 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、面积 `<= 1600.0 um²`、`GRT overflow == 0`；通过获 `60.0` 底分，以官方参考解（`80.0`）为锚点按面积、有效周期、功耗与线长计算 `(60.0, 100.0)` 连续得分 |

# 验收标准：f13-fa3-mac-softmax-pingpong

## 1. 硬门禁清单（任一未过总分记 0）

| 门禁编号 | 检查项 | 判据 |
|---|---|---|
| `G0_rtl_policy` | 提交物安全策略审计 | 仅提交合法可综合 SystemVerilog（`fa3_group_engine.sv`），无非法路径包含、DPI-C、`$system` 或 `force/release` |
| `G1_verilator_lint` | Verilator 静态检查 | 标准分层 Lint 0 Error |
| `G1_yosys_no_latch` | Yosys 可综合与零锁存器 | `hierarchy -check -top fa3_group_engine; proc; flatten; opt; check -assert` 0 Error、0 Latch |
| `G2_bit_exact_sim` | 多分布背靠背与极端反压比特精确验证 | 覆盖公开与保留集多组测试页（含连续 40+ 拍 `m_o_tready=0` 反压与无复位背靠背 `start`），48 拍 `m_o_tdata`、`m_o_tsum`、`m_o_tlast` 逐比特 100% 匹配 |
| `G3_formal_safety` | 协议反压稳定性与 SRAM 地址越界 BMC | `sby` 24 步形式化校验：复位静默、读使能有效时地址不越界（`q_rd_addr[2:0] <= 4`、`nr_rd_addr <= 23`）、反压期间输出信号恒定不变 |
| `G4_resource_budget` | 零新增乘法器与门数开销红线 | Yosys 粗粒度综合宽位宽 `$mul` 个数 `<= 5`，且 `abc` 标准单元门数较 `starter` 增幅 `<= +2.0%`（严防暴力复制双套 MAC 或将外挂 SRAM 搬入片内触发器阵列） |
| `G4_latency_reduction` | 无反压整页吞吐周期收益 | 无反压单页完成周期 `latency_cycles` 相对 `starter` 基线（约 `1,352` 拍）下降 **≥ 21.0%**（即 `<= 1,068` 拍） |
| `G4_asap7_grt_sta_5600ps_area` | 7nm ASAP7 Global-Route 时序与面积签核 | ASAP7 RVT `SS/FF` 双角 `5600 ps`（OpenROAD Global-Route 金属绕线 RC 寄生估算 + `grt_overflow == 0`，IO delay 20%）下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps` 且映射硅片面积 `area_um2 <= 2600.0 um²` |

## 2. 多维参考锚定 PPA 计分公式

在全部 8 项硬门禁通过的前提下，获得基础分 $\text{base\_score} = 60.0$；剩余 $40.0$ 分以官方参考实现（锚点 `80.00` 分）为基准，综合以下 5 个实测物理与微架构维度（均为越小越好）计算归一化对数改进比 $z$：

| 优化维度 | 指标定义 | 权重 $w_i$ | 对数改进项 $d_i$ |
|---|---|---|---|
| 硅片面积 | `area_um2` | `0.30` | $\ln(\text{area}_{\text{ref}} / \text{area}_{\text{dut}})$ |
| 有效时钟周期 | $T_{\text{eff}} = \max(1.0,\; 5600.0 - \text{wns\_ps})$ | `0.25` | $\ln(T_{\text{eff,ref}} / T_{\text{eff,dut}})$ |
| 总功耗 | `power_mw` | `0.15` | $\ln(\text{power}_{\text{ref}} / \text{power}_{\text{dut}})$ |
| 整页完成周期 | `latency_cycles`（无反压整页总拍数） | `0.15` | $\ln(\text{lat}_{\text{ref}} / \text{lat}_{\text{dut}})$ |
| 全局绕线线长 | `wirelength_um` | `0.08` | $\ln(\text{wl}_{\text{ref}} / \text{wl}_{\text{dut}})$ |

$$
z = \frac{\sum_i w_i \, d_i}{\sum_i w_i}, \qquad
\text{Score} = \operatorname{round}\!\left(60.0 + \frac{40.0}{1 + e^{-2.0 \, z}},\; 2\right)
$$

- 与官方参考实现各维度持平时 $z = 0 \implies \text{Score} = 80.00$；
- 优于参考实现时严格单调递增逼近 `100.0`（无饱和截断），劣于参考实现但满足全部硬门禁时平滑落于 `(60.0, 80.0)`。

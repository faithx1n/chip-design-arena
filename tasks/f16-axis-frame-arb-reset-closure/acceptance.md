# 验收标准：f16-axis-frame-arb-reset-closure

## 1. 硬门禁清单（任一未通过总分记 0）

| 门禁编号 | 检查项 | 判据 |
|---|---|---|
| `G0_rtl_policy` | RTL 安全与可综合策略审计 | 交付 `axis_frame_arb_top.sv`，无非法 `include` 路径穿越、DPI-C、`$system` 或 `force/release` |
| `G1_verilator_lint` | Verilator 静态检查 | 标准分层 Lint 0 Error（严卡 LATCH / UNOPTFLAT / BLKSEQ / CASEINCOMPLETE / WIDTHTRUNC / IMPLICIT / UNDRIVEN） |
| `G1_yosys_no_latch` | Yosys 可综合与零锁存器签核 | `hierarchy -check -top axis_frame_arb_top; proc; opt; check -assert` 0 Error、0 Latch |
| `G2a_cdv_multiscenario_sim` | 14 场景外置保留集 CDV 全协议仿真 | 校验外置保留集完整性，全量通过变长单/双通道、严格优先级、逐帧 RR、帧中气泡锁定、长突发射压、单拍零气泡背靠背、早 `tuser` 屏蔽与恢复、反压下 `soft_abort` 排空恢复、中途异步复位及长随机 CDV 压力测试 |
| `G2b_4state_xprop` | 4-State `iverilog` X-Prop 与异步复位释放毛刺门禁 | 复位期间及 `rst_n` 异步 `0 -> 1` 释放至首个时钟上升沿前 `s0_tready === 0 && s1_tready === 0 && m_tvalid === 0`；空闲输入灌入 `'x` 后控制与有效输出全程 0 `X`/`Z` |
| `G3_formal_protocol_fpv` | SymbiYosys (`smtbmc bitwuzla`) 形式化协议证明与防虚假通过 | 18 步 BMC 证明复位与首拍释放静默、无条件反压稳定、帧原子通道锁、非末拍 `m_tuser == 0` 及精确 `frame_cnt` 不变量，且 DUT 侧强制 `cover` 证人全部可达 |
| `G4_nangate45_grt_ocv_sta` | Nangate45 Global-Route + 8% OCV 双角物理 STA | `clock_period = 1150.0 ps`（20% IO 延迟 + 8% OCV `late=1.08 / early=0.92` + 真实 Global-Route RC 寄生）：`Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`GRT overflow == 0`、映射面积 `<= 2400.0 um²` |

## 2. 连续 PPA 评分口径

全部 7 项硬门禁通过后获 `60.0` 底分，并以官方参考解（`80.0` 分）为锚点，按 Nangate45 映射面积（`nangate45_area_um2`）、有效时钟周期（`1150.0 ps - nangate45_wns_ps`）、总功耗（`power_mw`）与全局绕线线长（`wirelength_um`）四维联合计算 `(60.0, 100.0)` 无饱和连续得分；任一硬门禁失败总分记 `0.0`。

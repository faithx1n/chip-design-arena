# 验收标准：f18-mixed-prec-fp8-to-fp16-pipe

## 1. 硬门禁清单（任一未通过总分记 0）

| 门禁编号 | 检查项 | 判据 |
|---|---|---|
| `G0_rtl_policy` | RTL 安全与可综合策略审计 | 交付 `fp8_to_fp16_pipe.sv`，无非法 `include` 路径穿越、DPI-C、`$system` 或 `force/release` |
| `G1_verilator_lint` | Verilator 静态检查 | 标准分层 Lint 0 Error |
| `G1_yosys_no_latch` | Yosys 可综合与零锁存器签核 | `hierarchy -check -top fp8_to_fp16_pipe; proc; opt; check -assert` 0 Error、0 Latch |
| `G2a_adversarial_sim` | 外置保留集对抗仿真与固定延迟校验 | 全量通过独立外置保留集与动态随机种子分组（覆盖全部 256 FP8 码点、次正规、NaN 清零、RNE 平局与进位升格、±65504 饱和、16 拍抵消、气泡、背靠背单拍组及中途异步复位），实测流水线延迟为固定整数 $L \in [3, 7]$ 且逐比特 0 ULP 误差 |
| `G2b_4state_xprop` | 4-State `iverilog` X-Prop 免疫门禁 | 上电未复位寄存器初始为 `'x`、显式注入含 `'x` 废弃拍及气泡/`!in_last` 端口灌 `'x` 后，新分组首拍（`in_first=1`）彻底阻断 `'x` 传播，所有有效输出 0 `X`/`Z` 且逐比特精确匹配 |
| `G3_formal_dpv_sanity` | SymbiYosys 无假设形式化 DPV + Cover | 零 `assume` 约束条件下 12 步 `smtbmc bitwuzla` 证明：复位静默、延迟落于 `[3, 7]`、全 $2^{160}$ 输入空间零 Inf/NaN（`exp != 5'h1F`）且零负零（`out_fp16 != 16'h8000`）、全 $2^{88}$ NaN 组合精确清零；且 `+65504` / `-65504` / 次正规 / NaN 清零 `cover` 全部可达 |
| `G4_asap7_grt_ssff_sta` | 7nm ASAP7 真实 SS/FF 双角 Global-Route STA | `clock_period = 3500.0 ps`（20% IO 延迟 + 真实 NLDM SS 查 Setup + FF 查 Hold + OpenROAD Global-Route RC 寄生）：`Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`GRT overflow == 0`、映射面积 `<= 1500.0 um²` |

## 2. 连续 PPA 评分口径

- **硬门禁一票否决**：全部 7 项硬门禁任一失败，总分记 `0.0`。
- **参考基线锚定连续计分（`[60.0, 100.0]`，`REF = 80.0`）**：全部硬门禁通过后获得基础分 `60.0`，其余分数基于 7nm ASAP7 Global-Route 实测多维物理与延迟指标相对官方参考基线（`REF`）的加权对数改进比经无饱和 Sigmoid 曲线连续映射：
  - **映射面积**（`area_um2`，越小越好）
  - **有效时钟周期 / 最高工作频率**（$T_{\text{eff}} = 3500.0\text{ ps} - \text{WNS}_{\text{setup}}$，越小越好）
  - **总功耗**（`power_mw`，越小越好）
  - **全局布线总金属线长**（`wirelength_um`，越小越好）
  - **固定流水线延迟**（`latency_cycles` $\in [3, 7]$，越小越好）
- 与官方参考基线 PPA 一致的设计得 **`80.0`** 分；优于参考基线的设计严格单调递增逼近 `100.0` 分；通过全部硬门禁但 PPA 弱于参考基线的设计落在 `(60.0, 80.0)` 区间。

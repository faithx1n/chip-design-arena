# 双向追溯矩阵：f18-mixed-prec-fp8-to-fp16-pipe

| 条款 ID | 规格条款摘要 | 对应验收门禁 | 验证手段 |
|---|---|---|---|
| `SPEC-F18-01` | 顶层文件 `fp8_to_fp16_pipe.sv`、端口契约及编码安全策略 | `G0_rtl_policy`, `G1_verilator_lint` | RTL 安全策略静态审查 + Verilator 分层 Lint |
| `SPEC-F18-02` | 纯同步可综合实现，零推断锁存器与零组合环 | `G1_yosys_no_latch` | Yosys `proc; opt; check -assert; stat` |
| `SPEC-F18-03` | 全 256 码点 OCP FP8 E4M3FN 无损解码（含次正规与 `0x7F`/`0xFF` NaN 安全清零） | `G2a_adversarial_sim`, `G3_formal_dpv_sanity` | cocotb 全 256 码点分组覆盖 + `sby` 全 $2^{88}$ NaN 清零 DPV 证明 |
| `SPEC-F18-04` | 8 通道精确乘加与 1..16 拍无损累加（防大数加小数灾难性抵消） | `G2a_adversarial_sim` | cocotb 16 拍极限溢出组与大数正负抵消至次正规测试组 |
| `SPEC-F18-05` | 4-State `X`-Prop 免疫累加器初始化及闲置/非末拍 `'x` 隔离 | `G2b_4state_xprop` | `iverilog -g2012` 上电未复位 + 废弃拍 `'x` 投毒后无复位新分组校验 |
| `SPEC-F18-06` | 精确仿射缩放 `scale_q4_12 * acc + bias_q8_8` 与单次 IEEE-754 RNE 舍入 | `G2a_adversarial_sim` | cocotb 正规/次正规 RNE 平局向偶、尾数进位、次正规升格正规边界用例 |
| `SPEC-F18-07` | 溢出严格饱和至 `±65504`（`0x7BFF`/`0xFBFF`），永不输出 Inf/NaN 或 `-0.0` | `G2a_adversarial_sim`, `G3_formal_dpv_sanity` | cocotb `±65520` 边界与极限 16 拍饱和用例 + `sby` 无假设全空间防 Inf/NaN/-0.0 证明 |
| `SPEC-F18-08` | 有界固定流水线延迟 $L \in [3, 7]$、连续背靠背单拍组及中途异步复位清零 | `G2a_adversarial_sim`, `G3_formal_dpv_sanity` | 事务级有界延迟窗口（`[3, 7]` 拍）固定延迟断言 + 中途异步复位零残留校验 + `sby` 延迟窗口断言 |
| `SPEC-F18-09` | 7nm ASAP7 真实 SS/FF 双角 Global-Route 时序、0 拥塞溢出、面积收敛与多维 PPA 评估 | `G4_asap7_grt_ssff_sta` | OpenROAD GRT + OpenSTA `3500.0 ps` 真实 SS Setup / FF Hold 签核与参考基线锚定连续 PPA 计分（`[60, 100]`, `REF = 80.0`） |

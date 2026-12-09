# 追溯矩阵：c19-aes128-gcm-stream-engine

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3 端口定义与 §4.2 异步低有效复位无 X/Z | Verilator Lint、Yosys 综合与 Icarus 4-State 复位及全程 X-Prop 检查 | G1, G2b |
| §4.1 NIST SP 800-38D Test Cases 1/2/3/4 逐比特等价 | `nist_tc1_empty`、`nist_tc2_zero_pt`、`nist_tc3_4blk`、`nist_tc4_aad_pt` 向量比对 | G2a |
| §4.1 零 AAD、纯 GMAC 与多块 AAD+PT 边界组合 | 外置保留集 `gmac_only`、`multi_aad_pt` 及动态种子随机向量测试 | G2a |
| §4.1 密文进 GHASH 与 `inc_32` 计数器语义 | 多块密文认证与大块数连续 CTR 加密测试 | G2a |
| §4.2 背靠背切换密钥零状态泄漏 | 连续无复位多密钥/多 IV 会话背靠背测试 | G2a |
| §4.2 激进反压稳定契约（`!m_tready` / `!tag_ready` / 气泡 `s_tvalid`） | 长拍冻结反压 + 伪随机反压下输出稳定性断言 | G2a |
| §4.2 运行途中异步复位恢复 | 会话加密中途拉低 `rst_n` 后重新发起完整会话测试 | G2a |
| §4.3 块吞吐约束与 ASAP7 7nm SS/FF GRT-STA | 无反压块周期率门禁（`<= 40.0 cyc/block`）与 ASAP7 SS/FF GRT-STA（Setup/Hold/Area/Overflow） | G2a, G4 |

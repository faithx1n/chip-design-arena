# 双向追溯矩阵：f13-fa3-mac-softmax-pingpong

| 条款 ID | 规格条款摘要 | 对应验收检查项 | 验证方法 |
|---|---|---|---|
| `SPEC-F13-01` | 顶层接口 `fa3_group_engine` 与编码安全约束 | `G0_rtl_policy`, `G1_verilator_lint` | RTL 安全策略检查 + 标准分层 Verilator Lint |
| `SPEC-F13-02` | 纯同步可综合实现，禁止推断锁存器或组合环 | `G1_yosys_no_latch` | Yosys `proc; flatten; opt; check -assert; stat` 0 Latch |
| `SPEC-F13-03` | 16 组 × 3 tile 输出逐比特等价单组基线算术定义 | `G2_bit_exact_sim` | cocotb 多分布（随机/离群/全负/全零）逐拍比对 |
| `SPEC-F13-04` | 支持无复位背靠背 `start` 及实时读取更新后的外挂 SRAM | `G2_bit_exact_sim` | cocotb 连续多页动态刷新外挂 SRAM 测试 |
| `SPEC-F13-05` | AXI4-Stream `m_o_tvalid && !m_o_tready` 反压零丢拍、信号稳定 | `G2_bit_exact_sim`, `G3_formal_safety` | cocotb 长反压阻塞测试 + `sby` 反压稳定性断言 |
| `SPEC-F13-06` | 外挂 `q_sram` / `kv_nr_sram` 读使能有效时地址严格不越界 | `G3_formal_safety` | `sby` BMC 验证 `q_rd_addr[2:0] <= 4` 且 `nr_rd_addr <= 23` |
| `SPEC-F13-07` | 禁止新增宽位宽 MAC 乘法器或片内复制全量存储阵列 | `G4_resource_budget` | Yosys 宽位宽 `$mul <= 5` 且 `abc` 总门数增幅 `<= +2.0%` |
| `SPEC-F13-08` | 高吞吐微架构重构消除异构单元空闲周期 | `G4_latency_reduction` | cocotb 实测无反压整页周期降幅 `>= 21.0%` |
| `SPEC-F13-09` | ASAP7 7nm 双角全局绕线 STA 物理签核与多维参考锚定评分 | `G4_asap7_grt_sta_5600ps_area` | OpenROAD Global-Route STA（`5600 ps` `SS/FF`、`0` 拥塞溢出、`area <= 2600 um²`）+ 多维 Sigmoid PPA 计分 |

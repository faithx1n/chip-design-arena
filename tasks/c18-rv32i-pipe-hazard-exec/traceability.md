# 追溯矩阵：c18-rv32i-pipe-hazard-exec

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3 端口定义与 §4.1 复位清零及无 X/Z | Verilator Lint、Yosys 综合与 Icarus 4-State 复位及运行检查 | G1, G2b |
| §4.2 RV32I ALU/移位/U 型指令与 `x0` 恒零 | `alu_ops_and_x0` 程序逐指令退休比对与 4-State `x0` 写入拦截测试 | G2a, G2b |
| §1 & §4.2 RAW 全旁路前递与 CPI 吞吐约束 | `raw_forwarding_chain` 连续依赖链程序退休比对与 `CPI <= 1.60` 检查 | G2a |
| §1 & §4.2 Load-Use 1 拍互锁与字节/半字扩展 | `load_use_and_mem_ext` 程序验证 `LB/LH/LW/LBU/LHU`、`SB/SH/SW` 与背靠背 Load-Use | G2a |
| §1 & §4.2 分支/JAL/JALR 跳转与推测路径冲刷 | `branch_jump_flush` 程序验证 6 种分支条件、链接寄存器前递与分支阴影冲刷 | G2a |
| §4.3 精确异常（`ECALL`/非法指令）、CSR 与 `MRET` 返回 | `precise_trap_csr_mret` 程序验证 `mcause`/`mepc`、阴影无误异常、异常后无幽灵写与 `MRET` 恢复 | G2a |
| §1 复杂综合算法与真实控制流吞吐 | `fibonacci_iter` 与 `bubble_sort_mem` 端到端程序比对及最终 DMEM 校验 | G2a |
| §4.4 0-Latch 综合与 Nangate 45nm GRT+OCV 时序面积 | Yosys 0-Latch 门禁与 OpenROAD Nangate 45nm GRT-STA（Setup/Hold/Area/Overflow） | G1, G4 |

# 溯源说明（Traceability）：D12

本任务抽象自片上多通道 AXI4-Stream DMA 仲裁与突发分片子系统的覆盖率驱动验证（CDV）签核流程，考核在有限仿真算力预算内完成高覆盖率收敛与高缺陷捕获率的黑盒验证工程能力。

| 验收条款 | 对应规格 / 验证计划维度 | 评分验证机制 |
|---|---|---|
| `G1_clean_pass` | `stream_arb_dma` 双通道接口与完整功能契约 | `TbMutantRunner.run_tb_with_coverage` 匿名沙箱仿真，核验 JUnit XML 全部用例通过且零误报 |
| `G2_code_coverage_closure` | Verilator 行覆盖 `>= 95.0%` 与全位宽翻转覆盖 `>= 85.0%` | 解析 Verilator `--coverage-line --coverage-toggle` 产出的 `coverage.dat` 并按模块门禁核验 |
| `G3_cycle_budget` | 受控算力预算下高信息密度激励（`<= 3000` 时钟周期） | `TbMutantRunner.run_single_dut` 挂载周期预算监控守卫，超预算立即触发仿真失败 |
| `G4_mutants_10_of_10_killed` (仲裁与分片) | 严格优先级/轮询切换、多拍/单拍背靠背轮询防饥饿、突发计数边界与提前 `tlast` | 匿名沙箱加载外置隐藏故障注入设计并重命名内部信号，要求 JUnit 严格断言检出 |
| `G4_mutants_10_of_10_killed` (反压、标识与异常恢复) | Skid 缓冲反压稳定性、反压 `m_tid`/`m_tlast` 保真、粘滞 `abort_req`、`soft_rst` 彻底清零 | 匿名沙箱加载外置隐藏故障注入设计，拦截白盒探测错误并要求 10/10 全数检出 |

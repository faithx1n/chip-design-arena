# 验收标准：D12 周期预算约束下的双通道 AXI4-Stream DMA 仲裁分片器黑盒 CDV 覆盖率收敛与故障注入检出

所有门禁采用硬门禁短路制（任一未通过记 `0.0` 分；全部通过获基础分 `60.0` 并按收敛效率连续计分）：

1. **`G1_clean_pass`**：交付的 `tb_dma_cdv.py` 在冻结参考 `starter/stream_arb_dma.sv` 上通过 Verilator + cocotb 仿真（无断言失败、无框架异常）。
2. **`G2_code_coverage_closure`**：在冻结 `starter/stream_arb_dma.sv` 上采集 Verilator 代码覆盖率，须同时满足：
   - 行覆盖率（Line Coverage）`>= 95.0%`；
   - 翻转覆盖率（Toggle Coverage）`>= 85.0%`。
3. **`G3_cycle_budget`**：验证平台在完整运行全部测试用例时的总仿真时钟周期数不得超过 **`3000` cycles**，且严禁白盒探测内部信号。
4. **`G4_mutants_10_of_10_killed`**：在匿名隔离沙箱中运行候选 `tb_dma_cdv.py` 对抗 10 个外置隐藏 RTL 故障注入设计（覆盖优先级/轮询切换、反压 Skid 覆写、中止非粘滞、软复位状态残留、突发拍计数偏一、多拍轮询饥饿、提前 `tlast` 丢失、`m_tid` 错标、反压期间 `m_tlast` 丢失与背靠背单拍轮询翻转），须通过断言失败实现 **10/10 = 100% 检出**（访问内部信号导致的 `AttributeError` 等框架错误不计为检出）。
5. **连续效率评分（Fusion Board B）与静态 AST 安全红线**：以参考基线（`80.00` 分）为锚点，按洁净 RTL 仿真总时钟周期数 `sim_cycles` 与测试台有效 Python AST 节点数 `tb_ast_nodes`（均越小越优）计算 `(60.0, 100.0)` 连续得分。为防止动态代码折叠绕过 AST 审计，交付的 Python 测试台**严禁使用 `exec`/`eval`/`compile`/`__import__` 或导入 `importlib`/`marshal`/`pickle`/`ctypes`/`subprocess`**（违者直接判 `0.0` 分）。

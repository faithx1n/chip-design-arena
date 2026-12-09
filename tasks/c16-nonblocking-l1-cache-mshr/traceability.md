# 双向追溯矩阵：C16（2-Way 非阻塞 L1 数据缓存与 2 项 MSHR）

| 规格条款 | 验收门禁 | 验证方法 | 对应测试项 |
|---|---|---|---|
| `task.md §3` 顶层端口清单与安全规范 | G0 策略与静态检查 | `RtlRunner` 策略审计 + Verilator 分层 Lint | `G0_rtl_policy` / `G1_verilator_lint` |
| `task.md §4.4` 可综合且零锁存器 | G1 综合门禁 | Yosys 综合与 `$dlatch` 检查 | `G1_yosys_synth_no_latch` |
| `task.md §4.1` Hit-Under-Miss 非阻塞响应 | G2 功能与非阻塞仿真 | 1 笔未决读缺失期间发起缓存命中请求并断言先于 `mem_resp` 返回 | `G2_nonblocking_mshr_sim` (Hit-Under-Miss) |
| `task.md §4.1` Miss-Under-Miss 与下级乱序回填 | G2 功能与非阻塞仿真 | 并发分配 2 项 MSHR 并按乱序 `mem_resp_id` 返回验证数据/ID 对齐 | `G2_nonblocking_mshr_sim` (Miss-Under-Miss & OoO) |
| `task.md §4.2` Write-Allocate 字节掩码合并与 LRU 脏行逐出写回 | G2 数据一致性仿真 | `wstrb` 局部写合并 + 3-way 冲突触发脏牺牲行经 `mem_req_we=1` 写回 | `G2_nonblocking_mshr_sim` (WB & Write-Allocate) |
| `task.md §4.3` 反压握手稳定性与中途异步复位恢复 | G2 协议与复位仿真 | 随机 `cpu_resp_ready`/`mem_req_ready` 反压保持 + 中途复位零残留 | `G2_nonblocking_mshr_sim` (Backpressure & Reset) |
| `task.md §4.4` 45nm Nangate45 时序与面积签核 | G4 物理签核 | `StaRunner` OpenSTA / GRT-STA 时序与面积预算门禁 | `G4_nangate45_sta` |

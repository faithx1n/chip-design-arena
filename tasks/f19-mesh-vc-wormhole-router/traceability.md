# 双向追溯矩阵：F19（2D-Mesh 5 端口 × 2-VC 信用流控虫洞 NoC 路由器）

| 规格条款 | 验收门禁 | 验证方法 | 对应测试项 |
|---|---|---|---|
| `task.md §3` 顶层扁平端口清单与安全规范 | G0/G1 策略与静态检查 | `RtlRunner` 策略审计 + Verilator 分层 Lint | `G0_rtl_policy` / `G1_verilator_lint` |
| `task.md §4.4` 纯可综合且零锁存器 | G1 综合门禁 | Yosys 展平综合与 `$dlatch` 检查 | `G1_yosys_no_latch` |
| `task.md §2.1 & §2.2` 维序 XY 路由与 HEAD 锁存体/尾微片转发 | G2a 流量仿真 + G3 形式验证 | Uniform 4×4 与 Transpose 边角流量（BODY/TAIL 携带扰动坐标位）+ SBY XY 断言 | `G2a_noc_traffic_sim` / `G3_formal_credit_fpv` |
| `task.md §4.1` 多微片包虫洞原子性与无交织 | G2a 流量仿真 | Hotspot-to-Local 5 端口并发多微片包汇聚至同一输出 VC 校验逐微片完整度 | `G2a_noc_traffic_sim` (hotspot_to_local) |
| `task.md §4.2` 跨虚通道零队头阻塞（Zero HOL Blocking） | G2a 流量仿真 | 冻结 `(PORT_E, VC0)` 全部下游信用后，断言同输入端口 `VC1` 12 笔包全数绕行完成 | `G2a_noc_traffic_sim` (hol_vc_bypass) |
| `task.md §4.2` 严格信用守恒（下游占用 `<= 4`、上游不虚增） | G2a 流量仿真 + G3 形式验证 | Credit-Zero 25 拍停顿恢复压力测试 + SBY BMC 信用上界与守恒证明 | `G2a_noc_traffic_sim` / `G3_formal_credit_fpv` |
| `task.md §4.3` 公平轮询防饥饿、中途异步复位与 4-state 零 X | G2a + G2b 仿真 | Hotspot 端口完成度公平门禁 + 锁存中段异步复位恢复 + Icarus 4-state X-Prop | `G2a_noc_traffic_sim` / `G2b_4state_xprop` |
| `task.md §4.4` 7nm ASAP7 Global-Route 双角时序与面积签核 | G4 物理签核 | `StaRunner` OpenROAD GRT + 真实 SS/FF 双角 STA 与面积预算检查 | `G4_asap7_grt_ssff_sta` |

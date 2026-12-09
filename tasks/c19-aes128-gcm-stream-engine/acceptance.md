# 验收标准：c19-aes128-gcm-stream-engine

| 门禁 | 工具与检查 | 通过判据 |
|---|---|---|
| G0 Policy | RTL 安全策略检查 | 无禁止路径穿越、无 DPI-C / `$system` / `force` |
| G1 Lint | `verilator --lint-only`（标准分层契约） | 退出码 0，0 致命硬件告警 |
| G1 Synth | `yosys` 综合 + `check -assert` | 0 Latch，0 多驱动/组合环 |
| G2a NIST GCM | Verilator + cocotb 外置 NIST SP 800-38D 向量集 + 反压/背靠背/途中复位验证 | 全部 NIST 向量及多块随机向量密文与 128-bit Tag 逐比特精确匹配，反压零违例，无反压吞吐 `<= 40.0 cyc/block` |
| G2b X-Prop | Icarus Verilog (`iverilog -g2012`) 4-State 仿真 | 复位、流式传输与标签输出全程 0 `X/Z`，密文与 Tag 精确匹配 |
| G4 GRT-STA | ASAP7 7nm OpenROAD Global-Route 真实 SS/FF 双角 STA 与多维连续 PPA 评分 | `clk = 4500.0 ps` 下 `SS Setup WNS >= 0.0 ps`、`FF Hold WNS >= 0.0 ps`、`grt_overflow == 0`、面积 `<= 3600.0 um²`；硬门禁全通过后按面积、SS 有效周期、功耗、全局绕线线长与每块周期数相对参考锚点（`80.0` 分）计算 `(60, 100)` 连续得分 |

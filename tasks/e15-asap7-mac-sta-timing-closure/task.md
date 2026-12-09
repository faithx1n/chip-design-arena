# 任务 E15：7nm ASAP7 双角（SS/FF）MAC 归约与缩放饱和单元 Global-Route STA 时序与面积收敛

## 1. 背景与目标

`starter/fp_mac_reduce_unit.sv` 实现了一个 4 路有符号 12-bit 乘加归约 + 无符号 Q2.8 仿射缩放舍入 + 有符号 16-bit 饱和单元。该基线实现功能完全正确，但在 **ASAP7 7nm 真实 SS/FF 双角标准单元库** 下跑 `1720 ps`（`581 MHz`，OpenROAD Global-Route 金属绕线 RC 估算 + 0 拥塞溢出）静态时序分析时存在超过 `-400 ps` 的严重 Setup 时序违例，无法满足流片签核要求。

请在不改变顶层端口和逐比特算术语义的前提下，自主重构 `fp_mac_reduce_unit.sv`（交付至工作目录根下），在满足有界流水延迟（`2..6` 拍）、连续背靠背吞吐、随机气泡与异步复位语义的同时，实现 **ASAP7 7nm `1720 ps`（SS/FF 双角 GRT-STA）时序收敛（`Setup/Hold WNS >= 0 ps`）与硅片面积控制（`<= 680.0 um²`）**，并尽可能优化多维物理 PPA 指标。

## 2. 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **顶层端口** | 模块名 `fp_mac_reduce_unit` 及全部端口名称、方向与位宽（见 `starter/fp_mac_reduce_unit.sv`） | 内部微架构、算术实现结构与流水线级间均衡方式 |
| **算术与流控语义** | 100% 逐比特等价于 `starter/fp_mac_reduce_unit.sv`；支持连续每拍 `in_valid=1`（吞吐率 1 result/cycle）与任意 `in_valid=0` 气泡；每次 `in_valid=1` 须在固定有界延迟 `2..6` 拍后按序拉高 `out_valid`；`rst_n=0` 时 `out_valid=0`，中途异步复位不得泄漏旧事务 | 精确流水深度（`2..6` 拍内任选恒定拍数） |
| **物理与时序签核** | ASAP7 7nm `SS/FF` 双角 `1720 ps`（OpenROAD Global-Route 金属绕线 RC 估算 + `0 GRT overflow`，IO delay 20%）下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps`、硅片映射面积 `<= 680.0 um²`；0 Latch、0 多驱动 | — |

### 多角物理签核与连续 PPA 口径

- **签核模式**：OpenROAD Global-Route 寄生估算 STA（`0 GRT overflow`） + ASAP7 7nm 真实双角（`SS` 查 Setup + `FF` 查 Hold）；
- **硬门禁**：`clk = 1720 ps` 下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps`、`grt_overflow == 0`、映射面积 `<= 680.0 um²`；任一硬门禁未通过总分记 `0`；
- **连续 PPA 评分**：通过全部硬门禁后获得底分 `60.0`，并综合实测硅片面积（`area_um2`）、有效时钟周期（`T_eff = clock_period_ps - wns_ps`）、总功耗（`power_mw`）与全局绕线总金属线长（`wirelength_um`）按参考锚点无饱和曲线计算 `(60.0, 100.0)` 连续得分（各维度越小得分越高）。

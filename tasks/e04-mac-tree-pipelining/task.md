# 任务 E04：16 通道 8x8 MAC 规约树深度流水线平衡重构

## 1. 背景与目标

在注意力计算与矩阵乘加速器的时序收敛中，将 16 通道 `int8 × int8` 乘积、4 级规约加法树与偏置加法压缩在同一时钟周期内，会产生极长的组合逻辑关键路径（高逻辑级数），导致高频时钟下严重的 Setup 违例。

本题提供一份功能正确但单周期组合深度过大的基线 `starter/mac16_tree.sv`。你需要在**保持顶层端口签名完全不变、计算结果逐比特精确一致**的前提下，将其重构为均衡的多级流水线（固定延迟 `1 <= L <= 5` 拍，满流后每拍吐出 1 个有效结果），使 Yosys 综合后的最长组合逻辑拓扑路径深度（`ltp`）较 `starter/` 基线**至少降低 45%**。

## 2. 端口与功能规格（固定）

```systemverilog
module mac16_tree (
    input  logic                clk,
    input  logic                rst_n,
    input  logic                valid_in,
    input  logic [16*8-1:0]     a_vec,    // 16 路 signed int8，第 i 路为 $signed(a_vec[i*8 +: 8])
    input  logic [16*8-1:0]     b_vec,    // 16 路 signed int8，第 i 路为 $signed(b_vec[i*8 +: 8])
    input  logic signed [19:0]  bias_in,  // signed 20-bit 偏置
    output logic                valid_out,
    output logic signed [20:0]  sum_out   // 精确结果：bias_in + sum_{i=0..15}(a[i] * b[i])
);
```

- **复位行为**：异步低有效复位 `rst_n == 0` 时，`valid_out` 必须清零；
- **固定流水延迟与吞吐**：从 `valid_in` 拉高到对应 `valid_out` 拉高的固定延迟 `L` 必须满足 `1 <= L <= 5` 拍；支持连续背靠背（每拍 1 组输入，满流后每拍 1 个输出）以及任意气泡间隔（`valid_in = 0` 时对应延迟后的 `valid_out = 0`）；
- **精确数值**：每次 `valid_out == 1` 时，`sum_out` 与参考公式 `bias_in + sum_{i=0..15} (a[i] * b[i])` 逐比特一致（0 LSB 误差）。

## 3. 验收与时序门禁

1. **G1 静态签核**：通过标准分层 Verilator Lint（`0 Error`），`yosys` 综合 0 latch、0 check problems；
2. **G2 功能与吞吐等价**：cocotb 验证背靠背全吞吐流、带气泡稀疏流、极值边界（全 `-128 × -128`、全 `-128 × 127`、偏置极值）与随机激励，固定延迟 `<= 5` 拍且 100% 逐比特精确；
3. **G4 逻辑深度与 Nangate45 45nm Global-Route STA 双签核**：
   - 在统一 Yosys 门级映射流程下，最长组合逻辑拓扑路径深度 `ltp -noff` 相对 `starter/mac16_tree.sv` 下降 **>= 45%**；
   - 在 **Nangate45 45nm 标准单元库** `2000 ps`（`500 MHz`，IO delay 20%，OpenROAD Global-Route + 8% OCV 双角）签核下，`Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps`、`0 GRT overflow` 且映射硅片面积 **`<= 16500.0 um²`**。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `mac16_tree.sv`（顶层模块 `mac16_tree`）的端口清单、协议握手语义、复位行为、可综合 0-Latch 与物理/时序硬门禁 | 内部微架构、流水线切分、组合逻辑结构、状态编码与局部 PPA 权衡（满足规格延迟/面积/时序预算即可） |

### 多角物理签核与连续 PPA 口径

- **签核模式**：OpenROAD Global-Route 寄生估算 STA（`0 GRT overflow`） + NANGATE45 8% OCV Min/Max 降额（`late=1.08` 查 Setup / `early=0.92` 查 Hold）；
- **硬门禁**：`ltp -noff` 降幅 `>= 45%`，且 `clk = 2000 ps` 下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`TNS == 0.0 ps`、`0 GRT overflow`、映射面积 `<= 16500.0 um²`；任一硬门禁未通过总分记 `0`；
- **连续 PPA 评分**：通过全部硬门禁后，获得底分 `60.0`，并围绕基准锚点（`80.0` 分）综合评估 **Nangate45 映射面积**、**有效时钟周期（`2000.0 ps - Setup WNS`）**、**总功耗** 与 **Yosys `ltp -noff` 最长拓扑逻辑深度** 四项越小越好指标，按无饱和对数-Sigmoid 曲线映射至 `(60.0, 100.0)` 连续区间。

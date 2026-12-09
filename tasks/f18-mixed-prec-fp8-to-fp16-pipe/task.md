# 任务 F18：8 通道 OCP FP8 E4M3FN 反量化、X-Prop 免疫流式累加、仿射缩放至 IEEE-754 FP16 RNE 饱和流水线

## 1. 背景与设计目标

现代低精度张量核心与数字信号处理单元广泛采用混合精度数据通路：前端以 **OCP FP8 E4M3FN** 吞吐权重与激活，中间以高精度无损定点完成多拍向量点积累加（严防灾难性抵消与 4-state `X` 态污染），末端经仿射缩放与偏置（`scale * acc + bias`）精确舍入打包为 **IEEE-754 binary16（FP16）** 输出。

请从零实现可综合的 SystemVerilog 流水线顶层模块 `fp8_to_fp16_pipe`（交付文件 `fp8_to_fp16_pipe.sv`），完成从比特级精确混合精度算术、4-state X-Prop 免疫、无假设形式化 DPV 安全证明到 7nm ASAP7 真实 SS/FF 双角 Global-Route STA 物理收敛的全链路闭环。

## 2. 端口清单

```systemverilog
module fp8_to_fp16_pipe (
    input  logic               clk,
    input  logic               rst_n,         // 低有效异步复位

    // 8 通道 OCP FP8 E4M3FN 流式点积分组输入
    input  logic               in_valid,
    input  logic               in_first,      // 1 表示新分组首拍（每组 1..16 拍）
    input  logic               in_last,       // 1 表示分组末拍（触发一笔 FP16 输出；单拍组同时为 1）
    input  logic [63:0]        a_fp8,         // 8 通道：lane i = a_fp8[8*i +: 8]
    input  logic [63:0]        b_fp8,         // 8 通道：lane i = b_fp8[8*i +: 8]
    input  logic signed [15:0] scale_q4_12,   // 有符号 Q4.12 仿射缩放因子（实值 = scale_q4_12 / 2^12），于 in_last 拍采样
    input  logic signed [15:0] bias_q8_8,     // 有符号 Q8.8 仿射偏置（实值 = bias_q8_8 / 2^8），于 in_last 拍采样

    // IEEE-754 FP16 流式输出（每笔 in_valid && in_last 产生 1 拍 out_valid）
    output logic               out_valid,
    output logic [15:0]        out_fp16       // IEEE-754 binary16 RNE 舍入，饱和至 ±65504
);
```

## 3. 精确算术与时序契约

### 3.1 OCP FP8 E4M3FN 无损解码（全部 256 码点）

对每个通道 $i \in \{0,\dots,7\}$ 的 8-bit 编码 $x = \{s, e[3:0], m[2:0]\}$，定义其精确有符号整数表示 $\text{q9}(x) = \text{real}(x) \times 2^9$：
- **NaN（`e == 4'd15 && m == 3'd7`，即 `8'h7F` 与 `8'hFF`）**：安全清零，$\text{q9}(x) = 0$；
- **零与次正规数（`e == 4'd0`）**：幅值 $\text{mag} = m$（即 $m \times 2^{-9}$），$\text{q9}(x) = (-1)^s \cdot \text{mag}$（故 `8'h80` 对应 `0`）；
- **正规数（其余码点，含最大有限数 `8'h7E` = $+448.0$）**：幅值 $\text{mag} = (8 + m) \ll (e - 1)$，$\text{q9}(x) = (-1)^s \cdot \text{mag}$。

### 3.2 精确 8 通道点积与 4-State X-Prop 免疫流式累加

1. **单拍精确点积（缩放因子 $2^{18}$）**：
   $$\text{beat\_dot}[t] = \sum_{i=0}^{7} \text{q9}(a_i[t]) \times \text{q9}(b_i[t])$$
2. **多拍分组无损累加（每组 $L \in [1, 16]$ 拍）**：
   - 当 `in_valid == 1'b1` 且 `in_first == 1'b1` 时，当前拍点积直接作为新累加初值（严格旁路历史累加寄存器）；
   - 当 `in_valid == 1'b1` 且 `in_first == 1'b0` 时，将当前拍点积无损累加至本组累计和；
   - 当 `in_valid == 1'b0`（上游气泡）时，保持当前分组累加状态不变；
   - 全程在精确有符号整数域累加（16 拍 × 8 通道最大绝对值 $16 \times 8 \times 448^2 \times 2^{18} < 2^{43}$，在 44-bit 有符号域内零溢出、零中间舍入，绝不允许大数加小数后发生灾难性抵消截断）。
3. **4-State X-Prop 红线**：
   - 当上电未初始化或前置废弃拍导致累加状态含 `'x` 时，新分组首拍（`in_valid && in_first`）必须彻底阻断历史 `'x` 传播（禁止任何在 4-state 下会产生 `0 * X = X` 的算术清零写法）；
   - 当 `in_valid == 1'b0` 期间数据端口为 `'x`，或 `!in_last` 期间 `scale_q4_12`/`bias_q8_8` 为 `'x` 时，均不得污染有效输出。

### 3.3 精确仿射缩放与 IEEE-754 FP16 RNE 饱和打包

当分组末拍（`in_valid && in_last`）完成累加得到本组精确累计和 $\text{acc}$（缩放因子 $2^{18}$）后，采样该拍的 `scale_q4_12` 与 `bias_q8_8`，定义精确实数结果 $y = y_{\text{q30}} / 2^{30}$：

$$y_{\text{q30}} = \text{acc} \times \text{scale\_q4\_12} + (\text{bias\_q8\_8} \ll 22)$$

将其按**单次精确 IEEE-754 binary16 就近偶数舍入（RNE）+ 饱和**转换为 `out_fp16[15:0]`（设 $s = (y_{\text{q30}} < 0)$，$M = |y_{\text{q30}}|$）：
- **精确零与下溢归零**：若 $M = 0$，或 RNE 舍入后幅值为 $0$（即 $M \le 2^5$，对应 $|y| \le 2^{-25}$），输出规范正零 **`16'h0000`**（永不输出 `-0.0` `16'h8000`）；
- **饱和裁剪（零 Inf / 零 NaN）**：若 $|y| \ge 65520.0$（即 $M \ge 65520 \times 2^{30}$）或 RNE 尾数进位导致指数达到 `31`，强制饱和至 **`16'h7BFF`（$+65504.0$）** 或 **`16'hFBFF`（$-65504.0$）**，任何合法输入组合均严禁产生 `exp == 5'h1F`（Inf/NaN）；
- **次正规数（$2^5 < M < 2^{16}$，即 $2^{-25} < |y| < 2^{-14}$）**：按位权 $2^{-24}$ 做精确 RNE 舍入；若 10-bit 尾数进位溢出，升格为最小正规数 `{s, 5'd1, 10'd0}`（$\pm 2^{-14}$）；
- **正规数（$2^{16} \le M < 65520 \times 2^{30}$）**：归一化后提取 10-bit 尾数与精确 Guard / Sticky 位做 RNE 舍入（平局向偶数舍入），尾数进位时指数加 `1`（若达 `31` 则饱和至 $\pm 65504.0$）。

### 3.4 流水线延迟与复位契约

1. **有界固定流水线延迟**：从任意分组末拍 `in_valid && in_last` 采样上升沿到对应 `out_valid == 1'b1` 输出上升沿的延迟 $L$ 必须为**固定整数周期**且满足 $L \in [3, 7]$。
2. **吞吐与中途复位**：支持连续无气泡背靠背分组（含连续单拍组 `in_first == 1 && in_last == 1`）及任意周期 `in_valid == 0` 气泡；当 `rst_n == 1'b0`（含中途异步复位）时，立即清零 `out_valid` 与全部流水级有效位，复位撤离后无残留伪造输出。

## 4. 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **顶层与交付契约** | 文件名 `fp8_to_fp16_pipe.sv`、顶层模块名 `fp8_to_fp16_pipe` 及第 2 节全部端口名、方向与位宽 | 内部流水线级数切分（$L \in [3, 7]$ 内任选固定整数周期）、内部数据通路组织与子模块划分 |
| **算术与验证红线** | 全 256 码点 OCP FP8 精确解码、NaN 清零、44-bit 无损累加、4-State X-Prop 免疫、单次精确 RNE + ±65504 饱和（零 Inf/NaN/负零）、0-Latch 可综合 | 满足逐比特精确算术与 4-State X-Prop 免疫前提下的微架构实现及面积、时序、功耗、线长与延迟权衡 |
| **物理签核硬门禁** | 7nm ASAP7 真实 SS（Setup）+ FF（Hold）双角 Global-Route STA：`clock = 3500.0 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`GRT overflow == 0`、映射面积 `<= 1500.0 um²` | 满足全部硬门禁后的连续多维 PPA 优化（计分区间 `[60, 100]`，官方参考基线锚定 `80.0` 分） |

## 5. 公开冒烟样例

公开冒烟用例见 `public/smoke_case.json`。正式评测将采用独立外置保留集（覆盖全部 256 FP8 码点、次正规、NaN 清零、RNE 平局与进位升格、$\pm 65504$ 饱和、16 拍灾难性抵消、气泡与中途异步复位）、4-State `iverilog` X-Prop 投毒验证、无假设形式化 DPV 安全证明及 7nm ASAP7 真实 SS/FF Global-Route 物理签核。

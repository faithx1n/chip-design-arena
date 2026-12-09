# 任务 C02：1M 上下文 RoPE 相位精确约简至 Q0.16 硬件单元 RTL

## 1. 目标

实现可综合的 SystemVerilog 模块 `rope_phase_unit`，面向 1M 上下文（`pos ∈ [0, 1048575]`）的 RoPE 位置编码相位计算：将输入的 20-bit token 位置 `pos` 与 IEEE-754 binary32 非负角频率 `freq_fp32`（单位 `rad/token`）直接约简为归一化分数圈数 `turn_q16 = frac(pos * freq / (2*pi))`（无符号 `Q0.16` 定点，`1 LSB = 2*pi/65536 rad ≈ 9.587e-5 rad`），彻底避免先做 FP32 `pos * freq` 乘法导致的 1M 上下文相位坍塌（`task.md §6.5`）。

## 2. 固定与放开

| 固定 | 放开 |
|---|---|
| 文件名 `rope_phase_unit.sv`、模块名 `rope_phase_unit` 与端口清单 | 内部流水线级数（`in_valid -> out_valid` 固定延迟 `1..8` 拍） |
| 全量程圆周误差 `< 2 LSB`（`< 2e-4 rad`），涵盖 YaRN 与未见 `theta=500000` 频率 | `1/(2*pi)` 定点近似位宽与乘法器拆分架构 |

## 3. 端口清单

```systemverilog
module rope_phase_unit (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        in_valid,
    input  logic [19:0] pos,         // 无符号 token 位置 0 .. 1,048,575
    input  logic [31:0] freq_fp32,   // IEEE-754 binary32 非负角频率 f >= 0 (rad/token)
    output logic        out_valid,
    output logic [15:0] turn_q16     // 无符号 Q0.16 分数圈数 frac(pos * f / (2*pi)) * 2^16 mod 2^16
);
```

## 4. 精确功能语义

- **复位语义**：低有效异步复位 `rst_n == 1'b0` 时，`out_valid` 必须清零，流水线有效位清零。
- **输入处理**：
  - `freq_fp32` 为标准 IEEE-754 binary32 编码：`sign = freq_fp32[31]`，`exp = freq_fp32[30:23]`，`mant = freq_fp32[22:0]`。
  - 若 `sign == 1'b1`、`exp == 8'd0`（零或极小次正规数）或 `exp == 8'hFF`（Inf/NaN），输出 `turn_q16 = 16'd0`。
  - 对正规非负角频率 `f = (1 + mant/2^23) * 2^(exp - 127)`，计算真实分数圈数：
    `turn = (pos * f / (2*pi)) mod 1.0`
    并量化至无符号 16-bit `Q0.16`（循环模 `65536`）。
- **高精度要求（抗 FP32 相位坍塌）**：
  - 严禁以 FP32 精度先计算 `pos * f` 再取模（在 `pos = 1,000,000`、`f = 1.0` 时 FP32 尾数仅剩 ~3-bit 小数精度，误差超过 `0.1 rad`，远超阈值）。
  - 必须在高精度定点域完成 `(1.mant) * (1/(2*pi)) * pos` 并按指数移位取小数部分，使得对所有 `pos ∈ [0, 1048575]` 与任意合法 RoPE 频率（包括 YaRN 与 `theta = 500000` 等未见频率），圆周距离误差：
    `circ_err_lsb = min(|got - ref|, 65536 - |got - ref|) <= 1`（且弧度误差 `< 2e-4 rad`）。
- **流水线与气泡**：支持连续背靠背输入（每拍 `in_valid = 1`）与任意 `in_valid = 0` 气泡；每次 `in_valid = 1` 必须在 `1..8` 拍后按序产生对应的 `out_valid = 1` 与 `turn_q16`。
- **静态签核与 7nm 时序面积约束**：必须通过标准分层 Verilator Lint（`0 Error`）、`yosys` 综合检查（0 latch、0 check problems），并在 7nm ASAP7 标准单元库下满足 `clk` 周期 **`2600 ps`**（`WNS >= 0.0 ps`，含 `20%` IO 延迟约束）与总单元面积 **`<= 1400.0 um²`**。

### 多角物理签核与连续 PPA 口径

- **签核模式**：OpenROAD Global-Route 寄生估算 STA（`0 GRT overflow`） + ASAP7 7nm 真实双角（`SS` 查 Setup + `FF` 查 Hold）时序、面积、功耗与绕线评估；
- **硬门禁**：`clk = 2600 ps` 下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`grt_overflow == 0`、标准单元面积 `<= 1400.0 um²`；任一硬门禁未通过总分记 `0`；
- **连续 PPA 评分**：通过全部硬门禁后获得 `60.0` 基础分，并综合标准单元面积（`area_um2`）、有效时钟周期（`2600 ps - Setup WNS`）、总功耗（`power_mw`）与全局绕线线长（`wirelength_um`）相对参考基线的改进比例计算 `(60.0, 100.0)` 无饱和连续得分（参考基线锚定 `80.00` 分）。

# 任务 C03：多页流式 Online Softmax 归一化累加器 RTL

## 1. 目标

实现可综合的 SystemVerilog 模块 `online_softmax_core`，完成多页（multi-page）流式 Online Softmax 标量值加权归一化计算：
$$\text{out} = \frac{\sum_{i=0}^{N-1} \exp(s_i - m_{\max}) \cdot v_i}{\sum_{i=0}^{N-1} \exp(s_i - m_{\max})}$$
其中 $s_i$ 与 $v_i$ 均为有符号 `Q8.8` 定点数。本任务重点考核两大高频工程陷阱：
1. **全负分数初始化**：运行最大值 `m_run` 必须在首页从 $-\infty$（或直接用首页 `score_q8_8`）初始化，严禁初始化为 `0`（否则全负分数场景下权重全部错误衰减）；
2. **全局 `m_new` 权重缩放**：当新页分数 $s_i$ 低于历史最大值 $m_{\text{run}}$ 时，新页权重必须相对全局最大值 $m_{\text{new}} = \max(m_{\text{run}}, s_i)$ 计算 $\beta = \exp(s_i - m_{\text{new}})$，而不能以本页局部最大值 $m_{\text{page}} = s_i$ 令权重恒为 `1.0`。

## 2. 固定与放开

| 固定 | 放开 |
|---|---|
| 文件名 `online_softmax_core.sv`、模块名 `online_softmax_core` 与端口清单 | `exp(d)` 近似实现（LUT / 分段线性 / 多项式） |
| 首页/末页流式语义与背靠背无复位查询隔离 | `last_page` 后归一化除法延迟（`1..32` 拍内拉高 1 拍 `out_valid`） |

## 3. 端口清单

```systemverilog
module online_softmax_core (
    input  logic               clk,
    input  logic               rst_n,
    input  logic               in_valid,
    input  logic               first_page,
    input  logic               last_page,
    input  logic signed [15:0] score_q8_8,  // 有符号 Q8.8 注意力分数
    input  logic signed [15:0] val_q8_8,    // 有符号 Q8.8 待加权数值
    output logic               out_valid,
    output logic signed [15:0] out_q8_8     // 有符号 Q8.8 归一化输出
);
```

## 4. 精确功能语义

- **复位**：低有效复位（支持异步或同步低有效复位）`rst_n == 1'b0` 期间（保持至少 4 个时钟上升沿），`out_valid` 清零为 `1'b0`，内部状态机与累积状态清零。
- **单次查询流式协议**：
  - 每次查询包含 $N \ge 1$ 拍有效输入（`in_valid == 1'b1`，拍间允许任意 `in_valid == 1'b0` 气泡）；
  - 第 0 拍拉高 `first_page = 1'b1`，最后一拍拉高 `last_page = 1'b1`（单页查询同时拉高 `first_page` 与 `last_page`）；
  - Online Softmax 递推：
    - 首页（`first_page == 1'b1`）：$m_{\text{new}} = s_0$，$l_{\text{new}} = 1.0$，$\text{num}_{\text{new}} = v_0$；
    - 后续页（`first_page == 1'b0`）：$m_{\text{new}} = \max(m_{\text{run}}, s_i)$，$\alpha = \exp(m_{\text{run}} - m_{\text{new}})$，$\beta = \exp(s_i - m_{\text{new}})$，$l_{\text{new}} = l_{\text{run}} \cdot \alpha + \beta$，$\text{num}_{\text{new}} = \text{num}_{\text{run}} \cdot \alpha + v_i \cdot \beta$；
  - 在 `last_page` 被接收后的 `1..32` 拍内，拉高 1 拍 `out_valid = 1'b1` 并输出 $\text{out\_q8\_8} = \text{round}(\text{num}_{\text{new}} / l_{\text{new}})$（饱和至 16-bit 有符号范围）。
- **背靠背查询**：上一查询输出 `out_valid` 后，无需复位即可立即开始下一查询（以 `first_page = 1'b1` 覆盖所有历史状态）。
- **精度判据**：对所有测试向量（含全负分数 `all_negative`、多页尖锐分布 `sharp_softmax`、均匀分布、背靠背查询与随机 1..32 页查询），输出与双精度参考值的绝对误差必须满足 `|got - ref| <= 4 LSB`（`<= 0.015625`）；当全页待加权值均为零（`val_q8_8 == 0`）时输出必须精确为 `0`（`0 LSB` 零恒等性），且在多组随机多页回归上线性拟合须满足系统增益误差 `gain_err <= 2e-3`、直流偏置误差 `bias_err <= 1.5 LSB`。
- **静态签核与 130nm Sky130 时序面积约束**：必须通过标准分层 Verilator Lint（`0 Error`）、`yosys` 综合检查（0 latch、0 check problems），并在 Sky130 130nm 标准单元库下满足 `clk` 周期 **`42000 ps`**（`WNS >= 0.0 ps`，含 `20%` IO 延迟约束）与总单元面积 **`<= 55000.0 um²`**。

### 多角物理签核与连续 PPA 口径

- **签核模式**：OpenROAD Global-Route 寄生估算 STA（`0 GRT overflow`） + SKY130HD 8% OCV Min/Max 降额（`late=1.08` 查 Setup / `early=0.92` 查 Hold）；
- **硬门禁**：`clk = 42000 ps` 下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、`grt_overflow == 0`、映射面积 `<= 55000.0 um²`，且 `last_page` 后归一化输出延迟位于 `1..32` 拍窗口内；任一硬门禁未通过总分记 `0`；
- **连续 PPA 评分**：通过全部硬门禁后获得基础分 `60.0`，并以参考实现锚定 `80.0` 分，综合映射面积、有效时钟周期（`clock_period_ps - wns_ps`）、总功耗、全局绕线线长与 `last_page` 后响应拍数在 `(60.0, 100.0)` 区间内计算多维连续无饱和得分（各维度越小得分越高）。

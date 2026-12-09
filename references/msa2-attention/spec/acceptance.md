# 验收标准：msa2-attention

> 状态：已校准发布（`version: 1.0.0`，基于全尺寸 ASAP7 7nm 签核参考实现标定）

## 提交物

- 按 [task.md](task.md) 实现的可综合 SystemVerilog RTL（`rtl/`，含声明式白名单 `pnr_macros.json`）
- 软件数值模型（可对照公开 `ref/msa2_oracle.py`）
- 自写的黑盒 cocotb testbench（`tb/tb_msa2.py`）：作为标准 cocotb 测试模块（`COCOTB_TEST_MODULES=tb_msa2`，内含 `@cocotb.test()` 协程，可在小头数参数如 `H_Q=4` 或默认 `H_Q=128` 下运行），**仅通过 `task.md` §5 的顶层端口驱动与观测 `dut`，严禁引用任何内部层次信号**（以支持 G1b 故障注入替换）

## 门禁清单

| 门禁 | 检查内容 | 判定依据 | 核心指标 |
|---|---|---|---|
| **G1 功能** | 隐藏 VIP + 公开/保留对抗向量 + 协议压力 + FP8 NaN 安全 + 无复位背靠背 | 全部用例误差满足三联门禁、0 协议/X 态违例、在有界窗口 $W(N_{\text{page}})$ 内完成 | `exceed == 0`、`gain_err`、响应周期数 |
| **G1b 测试强度** | 将任务侧隐藏故障注入设计逐个替换 DUT，运行提交方 `tb_msa2.py` | 有效断言故障检出率 $\ge 90\%$（且无故障参考 RTL 必须 PASS） | 故障检出率、未检出故障注入设计清单 |
| **G2 可综合** | ORFS Yosys 综合 | 0 latch、`synth_check` 0 problem、通过 `check_rtl_policy.py` 安全审计 | 真实标准单元面积与数量 |
| **G3 时序** | ORFS 布局布线 + Post-RCX STA（`CLK_PS = 2000` / `500 MHz`） | `Setup WNS >= 0`、`Hold WNS >= 0`、0 setup/hold 违例 | WNS / TNS、`Fmax` |
| **G4 物理** | ORFS 详细布线 + 电源网检查 | 0 DRC、0 Antenna、0 未连接电源形状 | DRC 数、线长、通孔、IR 压降 |
| **G5 上板（可选）** | AMD KV260 FPGA | 与 G1 一致的功能结果 | 吞吐、时延、LUT/DSP/BRAM |

## G1 数值误差三联门禁（已校准）

判定真值统一为评测方 FP64 精确 oracle（`ref/msa2_oracle.py`），硬件输出按小端解析为 BF16 并精确提升为 FP64 比对：

1. **逐元素混合容差**：对全部 $H_Q \times 192$ 输出元素，必须 `exceed == 0`：
   $$|O_{\text{hw}} - O_{\text{ref}}| \le 5 \times 10^{-4} + 0.01 \cdot |O_{\text{ref}}|$$
2. **系统性增益无偏门禁**（当 $\|O_{\text{ref}}\|_2 > 10^{-6}$ 时启用）：
   $$\text{gain\_err} = \left|\frac{\langle O_{\text{hw}}, O_{\text{ref}} \rangle}{\|O_{\text{ref}}\|_2^2} - 1\right| \le 5 \times 10^{-4}$$
   > 标定依据：BF16 若偷懒将 RNE 退化为截断（truncate），逐元素误差仍落在 1% 以内，但会产生约 `2.7e-3` 的系统幅值缩水；`gain_err <= 5e-4` 可一击必杀截断偷懒及 0.1% 级 FP8 缩放偏置。
3. **零异常输出与安全边界**：输出不得包含任意 BF16 NaN/Inf（`exp == 0xFF`）；注入 FP8 NaN（`0x7F`/`0xFF`）时硬件必须安全归零。
4. **有界响应窗口**：非反压模式下，单笔查询响应周期数 $\le W(N_{\text{page}}) = 20{,}000 \cdot N_{\text{page}} + 20{,}000$（满尺寸 128 页上限 `2,580,000` 周期）。

公开集位于 `references/msa2-attention/public/`，由 `ref/gen_vectors.py` 确定性生成 9 组对抗向量（`random` / `all_zero` / `extreme` / `block_boundary` / `outliers` / `all_negative` / `sharp_softmax` / `varlen_short` / `subnormal_tiny`）；保留集使用同一生成器与未公开种子存放在私有仓库。

## G1b 测试强度细则

- 隐藏故障注入集包含数据通路算术故障注入设计（缩放因子、K/V 切片偏移、Online Softmax 最大值/分母/归一化、FP8 缩放偏置、BF16 RNE 截断、token 边界）与协议控制故障注入设计（`m_o_tlast` 提前拉高、复位期间 `m_o_tvalid` 污染、忽略 `m_o_tready` 反压、背靠背状态残留）。
- 编译失败、Python 导入异常或超时均记为 `ERROR` 而非 `KILLED`；且无故障参考实现必须 `SURVIVED`。
- 门禁通过阈值：**故障检出率 $\ge 90\%$**。

## 评分公式与 PPA 标定基线

$$\text{CoreScore} = f_i \cdot t_i \cdot g_i \cdot p_i, \qquad \text{FullScore} = \text{CoreScore} \cdot b_i$$

任一硬门禁失败该任务记 0 分。PPA 达成度 $p_i \in [0, 100]$ 由三项指标按 `面积 0.4 / 功耗 0.3 / 时序 0.3` 加权计算，标定基线取自官方签核参考实现（`references/msa2-attention/`，ASAP7 7nm，`P_H=4` 256 MAC 层次化宏实现）：

| PPA 维度 | 标定基线（参考实现实测） | 权重 | 口径说明 |
|---|---:|---:|---|
| **真实标准单元面积** | `101,987 um²` | 0.4 | 扁平流程取 `finish__design__instance__area__stdcell`；层次化 `BLOCKS` 流程按 `top + Σ(N_i × block_i)` 归集（FakeRAM 宏面积单列，不计入数据通路面积） |
| **总功耗（@500 MHz）** | `234.34 mW` | 0.3 | 层次化流程按 `top + Σ(N_i × block_i)` 归集 |
| **最高频率 `Fmax`** | `500.87 MHz` | 0.3 | 目标时钟 `500 MHz`（`CLK_PS = 2000`），128 页吞吐基线 `636,483` 周期（`1.27 ms`） |

## 公开与隐藏

- **公开**：本文件、`task.md`、`hardware_spec.md`、`traceability.md`、数值 oracle、公开样例、公开 VIP 与 ORFS 配置。
- **隐藏（私有仓）**：保留集向量、参考行为 RTL、G1b 故障注入集、评分配置与评测脚本。

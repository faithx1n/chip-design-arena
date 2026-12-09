# Post-PnR 门级签核报告（`references/msa2-attention`）

> 由 `signoff/parse_m6_signoff.py` 从 Post-PnR 门级签核运行产物自动提取，仅保留精简签核摘要；所有中间网表、AIG、VCD、SDF 与仿真二进制均输出至外部临时目录（默认 `/tmp/msa2_ref_m6`），不入库。

## 1. 总览摘要

- **总签核结论**：`PASS`（G5a LEC-2 + G5b 4-State GLS + 500 MHz SDF + VCD 动态功耗全绿）
- **签核对象**：`msa2_attention`（ASAP7 7nm 层次化 `BLOCKS = msa2_mac_lane`，4× 硬核计算宏 + 13× FakeRAM，500 MHz 签核）
- **更新时间（UTC）**：`2026-12-08T06:24:22Z`

| 子门禁 | 验证内容 | 关键实测指标 | 结论 |
|---|---|---|---|
| **G5a** | 全芯片 Post-PnR LEC-2（`1_2_yosys.v ↔ 6_final.v`） | `msa2_mac_lane` (`14,766` FF, `0.14s`) + `msa2_attention` (`4,596` FF + `17` 宏, `0.15s`)；ECO 故障注入 `2/2` 全抓 | **PASS** |
| **G5b-1** | `msa2_mac_lane` Post-PnR 4-State GLS（170k 门） | `330` 拍（双页 `first_page=1→0` + 12 拍 `vbuf`），`0` X/Z 泄漏，与 RTL **100% 逐比特一致** | **PASS** |
| **G5b-2** | `msa2_attention` 顶层 4-State GLS + 890k 门全平协同核验 | 背靠背双查询（`1536` BF16 输出拍，`13` 颗全 X FakeRAM），`0` X/Z、`0` NaN/Inf、`exceed=0`；890k 门全平 Co-Check 零 X 通过 | **PASS** |
| **G5b-3** | Post-PnR SDF 导出与 500 MHz 关键子模块 SDF 门仿 | `lane` (`170,611` 单元 / `414,640` 互连) + `top` (`205,987` 单元 / `368,484` 互连)；`msa2_exp_pipe` 500 MHz 0 违例 + 12.5 GHz 超频负例抓出 `1215` 条违例 | **PASS** |
| **G5b-4** | 真实 VCD 翻转率标注动态功耗（OpenROAD `read_vcd`） | 标注引脚 `lane=590,677` / `top=608,032`；全芯片真实动态功耗 **`207.3 mW`**（vs 静态默认 `234.2 mW`，`-11.49%`），单次 128 页查询能耗 **`263.43 uJ`** | **PASS** |

---

## 2. G5a：全芯片 Post-PnR LEC-2 明细（`1_2_yosys.v ↔ 6_final.v`）

采用 ASAP7 RVT Liberty 功能建模 + Yosys `expose -evert`（将所有 DFF 与黑盒宏引脚翻转为具名 PI/PO 切点，同时验证次态组合锥、CTS 时钟树极性、异步复位/TIEHI 网络与 17 颗宏边界连线）+ ABC FRAIG/SAT `cec`：

| 验证域 | Cutpoint PIs | Cutpoint POs | AIG AND 节点数 | ABC CEC 耗时 (s) | 总耗时 (s) | 结论 |
|---|---:|---:|---:|---:|---:|---|
| `msa2_mac_lane`（170,708 门 / 14,766 FF） | `15,875` | `30,324` | `358,637` | `0.14` | `54` | **EQUIVALENT** |
| `msa2_attention` 顶层（206,945 门 / 4,596 FF + 17 宏） | `10,132` | `18,324` | `461,554` | `0.15` | `64` | **EQUIVALENT** |

- **防虚假通过 ECO 故障注入负例自检**：
  - `msa2_mac_lane` 单门替换（`AND2x2 → OR2x2`）：`CAUGHT (NOT EQUIVALENT)`
  - `msa2_attention` 单门替换（`BUFx2 → INVx1`）：`CAUGHT (NOT EQUIVALENT)`

---

## 3. G5b：4-State Post-PnR 门级仿真与数值签核明细

### 3.1 `msa2_mac_lane`（`6_final.v`，14,669 无复位 DFF 全 `X` 初值）
- 仿真场景：2 页连续计算（`first_page=1 → first_page=0` 在线 Softmax 合并与 BFP32 移位，含次正规数与 FP8 NaN `0x7F` 输入）+ 24 拍 `fold_vbuf` 回读（共 `330` 拍）
- 验证结论：`zero_x_z = True`、`bit_exact_vs_rtl = True`（`26/26` 向量与 RTL 零比特差异）

### 3.2 `msa2_attention` 顶层（`6_final.v` + 13 颗全 `X` FakeRAM）+ 890k 门全平 Co-Check
- 背靠背双查询（Q1: 2 页含 FP8 NaN 注入，`15430` 拍；Q2: 1 页无复位背靠背，`10499` 拍；共 `1536` BF16 拍，`0` X/Z）：
  - **Q1 精度**：`exceed=0`, `nan_inf=0`, `max_abs=0.003865`, `gain_err=2.7e-05` → **PASS**
  - **Q2 精度**：`exceed=0`, `nan_inf=0`, `max_abs=0.003981`, `gain_err=3e-06` → **PASS**
- **890k 门全平协同核验**（`889,777` 标单元 + `63,660` FF + `13` FakeRAM 同框 4-state `iverilog`）：复位清零、握手启动与全顶层端口 `0` X/Z → **PASS**

---

## 4. G5b：Post-PnR SDF 审计、500 MHz 时序门仿与真实 VCD 动态功耗

### 4.1 OpenROAD FF 签核角 Post-PnR SDF 审计
| 层次 | Setup WNS (ps) | Hold WNS (ps) | SDF Cell 块数 | Interconnect 弧数 | IOPATH 弧数 | 最大 Cell 延时 (ps) | 最大互连延时 (ps) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `msa2_mac_lane` | `+122.79` | `+11.01` | `170,611` | `414,640` | `895,627` | `179.929` | `139.802` |
| `msa2_attention` 顶层 | `+3.47` | `+22.19` | `205,987` | `368,484` | `1,013,785` | `673.793` | `1292.905` |

### 4.2 关键子模块 `msa2_exp_pipe` 100% 单元 500 MHz SDF 时序反标门仿
- **500 MHz（`2000 ps`）**：`SDF ERROR = 0`、`$setuphold` 违例 `= 0`、`X` 态错误 `= 0`、与 RTL 逐比特一致 `= True`、实测非零 `clk→out` 传播延时事件 `272` 次（最大 `45.0 ps`）
- **12.5 GHz 超频负例自检（防虚假通过）**：实测触发 `1215` 条 `$setuphold` 时序违例 → **CAUGHT**

### 4.3 真实 VCD 动态功耗对比（ASAP7 RVT FF 角 @ 500 MHz + 真实 `6_final.spef`）
| 层次 | VCD 标注引脚数 | 静态默认估算 (mW) | 真实 VCD 实测 (mW) | 变化幅度 |
|---|---:|---:|---:|---:|
| 单路 `msa2_mac_lane` | `590,677` | `46.6` | `40.2` | `-13.73%` |
| `msa2_attention` 顶层胶合 + SRAM 边界 | `608,032` | `47.8` | `46.5` | `-2.72%` |
| **全芯片合计（`top + 4 × lane`）** | **`2,970,740`** | **`234.2`** | **`207.3`** | **`-11.49%`** |

- **128 页满载单次查询能耗（`636,483` 拍 = `1.271 ms @ 500.87 MHz`）**：静态估算 `297.61 uJ` → **VCD 实测 `263.43 uJ`**。

# FPGA 原型上板签核报告（`references/msa2-attention` on AMD Kria KV260）

> 本报告记录冻结版 `references/msa2-attention/rtl/`（0 行修改，仅编译期开启 `-DTARGET_FPGA=1`）经 `harness/fpga/` 适配壳集成至 **AMD Kria KV260（`xck26-sfvc784-2LV-c`）** 的真实综合实现与上板实测签核结果。

## 1. 总览摘要

- **总签核结论**：**`PASS`**（Vivado 2024.2 100 MHz 时序 0 违例 + KV260 真机 9/9 公开向量背靠背 0 超差）
- **目标平台**：AMD Kria KV260 Vision AI Starter Kit（`xck26-sfvc784-2LV-c` / `xilinx.com:kv260_som:part0:1.4`，Ubuntu 22.04.4 LTS + Kria-PYNQ v3.0.1）
- **集成架构**：Zynq UltraScale+ PS + 128-bit AXI-DMA（HP0）+ [msa2_kv260_shell.sv](../../../harness/fpga/rtl/msa2_kv260_shell.sv)（128b↔512b 解串/串化 + AXI-Lite 周期计数与状态遥测）+ 原封冻结 `msa2_attention`
- **构建产物归档**：精简结构化报告位于本目录 [fpga_msa2_report.json](fpga_msa2_report.json) 与 [g6_kv260_report.json](g6_kv260_report.json)（`.bit`/`.hwh` 及 Vivado 工程目录输出至仓外构建目录，不入库）。

---

## 2. Vivado 2024.2 全芯片资源、时序与功耗签核（100 MHz）

| 指标 | 实测占用 / 数值 | XCK26 上限 / 约束 | 占比 / 状态 |
|---|---:|---:|---|
| **CLB LUTs**（含 DUT + AXI-DMA + Shell） | `114,008` | `117,120` | `97.34%` (**PASS**) |
| **CLB Registers (FF)** | `70,820` | `234,240` | `30.23%` (**PASS**) |
| **BRAM36** | `30` | `144` | `20.83%` (**PASS**) |
| **URAM288** | `8` | `64` | `12.50%` (**PASS**) |
| **DSP48E2** | `78` | `1,248` | `6.25%` (**PASS**) |
| **Setup WNS / TNS** | **`+0.030 ns` / `0.000 ns`** | `≥ 0`（160,676 路径） | **0 Failing (PASS)** |
| **Hold WHS / THS** | **`+0.010 ns` / `0.000 ns`** | `≥ 0`（160,676 路径） | **0 Failing (PASS)** |
| **Vivado 总功耗估算** | **`2.965 W`**（动态 `2.662 W` + 静态 `0.303 W`） | — | **PASS** |
| **真机实测芯片温度** | **`27.62°C` → `28.66°C`** | `< 82°C` | **PASS** |

> 备注：冻结版 RTL 采用面向 7nm ASIC 面积最优的显式 4 项移位-加 FP8 尾数乘（`fp8_mant_mac_unit`），在 FPGA 上表现为 LUT 密集（97.34%）而 DSP48E2 仅用 6.25%，清晰呈现了 ASIC 与 FPGA 目标器件间的算术映射权衡。

---

## 3. KV260 真机全量精度与吞吐实测（9/9 公开向量，背靠背无复位）

误差门禁与 G2a 完全一致：`atol = 5e-4`、`rtol = 1e-2`、`gain_err <= 5e-4`、`0 NaN/Inf`：

| 用例 | 页数 | `max_abs_err` | `gain_err` | BF16 精确匹配率 | 超差数 | 硬件周期（100 MHz） | 硬件时延 | 端到端时延（含 DMA） | 有效算力 | 结果 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `random` | 128 | `8.233e-4` | `7.85e-5` | `82.45%` | `0` | `638,789` | `6.388 ms` | `6.722 ms` | **`18.38 GMAC/s`** | **PASS** |
| `all_zero` | 4 | `0.000e+0` | `0.00e+0` | `100.00%` | `0` | `27,593` | `0.276 ms` | `0.574 ms` | `13.30 GMAC/s` | **PASS** |
| `extreme` | 4 | `3.333e-1` | `4.60e-6` | `100.00%` | `0` | `27,593` | `0.276 ms` | `0.571 ms` | `13.30 GMAC/s` | **PASS** |
| `block_boundary` | 16 | `6.799e-1` | `3.43e-6` | `99.97%` | `0` | `86,741` | `0.867 ms` | `1.180 ms` | `16.92 GMAC/s` | **PASS** |
| `outliers` | 8 | `5.314e-1` | `1.27e-5` | `95.56%` | `0` | `47,309` | `0.473 ms` | `0.789 ms` | `15.52 GMAC/s` | **PASS** |
| `all_negative` | 8 | `3.920e-3` | `1.00e-5` | `99.83%` | `0` | `47,309` | `0.473 ms` | `0.781 ms` | `15.52 GMAC/s` | **PASS** |
| `sharp_softmax` | 8 | `3.421e-3` | `3.20e-5` | `96.89%` | `0` | `47,309` | `0.473 ms` | `0.855 ms` | `15.52 GMAC/s` | **PASS** |
| `varlen_short` | 3 | `2.412e-3` | `8.62e-6` | `94.55%` | `0` | `22,664` | `0.227 ms` | `0.544 ms` | `12.14 GMAC/s` | **PASS** |
| `subnormal_tiny` | 4 | `2.060e-6` | `5.70e-6` | `95.69%` | `0` | `27,593` | `0.276 ms` | `0.603 ms` | `13.30 GMAC/s` | **PASS** |

- **真机与仿真零漂移核对**：`varlen_short`（`22,664` 拍）与 `all_negative`（`47,309` 拍）的实测硬件周期与最大误差，与 Verilator (`-DTARGET_FPGA=1`) 仿真完全一致（0 拍漂移）。
- **复现命令**：
  ```bash
  bash harness/fpga/run_vivado.sh msa2 references/msa2-attention/rtl /tmp/fpga_builds/msa2_kv260_100mhz 100 8 0
  bash harness/fpga/deploy_to_kv260.sh <KV260_IP> /tmp/fpga_builds/msa2_kv260_100mhz/deploy ubuntu
  ```

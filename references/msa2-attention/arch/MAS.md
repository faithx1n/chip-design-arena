# MSA2 主分支注意力核微架构规格（MAS）

> 对应 RTL：[references/msa2-attention/rtl/](../rtl/)（9 模块纯 SystemVerilog，13 颗 FakeRAM 单端口 SRAM 宏，层次化硬化 `msa2_mac_lane` 子宏）

## 1. 顶层参数与并行架构

- **查询与 KV 规模**：$H_Q = 128$、$H_{kv} = 1$（128:1 GQA）、$d_h = 256$、$d_v = 192$、块大小 $B_k = 16$ token、缩放因子 $1/16$。
- **输入/输出格式**：预旋转 OCP FP8 E4M3FN `Q`（512 拍）与 `KV`（64 拍/页，4 KiB 对齐），输出 **BF16**（768 拍，RNE 舍入，零 NaN/Inf）；顶层共 1,548 引脚。
- **计算阵列（`P_H = 4, P_D = 64`）**：4 路并行 `msa2_mac_lane`（共 256 路 FP8 尾数-移位 MAC），每页划分 32 个 Head Group（4 头/组）。
- **组间三级流水线**：`Q_fetch(g+1) || Compute(g) || Fold(g-1)` 高度重叠：
  - `COMP_CYC = 149`（Score 64 拍 + Max/Exp 21 拍 + V-Accum 64 拍）；
  - `FOLD_CYC = 144`（Tile-Major 扫描 `word_idx = {tile[1:0], h_sub[1:0], sub[1:0]}`，消除单缓冲 V-Tile 写覆读冒险）；
  - `Q_FETCH_CYC = 16`（在 `slot_cyc = 80..95` 发起，相对 Score 读完 `q_buf` 留 `+15` 拍裕度、相对下组读留 `+53` 拍裕度，支撑无损单缓冲 `q_buf` 并由 FPV 无界证明安全）。
- **精确吞吐**：128 页满载精确耗时 **`636,483` 周期**（500.87 MHz 下 `1.271 ms`）。

## 2. 片上存储与 13 颗 SRAM 宏分配（169 KiB / `62,073 um²`）

| 逻辑存储 | 宏规格与数量 | 总容量 | 布局朝向 |
|---|---|---:|---|
| `Q_RAM`（4 Bank） | `4 × fakeram_512x128` | 32 KiB | 顶边 `R0` |
| `KV_PING / KV_PONG`（2×2 Bank） | `4 × fakeram7_64x256` | 8 KiB | 左边 `MY`（引脚朝内） |
| `O_ACC`（4 Bank，BFP32 尾数） | `4 × fakeram_2048x128` | 128 KiB | 右边 `R0`（引脚朝内） |
| `ML_RAM`（每头 `m_run / l_run / s_run`） | `1 × fakeram7_128x64` | 1 KiB | 右上 `R0` |

## 3. RTL 模块清单（9 模块）

1. `msa2_attention.sv`：顶层互联与 13 颗 `sram_sp_wrapper` + 4 路 `msa2_mac_lane` 实例化。
2. `msa2_ctrl_fsm.sv`：全局查询/页/组三级流水调度与单缓冲 `q_buf` / Ping-Pong KV 仲裁。
3. `msa2_mac_lane.sv`：单路 64 MAC 引擎（单缓冲 `q_buf` + FP8 尾数-移位乘加 + 在线 Softmax + 外提单份 4-bit `v_shift` + 3-tile `v_buf`）。
4. `kv_dequant_unit.sv`：OCP FP8 E4M3FN 零损解码（含次正规数与 `0x7F/0xFF` NaN 安全归零）及 4-bit 尾数-指数分解。
5. `msa2_luts.sv`：`msa2_exp_rom`（128 项分段线性插值 `2^-f`）+ `msa2_exp_pipe` + `msa2_recip_rom`。
6. `msa2_bfp_fold.sv`：Tile-Major 纯位切片块浮点累加折叠引擎（支持 `ds >= 0` 右移与 `ds < 0` 降档左移）。
7. `msa2_out_drain.sv`：3 级流水线输出归一化（`oacc_rd_r → val38_r → pack`）与 AXI4-Stream 反压锁存。
8. `msa2_bf16_pack.sv`：38-bit 有符号定点到 BF16 的 IEEE-754 RNE 舍入与防 NaN/Inf 饱和打包（全 $2^{38}$ 空间 DPV 穷尽证明）。
9. `sram_sp_wrapper.sv`：工艺无关单端口同步 SRAM 封装（ASIC 映射 ASAP7 FakeRAM / FPGA `-DTARGET_FPGA` 映射 BRAM）。

## 4. ASAP7 7nm 层次化物理实现签核摘要

- **Stage A（`msa2_mac_lane` 硬化宏，M2–M5）**：`205.2 × 235.44 um`、`20,113.5 um²`（175,852 cells，利用率 43.3%）、**0 DRC / 0 天线**、`Fmax = 532.7 MHz`、`46.64 mW`、IR 压降 `0.12%`。
- **Stage B（`msa2_attention` 顶层集成，M2–M9 + 混合 M4/M5 PDN）**：`760.05 × 710.10 um`（Die `539,712 um²`）、17 颗宏（4 路硬化计算宏 + 13 颗 FakeRAM）、真实总标准单元 **`101,987 um²`**（942,482 cells）、500 MHz 下 **`Setup WNS = +3.47 ps, Hold WNS = +22.19 ps, Fmax = 500.87 MHz`**、**0 DRC / 0 天线**、总功耗 **`234.34 mW`**、最差 IR 压降 **`0.43%`**。

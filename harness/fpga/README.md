# harness/fpga：AMD Kria KV260 原型验证基础设施（可选扩展）

本目录提供与业务 RTL 解耦的 KV260（`xck26-sfvc784-2LV-c`）OOC 资源/时序核查、AXI-DMA 环回自检与 PYNQ 板级验证脚本，属于独立于自动化核心榜单的可选硬件在环扩展。

## 核心组件

- `check_fpga_env.py` / `run_vivado.sh` / `parse_vivado_reports.py`：环境探测、Vivado 批处理封装与资源/时序预算校核。
- `tcl/`：`ooc_synth_check.tcl`（通用 OOC 综合）、`build_loopback_bd.tcl`（无业务 RTL 依赖的 DMA 环回工程）、`build_msa2_kv260_bd.tcl`（开源参考核整芯上板脚本）。
- `pynq/`：板卡硬件体检（`board_health_check.py`）、DMA 环回测试（`test_dma_loopback.py`）与板级误差判别器（`board_eval_harness.py`）。

## 常用流程

```bash
# 1. 初始化 KV260 Board Files 并检测 Vivado 环境（免费 Vivado ML Standard 即可）
bash env/setup/08_setup_fpga_env.sh
bash env/setup/09_verify_fpga_env.sh --require-vivado

# 2. 对任意 RTL 执行快速 OOC 综合与 KV260 资源/时序预算校验
bash harness/fpga/run_vivado.sh ooc <rtl_dir> <top_module> /tmp/fpga_builds/ooc_check 10.0 clk 8

# 3. 编译并部署参考核整芯 Bitstream 到 KV260（PYNQ 驱动）
bash harness/fpga/run_vivado.sh msa2 references/msa2-attention/rtl /tmp/fpga_builds/msa2_kv260 100 8 0
bash harness/fpga/deploy_to_kv260.sh <KV260_IP> /tmp/fpga_builds/msa2_kv260/deploy ubuntu
```

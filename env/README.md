# env：通用环境配置与冒烟脚本

本目录提供与具体芯片设计无关的开源 EDA / 仿真 / 物理实现 / FPGA 环境初始化与验证脚本（完整上手文档见 [`docs/environment_setup.md`](../docs/environment_setup.md)）。

## 脚本清单

| 脚本 | 运行环境 | 作用 | 可选环境变量 / 参数 |
|---|---|---|---|
| `setup/01_install_ubuntu.ps1` | Windows 管理员 PowerShell | 安装 WSL2 Ubuntu 24.04 并引导初始化 | `-Location <path>`、`-SkipOrfs` |
| `setup/02_setup_ubuntu.sh` | Linux / WSL2 (`root`) | 创建普通用户、配置 `/etc/wsl.conf` 与 Docker Engine | `USER_NAME`（默认 `chipdev`）、`DOCKER_MIRROR` |
| `setup/03_verify_orfs.sh` | Linux / WSL2 | 验证 Docker 并运行 ORFS ASAP7 `gcd` 冒烟流程 | `WORK`（默认 `$HOME/orfs`） |
| `setup/06_install_sim_stack.sh` | Linux / WSL2 (`root`) | 安装 Python/编译依赖、`cocotb` 并编译 Verilator 5.042 | `VERILATOR_VERSION`、`BUILD_DIR`、`HTTPS_PROXY` |
| `setup/07_verify_sim_stack.sh` | Linux / WSL2 | 将 `env/sim_smoke/` 拷贝至 `$HOME/sim_smoke` 跑 Verilator+cocotb 冒烟 | `SRC`、`DST` |
| `setup/08_setup_fpga_env.sh` | Linux / WSL2 | （可选扩展）稀疏拉取 KV260 Board Files 并生成 `Vivado_init.tcl` | `FPGA_ENV_DIR`、`WIN_BOARD_MIRROR` |
| `setup/09_verify_fpga_env.sh` | Linux / WSL2 | （可选扩展）探测并校验 KV260 FPGA 原型验证环境状态 | `--require-vivado` |
| `sim_smoke/` | Linux / WSL2 | 最小 4-bit 计数器 Verilator + cocotb 冒烟模板 | — |

> 所有工具链精确版本锁定在 [`docker/env_lock.json`](../docker/env_lock.json)；安装完成后运行 `python3 harness/check_env.py` 即可验证 0 版本漂移。

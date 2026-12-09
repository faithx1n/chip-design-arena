# 环境配置与快速上手指南

所有开源 EDA 工具与 Python 依赖版本统一锁定于 [`docker/env_lock.json`](../docker/env_lock.json)，支持 **Docker 锁版本容器（推荐）** 与 **Ubuntu 24.04 / WSL2 本地安装** 两种方式。

---

## 1. 方案 A：Docker 锁版本镜像（推荐，零依赖冲突）

```bash
# 1. 构建基础 EDA 镜像（含 Verilator / Yosys / SBY / EQY / Bitwuzla / Icarus / OpenROAD 及三代 PDK）
docker build -f docker/Dockerfile.eda -t chip-eval-eda:v1.2 .

# 2. 校验镜像内工具链零漂移
docker run --rm --network none -v "$PWD:/repo:ro" chip-eval-eda:v1.2 \
  python3 /repo/harness/check_env.py

# 3. 断网只读容器评分示例（公开 Demo 题）
python3 harness/run_task.py \
  --task c06-multi-frontend-synth --demo \
  --submission tasks/c06-multi-frontend-synth/demo_eval/sample_solution \
  --container --docker-image chip-eval-eda:v1.2
```

---

## 2. 方案 B：Linux / WSL2（Ubuntu 24.04）本地安装

1. **安装仿真栈与 Python 依赖**：
   ```bash
   sudo bash env/setup/06_install_sim_stack.sh
   python3 -m pip install --break-system-packages -r docker/requirements-eval.lock
   ```
2. **安装 OSS-CAD-Suite**（版本号见 `docker/env_lock.json`），并将 `/opt/oss-cad-suite/bin` 追加到 `PATH` **末尾**（避免其内置精简 Python 覆盖系统 Python）：
   ```bash
   echo 'export PATH="$PATH:/opt/oss-cad-suite/bin"' >> ~/.bashrc && source ~/.bashrc
   ```
3. **验证环境与公开 Demo 闭环**：
   ```bash
   python3 harness/check_env.py
   pytest -v harness/tests/
   python3 harness/run_task.py --demo-self-test
   ```

---

## 3. 可选扩展（整芯 ORFS PnR 与 FPGA 原型）

- **整芯 ASIC PnR（ORFS ASAP7）**：通过锁定 Digest 的 `openroad/orfs` 镜像运行，用法见 [`harness/pnr/README.md`](../harness/pnr/README.md)（100K 门级设计建议 ≥ 24 GB 内存）。
- **FPGA 板级原型（AMD Kria KV260）**：可选硬件在环扩展，详见 [`harness/fpga/README.md`](../harness/fpga/README.md)。

> **WSL2 提速提示**：执行仿真、形式化或 PnR 时，请将 `--out` 输出目录置于 Linux 原生文件系统（如 `/tmp/...` 或 `$HOME/...`），避免在 Windows 挂载盘内频繁编译。

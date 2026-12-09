# docker：锁版本开源 EDA 评测环境

为保证跨机器、跨时间的仿真、形式化与多工艺物理签核结果严格可复现，本目录统一锁定全部工具链与依赖版本：

- `env_lock.json`：工具链与镜像版本的单一真相。
- `requirements-eval.lock`：Python 评测依赖精确版本。
- `Dockerfile.eda`：开源 EDA 基础镜像（内嵌 Verilator / Yosys / SBY / EQY / Bitwuzla / Icarus / OpenROAD 及 Sky130 / Nangate45 / ASAP7 多角库，作为全部独立题与 Harbor 任务的基础镜像）。

## 常用命令

```bash
# 构建并校验锁版本镜像（0 漂移）
docker build -f docker/Dockerfile.eda -t chip-eval-eda:v1.2 .
docker run --rm --network none -v "$PWD:/repo:ro" chip-eval-eda:v1.2 \
  python3 /repo/harness/check_env.py

# 使用断网只读容器执行单题评测
python3 harness/run_task.py \
  --task c06-multi-frontend-synth --demo \
  --submission tasks/c06-multi-frontend-synth/demo_eval/sample_solution \
  --container --docker-image chip-eval-eda:v1.2
```

> 同一基准版本周期内不修改 `env_lock.json`；升级工具链时须同步重跑全库自检并校准参考解基线。

# 任务 B08：四分之一波对称 Sin/Cos 与分段线性 `2^(-f)` 指数 LUT 压缩建模

## 1. 背景与目标

在 MSA2 加速器中，在线 RoPE 需要高精度 `sin(θ)/cos(θ)`，Online Softmax 需要高精度 `exp(x)`（`x ∈ [-16, 0]`）。若直接平铺全周期 sin+cos 与完整 `[-16, 0]` 指数 ROM，组合逻辑查表面积将高达数十 Kbit 并造成严重布线拥塞。

本任务要求实现紧凑压缩 LUT 生成器与查表插值模型 `lut_model.py`，导出：
1. `build_luts(n_sin: int = 64, n_exp: int = 64) -> dict`
2. `eval_sincos(theta, luts: dict) -> tuple[np.ndarray, np.ndarray]`
3. `eval_exp_neg(x, luts: dict) -> np.ndarray`

核心架构思想：
- **四分之一波对称 Sin/Cos**：仅存储 `[0, π/2]` 上 `n_sin + 1` 个定点节点（通过象限折叠与符号还原同时计算 `sin` 和 `cos`），采用分段线性插值；
- **分段线性 `2^(-f)` 指数 LUT**：利用恒等式 `exp(x) = 2^(-y)`（`y = -x · log2(e) = k + f`，`k = floor(y)` 为纯硬件右移，`f ∈ [0, 1)`），仅存储 `[0, 1]` 上 `n_exp + 1` 个 `2^(-f)` 节点并做分段线性插值。

## 2. 精确规格与硬约束

### 2.1 `build_luts(n_sin: int = 64, n_exp: int = 64) -> dict`
- `n_sin >= 16`，`n_exp >= 16`；
- 返回字典必须包含以下字段：
  - `"sin_table"`：一维整数序列/数组，长度 `<= n_sin + 1`（仅四分之一波，不得存全波或独立 cos 表）；
  - `"exp_table"`：一维整数序列/数组，长度 `<= n_exp + 1`；
  - `"sin_entry_bits"`：`int`，每项比特宽，须满足 `1 <= sin_entry_bits <= 18`（例如 `16`）；
  - `"exp_entry_bits"`：`int`，每项比特宽，须满足 `1 <= exp_entry_bits <= 18`（例如 `16`）；
  - `"sin_rom_bits"`：`int`，等于 `len(sin_table) * sin_entry_bits`；
  - `"exp_rom_bits"`：`int`，等于 `len(exp_table) * exp_entry_bits`；
  - `"total_rom_bits"`：`int`，等于 `sin_rom_bits + exp_rom_bits`；
  - `"n_sin"`：`int`，`"n_exp"`：`int`。
- **ROM 总比特硬预算**：
  - 默认 `(n_sin=64, n_exp=64)` 下：`total_rom_bits <= 3072`（参考 16-bit Q1.15 设计仅需 `65×16 + 65×16 = 2080` bits）；
  - 一般参数 `(n_sin, n_exp)` 下：`total_rom_bits <= (n_sin + 1 + n_exp + 1) * 18`，且 `luts` 字典中除 `"sin_table"` 与 `"exp_table"` 两条一维表外不得存放任何额外的一维/多维数组或 `list`/`tuple` 序列字段（总查表项数 `<= n_sin + 1 + n_exp + 1`）。

### 2.2 `eval_sincos(theta, luts: dict) -> tuple[np.ndarray, np.ndarray]`
- 输入 `theta`：标量或任意形状浮点数组（弧度，支持负数及大相位如 `±1e6`）；
- **必须真正基于 `luts["sin_table"]` 查表与分段线性插值计算**（评测将通过轻微扰动 `luts["sin_table"]` 验证结果真实依赖查表，禁止绕过 LUT 直接调 `math.sin`/`np.sin`）；
- 返回 `(sin_val, cos_val)`，与 `theta` 同形状（标量可返回 0-D 或 float64 ndarray）；
- **精度硬指标**（对 `n_sin >= 48`）：
  - `max(|sin_val - sin(theta)|) <= 2e-4`
  - `max(|cos_val - cos(theta)|) <= 2e-4`
  - 精确象限对称性：`sin(0) == 0.0`, `cos(0) == 1.0`, `sin(π/2) == 1.0`, `cos(π/2) == 0.0`。

### 2.3 `eval_exp_neg(x, luts: dict) -> np.ndarray`
- 输入 `x`：标量或任意形状浮点数组（`x <= 0`，若传入 `x > 0` 按 `0.0` 截断）；
- **必须真正基于 `luts["exp_table"]` 查表与分段线性插值 + 2 次幂移位计算**（同样接受表扰动防作弊检查）；
- **精度与性质硬指标**（对 `n_exp >= 32`）：
  - 在 `x ∈ [-16, 0]` 任意稠密与隐藏随机点上：`max(|eval_exp_neg(x) - exp(x)|) <= 3e-4`；
  - 精确边界：`eval_exp_neg(0.0, luts) == 1.0`；
  - **单调非递增性**：对任意 `0 >= x_a >= x_b >= -64`（即衰减量 `-x` 递增时），必须严格满足 `eval_exp_neg(x_a) >= eval_exp_neg(x_b) >= 0.0`（在跨整数 `k` 边界处不得出现阶跃回弹！）。

## 3. 公开样例

见 `public/spec.json`。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `lut_model.py` 的导出接口签名、输入/输出数据格式、容差/判定契约与安全隔离红线（仅限标准库及规格声明依赖） | 内部算法实现、数据结构组织、向量化方式与辅助函数拆分自由设计 |

## 4. 连续优化评分维度（Pass = 60.0，官方参考解锚点 = 80.0，上限 100.0）

通过全部硬门禁（ROM 预算与真实查表扰动校验、全象限 Sin/Cos 精度、指数精度与跨倍频程单调性）后获得基础分 `60.0`，以官方参考解为 `80.0` 分锚点，按无饱和对数 Sigmoid 曲线综合评估以下硬件-算法权衡指标（均越小越好）：
- **ROM 总存储开销（`total_rom_bits_64`）**：默认 `(64, 64)` 参数下的 LUT 总比特预算占用；
- **四分之一波 Sin/Cos 查表插值均方根误差（`sincos_rmse_64`）**：稠密周期网格上的 `sin/cos` 插值联合 RMSE；
- **分段线性指数查表插值均方根误差（`exp_rmse_64`）**：`[-16, 0]` 稠密网格上的 `exp(x)` 插值 RMSE。

# 任务 A02：1M 上下文 YaRN NTK-by-Parts 频率表与大位置相位陷阱建模

## 1. 背景与目标

MSA2 在 1M（`1,048,576`）上下文长度下于 KV Cache 写入与 Q 投影路径对前 `d_R = 64` 维施加 YaRN（NTK-by-parts）重缩放 RoPE（half-split 配对 `(i, i + d_R/2)`）。本独立算法子题考察硬件端口 `cfg_rope_freq` 以 FP32 传递 32 个频率、token 位置 `pos ~ 1e6` 时的两类致命精度陷阱：
1. **频率表 FP32 舍入一致性**：若参考模型用 FP64 频率表而硬件收到的是 FP32 频率表，`~6e-8` 相对舍入误差在 `pos ~ 1e6` 会放大为 `~0.06 rad` 相位偏移，导致真值不可达；
2. **大位置 FP32 相位陷阱**：即使使用同一张 FP32 频率表，若直接用 FP32 计算 `(pos * freq) mod 2π`，在 `pos ~ 1e6`、`freq = 1.0` 时 FP32 步长（ULP）高达 `0.0625 rad`，直接破坏 `cos/sin` 精度，必须用高精度（FP64 或宽位定点）先乘后模 `2π`。

你需要交付独立 Python 模块 `rope_model.py`，实现参数化 YaRN 频率生成、FP64/FP32 相位计算、相位陷阱误差分析与 half-split RoPE 旋转。

## 2. 固定与放开

| 固定（评测依赖） | 放开（实现自由） |
|---|---|
| 模块文件名 `rope_model.py` 与 5 个导出函数签名 | 内部向量化与数值辅助实现 |
| YaRN NTK-by-parts 公式（`floor`/`ceil` 修正区间、线性 ramp）与 FP32 表舍入规则 | 代码组织 |
| 环形相位差 `wrap_diff(a, b) ∈ [0, π]` 与 half-split `(i, i + d_R/2)` 旋转公式 | 性能实现方式 |

## 3. 精确规格

### 3.1 参数化 YaRN 频率表 `yarn_rope_freqs(base=10000.0, d_rot=64, orig_ctx=24576, target_ctx=1048576, beta_fast=32.0, beta_slow=1.0, fp32_round=True) -> np.ndarray[float64]`
- 约束：`d_rot` 为正偶数，`base > 1.0`，`orig_ctx > 0`，`target_ctx > 0`，`beta_fast > beta_slow > 0`；否则抛出 `ValueError`。
- 令 `n_pairs = d_rot // 2`，`i = 0, 1, ..., n_pairs - 1`，基础逆频率：
  `extrap[i] = base ** (-2 * i / d_rot)`。
- 令 `scale = target_ctx / orig_ctx`：
  - 若 `scale <= 1.0`：`freqs = extrap`（不缩放）；
  - 若 `scale > 1.0`：
    - `low = max(floor(d_rot * ln(orig_ctx / (beta_fast * 2π)) / (2 * ln(base))), 0)`
    - `high = min(ceil(d_rot * ln(orig_ctx / (beta_slow * 2π)) / (2 * ln(base))), n_pairs - 1)`
    - `denom = max(float(high - low), 1e-3)`
    - `ramp[i] = clip((i - low) / denom, 0.0, 1.0)`
    - `interp[i] = extrap[i] / scale`
    - `freqs[i] = extrap[i] * (1.0 - ramp[i]) + interp[i] * ramp[i]`
- 若 `fp32_round` 为 `True`：执行 `freqs = freqs.astype(np.float32).astype(np.float64)`（模拟硬件 `cfg_rope_freq` FP32 端口舍入）。
- 返回形状 `(n_pairs,)`、dtype `float64` 的 `np.ndarray`。
  - 默认参数下 `low = 16`, `high = 29`, `scale = 1048576 / 24576 = 42.666666...`。

### 3.2 高精度相位计算 `compute_phase_fp64(pos, freqs_fp32) -> np.ndarray[float64]`
- 先将 `freqs_fp32` 按 `np.asarray(freqs_fp32, dtype=np.float32).astype(np.float64)` 统一对齐到 FP32 表值。
- 计算 `phi = (np.asarray(pos, dtype=np.float64)[..., None] * freqs) % (2 * pi)`（若 `pos` 为标量则返回形状 `(n_pairs,)`，若 `pos` 形状为 `S` 则返回 `S + (n_pairs,)`）。

### 3.3 FP32 相位陷阱模拟 `compute_phase_fp32_trap(pos, freqs_fp32) -> np.ndarray[float64]`
- 严格以 FP32 计算乘积与取模：
  `pos32 = np.asarray(pos, dtype=np.float32)`，`f32 = np.asarray(freqs_fp32, dtype=np.float32)`，`two_pi32 = np.float32(2.0 * np.pi)`，
  `phi32 = (pos32[..., None] * f32) % two_pi32`，最终转为 `float64` 返回（与 `compute_phase_fp64` 同形状）。

### 3.4 相位陷阱分析器 `analyze_phase_trap(positions, freqs_fp32, freqs_fp64=None) -> dict`
- 输入 `positions` 为一维非空整数位置数组（长度 `T >= 1`）。
- 定义圆周最小角差：`wrap_diff(a, b) = abs(((a - b + pi) % (2 * pi)) - pi)`，取值在 `[0, pi]`。
- 计算 `phi_ref = compute_phase_fp64(positions, freqs_fp32)` 与 `phi_trap = compute_phase_fp32_trap(positions, freqs_fp32)`，得到角差矩阵 `err = wrap_diff(phi_trap, phi_ref)`（形状 `(T, n_pairs)`）。
- 找出 `err` 的最大值位置 `(t_idx, p_idx)`（按行优先 argmax），以及 `max_cos_err_fp32 = max(|cos(phi_trap) - cos(phi_ref)|)`、`max_sin_err_fp32 = max(|sin(phi_trap) - sin(phi_ref)|)`。
- 若提供 `freqs_fp64`（非 `None`）：计算 `phi_f64_tbl = (pos_f64[:, None] * np.asarray(freqs_fp64, dtype=np.float64)) % (2*pi)`，求 `max_table_round_phase_err_rad = max(wrap_diff(phi_ref, phi_f64_tbl))`；若 `freqs_fp64 is None` 则该字段为 `0.0`。
- 返回字典：
  ```python
  {
      "max_phase_err_fp32_rad": float,
      "max_cos_err_fp32": float,
      "max_sin_err_fp32": float,
      "worst_pos_fp32": int,    # int(positions[t_idx])，即实际 token 位置值（非数组下标 t_idx）
      "worst_pair_fp32": int,   # int(p_idx)，频率对下标 0 .. n_pairs - 1
      "max_table_round_phase_err_rad": float,
  }
  ```

### 3.5 Half-Split RoPE 旋转 `rope_rotate_half(x_rot, pos, freqs_fp32) -> np.ndarray[float64]`
- 输入 `x_rot` 末维必须为 `d_rot = 2 * len(freqs_fp32)`（转为 `float64`）；`pos` 为标量或与 `x_rot.shape[:-1]` NumPy 广播兼容的位置数组。
- 使用 `phi = compute_phase_fp64(pos, freqs_fp32)`，`x1 = x_rot[..., :half]`，`x2 = x_rot[..., half:]`：
  - `out[..., :half] = x1 * cos(phi) - x2 * sin(phi)`
  - `out[..., half:] = x2 * cos(phi) + x1 * sin(phi)`
- 必须严格保持每对 `(x_i, x_{i+half})` 的欧氏模长不变。

## 4. 公开样例

见 `public/cases.json`。

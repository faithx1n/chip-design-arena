# 追溯矩阵：a02-rope-1m-phase-trap

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3.1 默认 1M YaRN 频率表与 FP32 舍入对齐 | `G1-1_default_yarn_table` | G1-1 |
| §3.1 参数化 YaRN NTK-by-parts 与 `scale <= 1` 退化分支 | `G1-2_parametric_yarn` | G1-2 |
| §3.2–§3.4 FP64 相位、FP32 相位陷阱、环形角差与表舍入误差 | `G1-3_phase_trap_analysis` | G1-3 |
| §3.5 Half-split RoPE 旋转、正交模长保持与非交错配对校验 | `G1-4_rope_rotate_half` | G1-4 |
| §3.1 非法配置 `ValueError` 拦截 | `G1-5_invalid_args` | G1-5 |

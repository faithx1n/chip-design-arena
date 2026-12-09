# 追溯矩阵：b08-quarter-wave-exp-lut

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2.1 四分之一波 + `2^(-f)` ROM 总比特预算与防绕过依赖检查 | `G0-1_rom_budget_and_lut_dependency` | G0-1 |
| §2.2 全象限/大相位 Sin/Cos 精度 (`<= 2e-4`) 与象限边界 | `G0-2_sincos_accuracy_and_symmetry` | G0-2 |
| §2.3 `[-16, 0]` 指数精度 (`<= 3e-4`)、`exp(0)==1.0` 与单调非递增 | `G0-3_exp_accuracy_monotonic_and_params` | G0-3 |
| 交付契约与安全边界 | 独立沙箱执行、超时与非法接口拦截 | 评分器入口与负例拦截 |

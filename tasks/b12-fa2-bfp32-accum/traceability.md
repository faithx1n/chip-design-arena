# 追溯矩阵：b12-fa2-bfp32-accum

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 块浮点位宽、共享指数、零页内除法与累加器输出一致性 | `G0-1_bfp32_structure_and_consistency` | G0-1 |
| §1–2 `random` / `all_negative` / `sharp_softmax` / `outliers` 逐元素误差预算 | `G0-2_hidden_distributions_elementwise` | G0-2 |
| §1–2 全分布系统增益偏移控制 (`gain_err <= 5e-4`) | `G0-3_gain_bias_budget` | G0-3 |
| 交付契约与安全边界 | 独立沙箱执行、超时与非法接口拦截 | 评分器入口与负例拦截 |

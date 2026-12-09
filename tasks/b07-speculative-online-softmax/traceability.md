# 追溯矩阵：b07-speculative-online-softmax

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 推测式快路径跳过与慢路径回退重缩放数学等价性 | `G0-1_math_equivalence_fp64` | G0-1 |
| §2 降序/升序/混合分布及非零 threshold 的逐页路径与跳过统计 | `G0-2_exact_skip_statistics` | G0-2 |
| §2 隐藏极端平移分数（±1000）、全负分与单页退化边界 | `G0-3_hidden_stress_distributions` | G0-3 |
| 交付契约与安全边界 | 独立沙箱执行、超时与非法接口拦截 | 评分器入口与负例拦截 |

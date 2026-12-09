# 追溯矩阵：h02-sincos-exp-dpv

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §2 顶层名 `dpv_exp`、实例化 `exp_lut_unit`、禁止重定义 DUT | 评分器静态拦截 + `sby` `prep -top dpv_exp` | G3-1 |
| §1 零点精确性、全局单调性、非零下界与防回绕 | `sby prove` on clean DUT -> PASS | G3-1 |
| §1 防虚假通过覆盖可达 | `sby cover` on clean DUT -> PASS | G3-2 |
| §1 故障注入反例检出（零点错/单调毛刺/无符号回绕） | `sby prove` on 3 hidden mutants -> 3/3 FAIL | G3-3 |

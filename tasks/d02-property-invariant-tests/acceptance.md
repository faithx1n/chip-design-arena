# 验收标准：d02-property-invariant-tests

## 交付物
提交目录中放置 `test_invariants.py`，导出 `run_invariant_checks(rope_fn, softmax_fn, attn_fn) -> dict`。

## 门禁与判据
| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G0 (`G0_pure_invariant_ast`) | 纯代数不变量与安全静态 AST 审计：禁止直接或通过 `getattr` 调用 `cos`/`sin`/`tan`/`exp`/`expm1`/`exp2`/`softmax` 等闭式参考函数重算公式；同时禁止调用 `exec`/`eval`/`compile`/`__import__` 或导入 `importlib`/`marshal`/`pickle`/`ctypes`/`subprocess` | 0 违例（违例直接判 `0.0` 分） |
| G2-1 (`G2-1_clean_refs_0_fp`) | 洁净参考实现（含多组等价实现）零误报校验 | 全部返回 `passed=True`、`len(checks) >= 3` 且 `failed=[]`（0 误报） |
| G2-2 (`G2-2_bugs_4_of_4_caught`) | 4 个隐藏缺陷实现：M4 Bug #5 RoPE 就地视图覆写、Interleaved 替代 Half-Split RoPE、Softmax 漏减最大值、Attention 漏除 `sqrt(d)` | 4/4 全部返回 `passed=False` 且 `failed` 非空（100% 检出） |

## 效率连续评分（Fusion Board B）
全部硬门禁通过后，基础分 `60.0`，以参考基线（`eval_elems = 25`、`ast_nodes = 400` 锚定 `80.00` 分）按确定性指标计算连续得分 `(60.0, 100.0)`：
- `eval_elems`：单轮洁净基准上调用 `rope_fn` / `softmax_fn` / `attn_fn` 累计处理的输入张量元素总数（越小越优）；
- `ast_nodes`：去除注释与文档字符串后的有效 Python AST 节点数（越小越优）。

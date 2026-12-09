# 验收标准：b07-speculative-online-softmax

## 交付物
提交目录中放置 `spec_softmax.py`，导出 `speculative_online_softmax(page_scores, page_values, threshold=0.0) -> dict`。

## 门禁与判据
| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G0-1 | 降序/升序/混合分布上的 FP64 数学等价性（含极大/极小平移分数防溢出） | `max(|output - ref|) <= 1e-12` |
| G0-2 | 精确的快/慢路径触发与 rescale 跳过统计（降序 `skip_rate=1.0`，严格升序 `skip_rate=0.0`，混合与正 `threshold` 精确逐页匹配） | `fast_path_pages`、`slow_path_pages`、`per_page_path`、`final_m` 100% 精确匹配 |
| G0-3 | 隐藏多规模随机、全负分、极大平移（`±1000`）与单页边界场景 | 100% 通过且无 NaN/Inf |

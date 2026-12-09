# 验收标准：b02-asymmetric-page-buffer

## 交付物
提交目录中放置 `page_buffer.py`，导出 `size_page_buffer`、`pack_page`、`unpack_page`。

## 门禁与判据
| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G0-1 | 默认 MSA2 规格（16 token, 64+192 维, 单页/Ping-Pong）SRAM 字节数与节省率（`62.5% > 60%`） | 整数字节 100% 精确匹配，`saving_ratio` 误差 ≤ 1e-9 |
| G0-2 | 位精确 24-bit Q10.12 小端打包/符号扩展解包、饱和边界及全 256 FP8 字节无损透传 | `rot_bytes`/`val_bytes` 字节级完全一致，范围内往返误差 ≤ `2^-13` |
| G0-3 | 多组隐藏参数化维度/页数与 `±448·√2`/极端过载饱和测试 | 100% 精确通过（防硬编码） |

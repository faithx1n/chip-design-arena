# 验收标准：a01-page-alignment-layout

## 交付物
提交目录中放置 `layout.py`，导出 `compute_layout_geometry`、`pack_q_beats`、`unpack_q_beats`、`pack_kv_pages_beats`、`unpack_kv_pages_beats`、`pack_o_beats`、`unpack_o_beats`。

## 门禁与判据

| 门禁 | 检查内容 | 通过判据 |
|---|---|---|
| G1-1 | 全尺寸（`H_Q=128, N=128, bus=64`）与参数化几何拍数计算及 4 KiB 页对齐校验 | 100% 精确匹配 |
| G1-2 | Q 载荷小端字节序、行优先下标 `h*256+d` 精确拍位值与往返一致 | 100% 比特级匹配 |
| G1-3 | KV 页 4096 B（无 scale/zp）`t*256+d` 精确拍位值与多页往返一致 | 100% 比特级匹配 |
| G1-4 | O（FP16）小端双字节序、`h*192+d` 精确拍位值与特殊值（`-0.0`/次正规/`±65504`）往返一致 | 100% 比特级匹配 |
| G1-5 | 隐藏参数化变体（不同 `H_Q`、`N_PAGES`、`bus_bytes`）与非法输入 `ValueError` 拦截 | 100% 匹配 |

全部子项通过得 100 分，任一失败得 0 分。

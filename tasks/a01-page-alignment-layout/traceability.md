# 追溯矩阵：a01-page-alignment-layout

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3.1 几何维度、4096 B 页对齐与参数化拍数计算 | `G1-1_geometry` | G1-1 |
| §3.2 + §3.3 Q 小端 512-bit 拍打包、下标顺序与解包往返 | `G1-2_q_pack_unpack` | G1-2 |
| §3.2 + §3.4 KV 页 4 KiB（无元数据）拍打包、下标顺序与解包往返 | `G1-3_kv_pack_unpack` | G1-3 |
| §3.2 + §3.5 O（FP16）小端字节序、下标顺序与位级精确往返 | `G1-4_o_pack_unpack` | G1-4 |
| §3.1–§3.5 参数化总线宽度/头数变体与非法入参 `ValueError` | `G1-5_parametric_and_errors` | G1-5 |

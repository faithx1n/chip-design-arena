# 追溯矩阵：a04-fp8-e4m3-codec

| 规格条款 | 检查项 | 门禁 |
|---|---|---|
| §3.1 全 256 码点解码公式与 `0x80` 负零符号保留 | `test_decode_all_256` | G1-1 |
| §3.1 + §3.2 有限码点编解码往返不变量 | `test_roundtrip_all_254` | G1-2 |
| §3.2 RNE 精确中点向偶数舍入（含零/次正规/正规跨界） | `test_rne_all_midpoints` | G1-3 |
| §3.2 饱和截断（含 `±inf`）、下溢负零保留与 NaN 编码 | `test_saturation_underflow_nan` | G1-4 |
| §3.1 + §3.2 多维数组形状与 `uint8`/`float64` 类型 | `test_random_shapes` | G1-5 |

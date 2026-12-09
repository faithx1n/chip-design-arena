# 任务 A01：MSA2 4 KiB 页对齐 FP8 E4M3 布局与 512-bit 总线拍编解码建模

## 1. 背景与目标

MSA2 主分支采用 `H_q = 128` 查询头共享 `H_kv = 1` 个 256 维缓存向量（前 64 维为旋转子空间、后 192 维为非旋转 Value），并采用**无 scale / zero-point 元数据**的纯 FP8 E4M3 存储（1 字节/元素）。每个 16-token KV 块恰好占用 `16 × 256 × 1 B = 4096 B`（一个 4 KiB SSD 页）。顶层 AXI4-Stream 数据通路默认以 512-bit（64 B）小端字节序传输 Q、KV 页与 FP16 输出 O。

你需要交付一个独立、确定、支持参数化 `H_Q` / `N_PAGES` / `bus_bytes` 的 Python 模块 `layout.py`。

## 2. 固定与放开

| 固定（评测依赖） | 放开（实现自由） |
|---|---|
| 模块文件名 `layout.py` 及全部 7 个导出函数签名 | 内部字节拆分与位打包算法 |
| 4096 B/页（无 scale/zp）、小端字节序、行优先下标规则 | 纯 Python 或 NumPy 向量化实现 |
| 非法形状或非整除总线的 `ValueError` 检查 | 辅助函数组织方式 |

## 3. 精确规格

固定维度常量：`D_HEAD = 256`、`D_ROT = 64`、`D_VAL = 192`、`BLOCK_TOKENS = 16`、`PAGE_BYTES = 4096`。

### 3.1 几何与拍数计算 `compute_layout_geometry(h_q=128, n_pages=128, bus_bytes=64) -> dict`
- 约束：`h_q >= 1`、`n_pages >= 1`、`bus_bytes >= 1`（均为整数）；且 `h_q * 256`、`4096`、`h_q * 192 * 2` 均必须能被 `bus_bytes` 整除，否则抛出 `ValueError`。
- 返回字典包含以下精确键值：
  - `h_q` (`int`), `n_pages` (`int`), `bus_bytes` (`int`)
  - `d_head`: `256`, `d_rot`: `64`, `d_val`: `192`, `block_tokens`: `16`, `page_bytes`: `4096`
  - `q_bytes`: `h_q * 256`
  - `q_beats`: `q_bytes // bus_bytes`（默认 512）
  - `kv_page_beats`: `4096 // bus_bytes`（默认 64）
  - `kv_total_bytes`: `n_pages * 4096`
  - `kv_total_beats`: `n_pages * (4096 // bus_bytes)`（默认 8192）
  - `o_bytes`: `h_q * 192 * 2`
  - `o_beats`: `o_bytes // bus_bytes`（默认 768）
  - `page_aligned`: `True`（`4096 % 4096 == 0` 且无页外元数据）

### 3.2 小端字节序总线拍约定
- 任意字节流 `B[0 .. L-1]` 按每拍 `bus_bytes` 字节切片，第 `k` 拍字节为 `B[k*bus_bytes : (k+1)*bus_bytes]`。
- 每拍转为无符号 Python `int`（**小端序**）：`beat = sum(b_i << (8 * i) for i, b_i in enumerate(chunk))`，即载荷第 0 字节位于 `tdata[7:0]`。

### 3.3 Q 编解码
- `pack_q_beats(q_bits, bus_bytes=64) -> list[int]`：
  - `q_bits` 形状必须为 `(H_Q, 256)`（`H_Q >= 1`），元素按 `uint8` 解释；字节下标为 `h * 256 + d`（`h` 为外层、`d` 为内层）。形状或整除不合法时抛出 `ValueError`。
- `unpack_q_beats(beats, h_q=128, bus_bytes=64) -> np.ndarray[uint8]`：
  - 精确逆变换，返回形状 `(h_q, 256)`、`dtype=np.uint8`。若 `len(beats) != (h_q * 256) // bus_bytes` 或拍值越界（`< 0` 或 `>= (1 << (8 * bus_bytes))`）则抛出 `ValueError`。

### 3.4 KV 页编解码（4 KiB 纯 FP8 页，无 scale/zp）
- `pack_kv_pages_beats(kv_bits, bus_bytes=64) -> list[list[int]]`：
  - `kv_bits` 形状必须为 `(N, 16, 256)`（`N >= 1`），`dtype=uint8`；每页字节下标为 `t * 256 + d`（`t in [0, 16)`, `d in [0, 256)`），总计恰好 `4096` 字节。
  - 返回长度 `N` 的列表，每项为长度 `4096 // bus_bytes` 的小端整数拍列表。
- `unpack_kv_pages_beats(page_beats, bus_bytes=64) -> np.ndarray[uint8]`：
  - 精确逆变换，返回形状 `(N, 16, 256)`、`dtype=np.uint8`。若 `page_beats` 为空、任意页拍数不等于 `4096 // bus_bytes` 或任意拍整数值越界（`< 0` 或 `>= (1 << (8 * bus_bytes))`）则抛出 `ValueError`。

### 3.5 O（FP16）编解码
- `pack_o_beats(o_fp16, bus_bytes=64) -> list[int]`：
  - `o_fp16` 形状必须为 `(H_Q, 192)`（`H_Q >= 1`），按 IEEE-754 小端 FP16（`dtype='<f2'`，2 字节/元素）序列化；元素下标为 `h * 192 + d`（字节下标 `2 * (h * 192 + d)` 与 `2 * (h * 192 + d) + 1`）。形状或整除不合法时抛出 `ValueError`。
- `unpack_o_beats(beats, h_q=128, bus_bytes=64) -> np.ndarray[float16]`：
  - 精确逆变换，返回形状 `(h_q, 192)`、`dtype=np.float16`，逐比特保留原始 FP16 位模式（含 `-0.0`、`±65504`、次正规数）。若 `len(beats) != (h_q * 192 * 2) // bus_bytes` 或拍值越界则抛出 `ValueError`。

## 4. 公开样例

见 `public/cases.json`（注：公开样例 `geometry_cases` 的 `expected` 仅列出 9 个核心校验子键，`compute_layout_geometry` 实际返回字典须完整包含 §3.1 列出的全部 16 个键）。

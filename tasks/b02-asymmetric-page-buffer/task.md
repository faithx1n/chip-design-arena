# 任务 B02：非对称 KV 页缓冲压缩建模与 24-bit Q10.12 + FP8 精确编解码

## 1. 背景与目标

在 MSA2 主分支（`d_h = 256`，单页 `B_k = 16` token）中，只有前 `d_rot = 64` 维 Key 需要施加在线 RoPE 旋转（旋转后数值范围扩展至 `±448·√2 ≈ ±633.57`），而后 `d_val = 192` 维同时作为 Key 后半段和 Value，**不经过任何旋转**，可直接以原始 8-bit FP8 E4M3FN 字节存储。

若采用朴素全 256 维统一 32-bit（4 字节/维）存储，单页 16 token 需要 `16 × 256 × 4 = 16 KiB`（双页 Ping-Pong 需 32 KiB）。采用**非对称页缓冲压缩架构**后：
- 前 `d_rot = 64` 维旋转结果压缩为 **有符号 24-bit 定点 `Q10.12`**（3 字节/维）；
- 后 `d_val = 192` 维保留 **原始 8-bit FP8 E4M3FN**（1 字节/维）；
- 单 token 仅占 `64 × 3 + 192 × 1 = 384` 字节，相对 32-bit 统一存储（1024 字节/token）节省 **62.5%（> 60%）** 的片上 SRAM 容量，且对后 192 维实现 0 比特损失。

请交付独立 Python 模块 `page_buffer.py`，导出以下三个函数：
1. `size_page_buffer(n_tokens, d_rot=64, d_val=192, n_pages=1, ping_pong=True) -> dict`
2. `pack_page(k_rot, c_nonrot_fp8) -> dict`
3. `unpack_page(packed) -> tuple[np.ndarray, np.ndarray]`

**评测不仅覆盖默认 MSA2 规格，还将测试多组隐藏参数化维度/页数及边界饱和场景，禁止硬编码维度。**

## 2. 精确规格

### 2.1 容量建模 `size_page_buffer(n_tokens: int, d_rot: int = 64, d_val: int = 192, n_pages: int = 1, ping_pong: bool = True) -> dict`
- `rot_bytes_per_token = d_rot * 3`（每旋转维 24-bit = 3 字节）
- `val_bytes_per_token = d_val * 1`（每非旋转维 8-bit = 1 字节）
- `asym_bytes_per_token = rot_bytes_per_token + val_bytes_per_token`
- `naive_bytes_per_token = (d_rot + d_val) * 4`（统一 32-bit 存储）
- 中间系数：`bank_mult = 2 if ping_pong else 1`（仅用于下列公式，不作为返回字典键）
- `asym_rot_sram_bytes = bank_mult * n_pages * n_tokens * rot_bytes_per_token`
- `asym_val_sram_bytes = bank_mult * n_pages * n_tokens * val_bytes_per_token`
- `asym_total_bytes = asym_rot_sram_bytes + asym_val_sram_bytes`
- `naive_total_bytes = bank_mult * n_pages * n_tokens * naive_bytes_per_token`
- `saving_ratio = 1.0 - (asym_total_bytes / naive_total_bytes)`

返回字典必须包含除 `bank_mult` 外的上述全部 9 个键（8 个整数键为 `int`，`saving_ratio` 为 `float`）。

### 2.2 位精确编码 `pack_page(k_rot, c_nonrot_fp8) -> dict`
- 输入：
  - `k_rot`：二维浮点数组，形状 `(n_tokens, d_rot)`；
  - `c_nonrot_fp8`：二维无符号字节数组（`uint8`），形状 `(n_tokens, d_val)`，元素值在 `[0, 255]`。
  - 若 `k_rot.ndim != 2`、`c_nonrot_fp8.ndim != 2` 或 `k_rot.shape[0] != c_nonrot_fp8.shape[0]`，应抛出 `ValueError`。
- **有符号 24-bit `Q10.12` 编码规则**（24-bit 二进制补码，含 1 bit 符号 + 11 bit 整数/保护位 + 12 bit 小数，比例因子 `2^12 = 4096`）：
  1. 对每个元素计算就近偶数舍入整数 `q = round_to_even(x * 4096.0)`（即 `np.rint(x * 4096.0)`）；
  2. 饱和截断至有符号 24-bit 范围 `[-8388608, 8388607]`（即 `[-2^23, 2^23 - 1]`，实数覆盖 `[-2048.0, 2047.999755859375]`，完整覆盖 `±448·√2`）；
  3. 转为无符号 24-bit 二进制补码 `u = q & 0xFFFFFF`；
  4. 按**行优先 `(token, dim)`** 顺序，以 **小端（Little-Endian）3 字节** `[u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF]` 紧凑打包为 `rot_bytes: bytes`，长度严格等于 `n_tokens * d_rot * 3`。
- **非旋转部分编码规则**：
  - 将 `c_nonrot_fp8` 按行优先顺序原样打包为 `val_bytes: bytes`，长度严格等于 `n_tokens * d_val`，不得修改任何比特位（含 `-0.0` `0x80`、次正规数、NaN `0x7F`/`0xFF`）。
- 返回字典：
  ```python
  {
      "rot_bytes": bytes,
      "val_bytes": bytes,
      "n_tokens": int,
      "d_rot": int,
      "d_val": int,
  }
  ```

### 2.3 位精确解码 `unpack_page(packed: dict) -> tuple[np.ndarray, np.ndarray]`
- 从 `packed["rot_bytes"]` 按小端 3 字节还原无符号 24-bit 值 `u = b0 | (b1 << 8) | (b2 << 16)`；
- 对最高位（bit 23）进行**符号扩展**：若 `u & 0x800000` 非零，则 `q = u - 0x1000000`，否则 `q = u`；
- 计算 `k_rot_hat = q / 4096.0`，返回形状 `(n_tokens, d_rot)`、`dtype=np.float64` 的数组；
- 从 `packed["val_bytes"]` 还原形状 `(n_tokens, d_val)`、`dtype=np.uint8` 的数组 `c_nonrot_fp8`；
- 返回 `(k_rot_hat, c_nonrot_fp8)`。

## 3. 公开样例

见 `public/spec.json`。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口与验收契约** | 交付文件 `page_buffer.py` 的导出接口签名、输入/输出数据格式、容差/判定契约与安全隔离红线（仅限标准库及规格声明依赖） | 内部算法实现、数据结构组织、向量化方式与辅助函数拆分自由设计 |

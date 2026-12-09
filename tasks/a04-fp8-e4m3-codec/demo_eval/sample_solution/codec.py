"""参考解：a04-fp8-e4m3-codec（全 256 码点精确解码 + IEEE RNE 向量化编码）。"""

import math
import numpy as np


def _build_table():
    tbl = np.zeros(256, dtype=np.float64)
    for b in range(256):
        s = -1.0 if (b >> 7) else 1.0
        e = (b >> 3) & 0xF
        m = b & 0x7
        if e == 15 and m == 7:
            tbl[b] = np.nan
        elif e == 0:
            tbl[b] = math.copysign((m / 8.0) * (2.0 ** -6), s)
        else:
            tbl[b] = s * (1.0 + m / 8.0) * (2.0 ** (e - 7))
    return tbl


_TABLE = _build_table()
_POS_CODES = np.arange(0, 127, dtype=np.uint8)
_POS_VALS = _TABLE[_POS_CODES]


def fp8_decode(bits):
    arr = np.asarray(bits, dtype=np.uint8)
    return _TABLE[arr].copy()


def fp8_encode(x):
    arr = np.asarray(x, dtype=np.float64)
    flat = arr.reshape(-1)
    is_nan = np.isnan(flat)
    sign_bit = np.where(np.signbit(flat), np.uint8(0x80), np.uint8(0x00))
    av = np.abs(flat)

    idx = np.clip(np.searchsorted(_POS_VALS, av), 1, len(_POS_VALS) - 1)
    lo = _POS_VALS[idx - 1]
    hi = _POS_VALS[idx]
    d_lo = av - lo
    d_hi = hi - av

    lo_code = _POS_CODES[idx - 1]
    hi_code = _POS_CODES[idx]
    tie_pick_hi = (hi_code & 1) == 0
    pick_hi = (d_hi < d_lo) | ((d_hi == d_lo) & tie_pick_hi)
    mag = np.where(pick_hi, hi_code, lo_code)
    mag = np.where(av >= 448.0, np.uint8(0x7E), mag)
    mag = np.where(av == 0.0, np.uint8(0x00), mag)

    out = sign_bit | mag
    out = np.where(is_nan, np.uint8(0x7F), out)
    return out.astype(np.uint8).reshape(arr.shape)

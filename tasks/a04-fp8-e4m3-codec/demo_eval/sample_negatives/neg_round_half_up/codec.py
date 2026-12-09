"""负例 1：中点采用远离零舍入（非 RNE），应被 G1-3 捕获。"""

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
    return _TABLE[np.asarray(bits, dtype=np.uint8)].copy()


def fp8_encode(x):
    arr = np.asarray(x, dtype=np.float64)
    flat = arr.reshape(-1)
    sign_bit = np.where(np.signbit(flat), np.uint8(0x80), np.uint8(0x00))
    av = np.abs(flat)
    idx = np.clip(np.searchsorted(_POS_VALS, av), 1, len(_POS_VALS) - 1)
    # BUG: 中点一律选 hi_code（远离零舍入，不是 RNE）
    mag = np.where((_POS_VALS[idx] - av) <= (av - _POS_VALS[idx - 1]), _POS_CODES[idx], _POS_CODES[idx - 1])
    mag = np.where(av >= 448.0, np.uint8(0x7E), mag)
    out = np.where(np.isnan(flat), np.uint8(0x7F), sign_bit | mag)
    return out.astype(np.uint8).reshape(arr.shape)

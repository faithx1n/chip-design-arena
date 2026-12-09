"""负例 2：次正规数指数写错为 2^-7（应为 2^-6），应被 G1-1 捕获。"""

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
            # BUG: 次正规数指数错用 2^-7
            tbl[b] = math.copysign((m / 8.0) * (2.0 ** -7), s)
        else:
            tbl[b] = s * (1.0 + m / 8.0) * (2.0 ** (e - 7))
    return tbl


_TABLE = _build_table()


def fp8_decode(bits):
    return _TABLE[np.asarray(bits, dtype=np.uint8)].copy()


def fp8_encode(x):
    return np.zeros(np.asarray(x).shape, dtype=np.uint8)

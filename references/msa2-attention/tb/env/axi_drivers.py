"""Configurable AXI4-Stream Drivers for msa2_attention V3 (Pre-Rotated KV + BF16 Output)."""

from __future__ import annotations

import numpy as np
from cocotb.triggers import RisingEdge

BUS_BYTES = 64


def split_beats(raw: bytes) -> list[bytes]:
    assert len(raw) % BUS_BYTES == 0
    return [raw[i:i + BUS_BYTES] for i in range(0, len(raw), BUS_BYTES)]


def _sig_int(sig, name: str) -> int:
    v = sig.value
    if not v.is_resolvable:
        raise AssertionError(f"X/Z detected on port {name}: {v}")
    return int(v)


def bf16_u16_to_f64(raw_u16: np.ndarray) -> np.ndarray:
    u32 = raw_u16.astype(np.uint32) << np.uint32(16)
    return u32.view(np.float32).astype(np.float64)


async def drive_axi_stream(
    dut,
    tdata,
    tvalid,
    tready,
    tlast,
    payload: bytes,
    *,
    tuser=None,
    tuser_on_last: bool = False,
    bubble_mode: str = 'none',
    rng: np.random.Generator | None = None,
    max_beats: int | None = None,
):
    beats = split_beats(payload)
    n = len(beats)
    limit = n if max_beats is None else min(n, max_beats)
    boundary_pts = {0, max(1, n // 2), max(1, n - 1)}

    for i in range(limit):
        insert_bubble = 0
        if bubble_mode == 'boundary_stall' and i in boundary_pts:
            insert_bubble = 2
        elif bubble_mode == 'random' and rng is not None and rng.random() < 0.20:
            insert_bubble = int(rng.integers(1, 3))

        if insert_bubble > 0:
            tvalid.value = 0
            tlast.value = 0
            if tuser is not None:
                tuser.value = 0
            for _ in range(insert_bubble):
                await RisingEdge(dut.clk)

        is_last = (i == n - 1)
        tdata.value = int.from_bytes(beats[i], 'little')
        tvalid.value = 1
        tlast.value = 1 if is_last else 0
        if tuser is not None:
            tuser.value = 1 if (tuser_on_last and is_last) else 0

        while True:
            await RisingEdge(dut.clk)
            if _sig_int(tready, 'tready') == 1:
                break

    tvalid.value = 0
    tlast.value = 0
    if tuser is not None:
        tuser.value = 0


async def collect_output_stream(
    dut,
    monitor,
    *,
    expected_beats: int = 768,
    bp_mode: str = 'none',
    rng: np.random.Generator | None = None,
    watchdog_cycles: int = 2000000,
    stop_after_beats: int | None = None,
    hold_tlast_cycles: int = 0,
) -> tuple[np.ndarray, np.ndarray]:
    """Drive m_o_tready under configured backpressure mode and collect raw BF16 output."""
    out = bytearray()
    beat_idx = 0
    stall_rem = 0
    stalled_this_beat = False
    start_cyc = monitor.cyc
    got_last = False

    burst_beats = {0: 6, 5: 24, 6: 12, expected_beats // 2: 24}
    random_force = {0, 1, 5, 6, expected_beats - 2, expected_beats - 1}

    while not got_last:
        if stop_after_beats is not None and beat_idx >= stop_after_beats:
            if hold_tlast_cycles > 0:
                dut.m_o_tready.value = 0
                for _ in range(hold_tlast_cycles):
                    await RisingEdge(dut.clk)
            return np.empty(0, dtype=np.float64), np.empty(0, dtype=np.uint16)

        if stall_rem > 0:
            ready = 0
            stall_rem -= 1
        elif bp_mode == 'burst_24cyc' and (beat_idx in burst_beats) and not stalled_this_beat:
            ready = 0
            stall_rem = burst_beats[beat_idx] - 1
            stalled_this_beat = True
        elif bp_mode == 'tlast_stall' and (beat_idx == expected_beats - 1) and not stalled_this_beat:
            ready = 0
            stall_rem = 7
            stalled_this_beat = True
        elif bp_mode == 'random' and (beat_idx in random_force) and not stalled_this_beat:
            ready = 0
            stall_rem = 1
            stalled_this_beat = True
        elif bp_mode == 'random' and rng is not None and rng.random() < 0.35:
            ready = 0
        else:
            ready = 1

        dut.m_o_tready.value = ready
        await RisingEdge(dut.clk)

        if monitor.cyc - start_cyc > watchdog_cycles:
            raise AssertionError(
                f"Watchdog timeout after {watchdog_cycles} cycles waiting for m_o_tlast (got {beat_idx}/{expected_beats})"
            )

        tv = _sig_int(dut.m_o_tvalid, 'm_o_tvalid')
        if tv == 1 and ready == 1:
            cur_data = _sig_int(dut.m_o_tdata, 'm_o_tdata')
            cur_last = _sig_int(dut.m_o_tlast, 'm_o_tlast')
            out += cur_data.to_bytes(BUS_BYTES, 'little')
            beat_idx += 1
            stalled_this_beat = False
            if cur_last == 1:
                got_last = True
                monitor.last_o_end_cyc = monitor.cyc

    dut.m_o_tready.value = 0
    expected_bytes = expected_beats * BUS_BYTES
    assert len(out) == expected_bytes, (
        f"Output byte count mismatch: expected {expected_bytes}, got {len(out)}"
    )
    raw_u16 = np.frombuffer(bytes(out), dtype=np.uint16).copy()
    exp8 = (raw_u16 >> 7) & 0xFF
    assert not np.any(exp8 == 0xFF), "Output contains BF16 NaN or Inf"
    arr_f64 = bf16_u16_to_f64(raw_u16)
    return arr_f64, raw_u16

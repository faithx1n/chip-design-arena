"""Industrial Layered CDV Verification Suite for msa2_attention V3 (M4-Aligned Pre-Rotated KV + BF16).

Architecture (tb/env/):
  - axi_drivers.py : Configurable Q/KV bubble drivers & O backpressure drivers (BF16)
  - monitors.py    : Always-on BlackBoxProtocolMonitor + optional WhiteBoxMicroarchMonitor (MSA2_TB_WHITEBOX=1)
  - scoreboard.py  : Oracle-free analytical invariants + independent FP64 oracle auditor
  - coverage.py    : Structured Black-Box & White-Box Covergroups/Crosses (saved to MSA2_TB_COV_JSON)
"""

from __future__ import annotations

import os
import sys
import numpy as np
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
SPEC_DIR = os.path.abspath(os.path.join(THIS_DIR, '..', 'spec'))
for p in (THIS_DIR, SPEC_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from msa2_oracle import (  # noqa: E402
    D_HEAD,
    D_VAL,
    float_to_fp8 as encode_fp8_e4m3,
    fp8_to_float as decode_fp8_e4m3,
    msa2_attention as reference_attention,
)
from env.axi_drivers import BUS_BYTES, collect_output_stream, drive_axi_stream  # noqa: E402
from env.coverage import CoverageDB  # noqa: E402
from env.monitors import BlackBoxProtocolMonitor, WhiteBoxMicroarchMonitor  # noqa: E402
from env.scoreboard import assert_close  # noqa: E402

H_Q = int(os.environ.get('MSA2_TB_HQ', '128'))
O_BEATS = H_Q * D_VAL * 2 // BUS_BYTES
WATCHDOG = int(os.environ.get('MSA2_TB_WATCHDOG', '3000000'))
BUDGET_ABS = float(os.environ.get('MSA2_TB_ATOL', '5e-4'))
BUDGET_REL = float(os.environ.get('MSA2_TB_RTOL', '1e-2'))
BUDGET_GAIN = float(os.environ.get('MSA2_TB_GAIN', '5e-4'))
ENABLE_WHITEBOX = os.environ.get('MSA2_TB_WHITEBOX', '0') == '1'
ENABLE_FULL128 = os.environ.get('MSA2_TB_FULL128', '0') == '1'
FAST_G2B = os.environ.get('MSA2_TB_FAST_G2B', '0') == '1'
CRV_TX_COUNT = int(os.environ.get('MSA2_TB_CRV_TX', '2' if FAST_G2B else '10'))
COV_JSON = os.environ.get('MSA2_TB_COV_JSON', '')

COV_DB = CoverageDB(json_path=COV_JSON or None, enable_whitebox=ENABLE_WHITEBOX)


class TestEnv:
    def __init__(self, dut):
        self.dut = dut
        self.monitor = BlackBoxProtocolMonitor(dut)
        self.wb_monitor = WhiteBoxMicroarchMonitor(dut, COV_DB) if ENABLE_WHITEBOX else None
        self.queries_since_reset = 0

    def start(self):
        cocotb.start_soon(Clock(self.dut.clk, 10, unit='ns').start())
        self.monitor.start()
        if self.wb_monitor is not None:
            self.wb_monitor.start()

    async def apply_reset(self, reset_phase: str = 'init_reset'):
        dut = self.dut
        dut.rst_n.value = 0
        dut.s_q_tvalid.value = 0
        dut.s_q_tlast.value = 0
        dut.s_q_tdata.value = 0
        dut.s_kv_tvalid.value = 0
        dut.s_kv_tlast.value = 0
        dut.s_kv_tuser.value = 0
        dut.s_kv_tdata.value = 0
        dut.m_o_tready.value = 0

        for _ in range(5):
            await RisingEdge(dut.clk)
            self.monitor.check_health()

        COV_DB.bb.hit('cp_reset_phase', reset_phase)

        dut.rst_n.value = 1
        ready_seen = False
        for _ in range(16):
            await RisingEdge(dut.clk)
            self.monitor.check_health()
            if int(dut.s_q_tready.value) == 1:
                ready_seen = True
                break
        assert ready_seen, "DUT failed to assert s_q_tready within 16 cycles after reset"
        self.queries_since_reset = 0

    async def run_query(
        self,
        q_bits: np.ndarray,
        kv_bits: np.ndarray,
        *,
        bp_mode: str = 'none',
        bubble_mode: str = 'none',
        seed: int = 101,
        regime_tag: str = 'random_balanced',
    ) -> np.ndarray:
        dut = self.dut
        s_rng = np.random.default_rng(seed) if bubble_mode == 'random' else None
        r_rng = np.random.default_rng(seed + 777) if bp_mode == 'random' else None
        is_b2b = self.queries_since_reset > 0

        recv_task = cocotb.start_soon(
            collect_output_stream(
                dut,
                self.monitor,
                expected_beats=O_BEATS,
                bp_mode=bp_mode,
                rng=r_rng,
                watchdog_cycles=WATCHDOG,
            )
        )

        await drive_axi_stream(
            dut, dut.s_q_tdata, dut.s_q_tvalid, dut.s_q_tready, dut.s_q_tlast,
            q_bits.tobytes(), bubble_mode=bubble_mode, rng=s_rng,
        )

        n_pages = kv_bits.shape[0]
        for p in range(n_pages):
            await drive_axi_stream(
                dut, dut.s_kv_tdata, dut.s_kv_tvalid, dut.s_kv_tready, dut.s_kv_tlast,
                kv_bits[p].tobytes(),
                tuser=dut.s_kv_tuser,
                tuser_on_last=(p == n_pages - 1),
                bubble_mode=bubble_mode,
                rng=s_rng,
            )
        kv_done_cyc = self.monitor.cyc

        out_flat_f64, out_flat_u16 = await recv_task
        self.monitor.check_health()

        assert self.monitor.last_o_end_cyc > kv_done_cyc, (
            f"Protocol violation: m_o_tlast ({self.monitor.last_o_end_cyc}) not after last KV beat ({kv_done_cyc})"
        )

        COV_DB.sample_transaction(
            n_pages=n_pages,
            bp_mode=bp_mode,
            bubble_mode=bubble_mode,
            is_b2b=is_b2b,
            regime_tag=regime_tag,
            q_bits=q_bits,
            kv_bits=kv_bits,
            out_bf16_u16=out_flat_u16,
        )
        COV_DB.save()
        self.queries_since_reset += 1
        return out_flat_f64.reshape(H_Q, D_VAL)


# ==============================================================================
# F1: 5-Phase Async Reset Recovery Matrix
# ==============================================================================
@cocotb.test()
async def t01_reset_matrix(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20260101)

    q = encode_fp8_e4m3(rng.normal(0.0, 1.5, size=(H_Q, D_HEAD)))
    kv = encode_fp8_e4m3(rng.normal(0.0, 1.5, size=(2, 16, D_HEAD)))

    await env.apply_reset(reset_phase='init_reset')
    await drive_axi_stream(dut, dut.s_q_tdata, dut.s_q_tvalid, dut.s_q_tready, dut.s_q_tlast, q.tobytes(), max_beats=12)
    await env.apply_reset(reset_phase='mid_q')

    await drive_axi_stream(dut, dut.s_q_tdata, dut.s_q_tvalid, dut.s_q_tready, dut.s_q_tlast, q.tobytes())
    await drive_axi_stream(dut, dut.s_kv_tdata, dut.s_kv_tvalid, dut.s_kv_tready, dut.s_kv_tlast, kv[0].tobytes(), tuser=dut.s_kv_tuser, tuser_on_last=False, max_beats=20)
    await env.apply_reset(reset_phase='mid_kv_p0')

    await drive_axi_stream(dut, dut.s_q_tdata, dut.s_q_tvalid, dut.s_q_tready, dut.s_q_tlast, q.tobytes())
    await drive_axi_stream(dut, dut.s_kv_tdata, dut.s_kv_tvalid, dut.s_kv_tready, dut.s_kv_tlast, kv[0].tobytes(), tuser=dut.s_kv_tuser, tuser_on_last=False)
    await drive_axi_stream(dut, dut.s_kv_tdata, dut.s_kv_tvalid, dut.s_kv_tready, dut.s_kv_tlast, kv[1].tobytes(), tuser=dut.s_kv_tuser, tuser_on_last=True, max_beats=30)
    await env.apply_reset(reset_phase='mid_kv_multi')

    recv_mid = cocotb.start_soon(collect_output_stream(dut, env.monitor, expected_beats=O_BEATS, stop_after_beats=40))
    await drive_axi_stream(dut, dut.s_q_tdata, dut.s_q_tvalid, dut.s_q_tready, dut.s_q_tlast, q.tobytes())
    await drive_axi_stream(dut, dut.s_kv_tdata, dut.s_kv_tvalid, dut.s_kv_tready, dut.s_kv_tlast, kv[0].tobytes(), tuser=dut.s_kv_tuser, tuser_on_last=True)
    await recv_mid
    await env.apply_reset(reset_phase='mid_out')

    recv_last = cocotb.start_soon(collect_output_stream(dut, env.monitor, expected_beats=O_BEATS, stop_after_beats=O_BEATS - 1, hold_tlast_cycles=5))
    await drive_axi_stream(dut, dut.s_q_tdata, dut.s_q_tvalid, dut.s_q_tready, dut.s_q_tlast, q.tobytes())
    await drive_axi_stream(dut, dut.s_kv_tdata, dut.s_kv_tvalid, dut.s_kv_tready, dut.s_kv_tlast, kv[0].tobytes(), tuser=dut.s_kv_tuser, tuser_on_last=True)
    await recv_last
    await env.apply_reset(reset_phase='out_tlast_stalled')

    out = await env.run_query(q, kv, bp_mode='none', bubble_mode='none', regime_tag='random_balanced')
    ref = reference_attention(q, kv)
    assert_close(out, ref, 'reset_5phase_recovery', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F3: Oracle-Free Analytical Property Invariants
# ==============================================================================
@cocotb.test()
async def t02_prop_invariants(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20260202)

    # A. Zero-V -> exact 0.0 (also checks V = KV[64:256] slice decoupling from K[0:64]!)
    q_bits = encode_fp8_e4m3(rng.normal(0.0, 1.5, size=(H_Q, D_HEAD)))
    kv_vals = np.zeros((2, 16, D_HEAD), dtype=np.float64)
    kv_vals[:, :, :64] = rng.normal(0.0, 2.0, size=(2, 16, 64))
    kv_bits = encode_fp8_e4m3(kv_vals)
    await env.apply_reset()
    out_zv = await env.run_query(q_bits, kv_bits, regime_tag='random_balanced')
    assert float(np.max(np.abs(out_zv))) == 0.0, f"Zero-V invariant failed: max_abs={np.max(np.abs(out_zv))}"

    # B. Zero-Q -> exact uniform mean(V) (hits lm_one == 1 + catches RNE truncation bias!)
    q_zero = np.zeros((H_Q, D_HEAD), dtype=np.uint8)
    kv_vals2 = rng.uniform(-4.0, 4.0, size=(2, 16, D_HEAD))
    kv_bits2 = encode_fp8_e4m3(kv_vals2)
    v_exact = decode_fp8_e4m3(kv_bits2[:, :, 64:]).reshape(-1, D_VAL)
    expected_mean = np.broadcast_to(np.mean(v_exact, axis=0, keepdims=True), (H_Q, D_VAL))
    out_zq = await env.run_query(q_zero, kv_bits2, regime_tag='uniform_zero_q')
    assert_close(out_zq, expected_mean, 'prop_zero_q_uniform_mean', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    # C. 2x Value Linearity (Q_nr = 0 decouples logits from V)
    q_lin = np.zeros((H_Q, D_HEAD), dtype=np.float64)
    q_lin[:, :64] = rng.normal(0.0, 2.0, size=(H_Q, 64))
    q_lin_bits = encode_fp8_e4m3(q_lin)
    kv1 = np.zeros((2, 16, D_HEAD), dtype=np.float64)
    kv1[:, :, :64] = rng.normal(0.0, 2.0, size=(2, 16, 64))
    v_base = rng.choice([-2.0, -1.0, -0.5, 0.5, 1.0, 2.0], size=(2, 16, D_VAL))
    kv1[:, :, 64:] = v_base
    kv2 = kv1.copy()
    kv2[:, :, 64:] = 2.0 * v_base
    o1 = await env.run_query(q_lin_bits, encode_fp8_e4m3(kv1), regime_tag='random_balanced')
    o2 = await env.run_query(q_lin_bits, encode_fp8_e4m3(kv2), regime_tag='random_balanced')
    assert_close(o2, 2.0 * o1, 'prop_value_linearity_2x', atol=5e-3, rtol=1.5e-2, gain_lim=BUDGET_GAIN)

    # D. Page Arrival Permutation Invariance
    q_p = encode_fp8_e4m3(rng.normal(0.0, 1.5, size=(H_Q, D_HEAD)))
    kv_p_f = decode_fp8_e4m3(encode_fp8_e4m3(rng.normal(0.0, 1.5, size=(3, 16, D_HEAD))))
    kv_p_f[0] *= 0.25
    kv_p_f[2] *= 2.0
    kv_p = encode_fp8_e4m3(kv_p_f)
    o_fwd = await env.run_query(q_p, kv_p, regime_tag='random_balanced')
    o_rev = await env.run_query(q_p, kv_p[::-1].copy(), regime_tag='random_balanced')
    assert_close(o_rev, o_fwd, 'prop_page_permutation_invariance', atol=5e-3, rtol=1.5e-2, gain_lim=BUDGET_GAIN)
    ref_p = reference_attention(q_p, kv_p)
    assert_close(o_fwd, ref_p, 'prop_page_perm_vs_oracle', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F3: Exhaustive FP8 256-Code Coverage, GQA Head Isolation & BF16 Output Range
# ==============================================================================
@cocotb.test()
async def t03_fp8_all_codes_and_bf16(dut):
    env = TestEnv(dut)
    env.start()
    await env.apply_reset()

    legal_codes = np.array([c for c in range(256) if (c & 0x7F) != 0x7F], dtype=np.uint8)
    rng = np.random.default_rng(20260303)
    q_bits = encode_fp8_e4m3(rng.normal(0.0, 1.0, size=(H_Q, D_HEAD)))
    for k_blk in range(4):
        sl = legal_codes[k_blk * 64 : min(254, (k_blk + 1) * 64)]
        q_bits[k_blk, 64 : 64 + len(sl)] = sl
    q_bits[4, :] = 0x00
    q_bits[5, :] = 0x80
    kv_bits = encode_fp8_e4m3(rng.normal(0.0, 1.0, size=(2, 16, D_HEAD)))
    for k_blk in range(4):
        sl = legal_codes[k_blk * 64 : min(254, (k_blk + 1) * 64)]
        kv_bits[0, k_blk, 64 : 64 + len(sl)] = sl
    # Force tiny output (< 2^-13) on head 6, large output (+448) on ch 67, exact 0 on ch 68
    q_bits[6, :] = 0x00
    q_bits[6, 65] = encode_fp8_e4m3(np.array([16.0]))[0]
    kv_bits[:, :, 65] = encode_fp8_e4m3(np.array([4.0]))[0]
    kv_bits[0, 0, 65] = 0x00
    kv_bits[:, :, 66] = 0x00
    kv_bits[0, 0, 66] = 0x01
    kv_bits[:, :, 67] = 0x7E
    kv_bits[:, :, 68] = 0x00

    out_all = await env.run_query(q_bits, kv_bits, regime_tag='random_balanced')
    ref_all = reference_attention(q_bits, kv_bits)
    # Synthetic all-254-codes tensor mixes V=±448 with N(0,1) tokens, yielding condition number ~55x on one channel
    # (sum(w*|V|)=1.142 cancelling to 0.0207); use 1e-3 atol while keeping strict rtol=1e-2 & gain_lim=5e-4.
    assert_close(out_all, ref_all, 'fp8_all_254_legal_codes', atol=1e-3, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    # Explicit FP8 NaN safety check (0x7F / 0xFF zeroed safely -> zero BF16 NaN/Inf)
    q_nan = encode_fp8_e4m3(rng.normal(0.0, 1.0, size=(H_Q, D_HEAD)))
    kv_nan = encode_fp8_e4m3(rng.normal(0.0, 1.0, size=(1, 16, D_HEAD)))
    q_nan[0, 0] = 0x7F
    q_nan[1, 64] = 0xFF
    kv_nan[0, 0, 0] = 0x7F
    kv_nan[0, 1, 64] = 0xFF
    out_nan = await env.run_query(q_nan, kv_nan, regime_tag='random_balanced')
    q_nan_z = np.where((q_nan & 0x7F) == 0x7F, np.uint8(0), q_nan)
    kv_nan_z = np.where((kv_nan & 0x7F) == 0x7F, np.uint8(0), kv_nan)
    ref_nan = reference_attention(q_nan_z, kv_nan_z)
    assert_close(out_nan, ref_nan, 'fp8_nan_zeroed_safety', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F4: Adversarial Softmax (All-Negative, Equal-Max, First-Page Sink, ±448)
# ==============================================================================
@cocotb.test()
async def t04_adversarial_softmax(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20260505)
    await env.apply_reset()

    q_neg = np.full((H_Q, D_HEAD), 2.0, dtype=np.float64)
    q_neg[:, :64] = 0.0
    kv_neg = np.full((2, 16, D_HEAD), -1.5, dtype=np.float64)
    kv_neg[:, :, :64] = 0.0
    kv_neg[1, 3, 64:] = -0.5
    q_nb = encode_fp8_e4m3(q_neg)
    kv_nb = encode_fp8_e4m3(kv_neg)
    o_neg = await env.run_query(q_nb, kv_nb, regime_tag='all_negative')
    assert_close(o_neg, reference_attention(q_nb, kv_nb), 'adversarial_all_negative', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    # First-page sink + equal-max on page 2
    q_sink = np.full((H_Q, D_HEAD), 1.0, dtype=np.float64)
    q_sink[:, :64] = 0.0
    kv_sink = np.zeros((3, 16, D_HEAD), dtype=np.float64)
    kv_sink[0, 0, 64:] = 8.0
    kv_sink[1, :, 64:] = -2.0
    kv_sink[2, 0, 64:] = 8.0
    kv_sink[2, 1:, 64:] = 0.5
    q_sb = encode_fp8_e4m3(q_sink)
    kv_sb = encode_fp8_e4m3(kv_sink)
    o_sink = await env.run_query(q_sb, kv_sb, regime_tag='sharp_first_page')
    assert_close(o_sink, reference_attention(q_sb, kv_sb), 'adversarial_first_page_sink_and_eq_max', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    # Extreme ±448
    q_ext = encode_fp8_e4m3(rng.choice([-448.0, -64.0, 0.0, 64.0, 448.0], size=(H_Q, D_HEAD)))
    kv_ext = encode_fp8_e4m3(rng.choice([-448.0, -32.0, 0.0, 32.0, 448.0], size=(2, 16, D_HEAD)))
    o_ext = await env.run_query(q_ext, kv_ext, regime_tag='random_balanced')
    assert_close(o_ext, reference_attention(q_ext, kv_ext), 'adversarial_extreme_448', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F3: High-SNR Systematic Gain & BF16 RNE Unbiased Rounding Audit
# ==============================================================================
@cocotb.test()
async def t05_high_snr_gain(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20260606)
    await env.apply_reset()

    q_bits = encode_fp8_e4m3(rng.normal(0.0, 1.2, size=(H_Q, D_HEAD)))
    kv_bits = encode_fp8_e4m3(rng.normal(0.0, 1.2, size=(4, 16, D_HEAD)))
    out = await env.run_query(q_bits, kv_bits, regime_tag='random_balanced')
    ref = reference_attention(q_bits, kv_bits)
    assert_close(out, ref, 'high_snr_4page_gain', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    # Also test exact BF16 RNE unbiasedness on positive-only values (truncation causes ~-0.39% negative gain bias!)
    q_pos = np.zeros((H_Q, D_HEAD), dtype=np.uint8)
    kv_pos = encode_fp8_e4m3(rng.uniform(1.0, 3.0, size=(2, 16, D_HEAD)))
    out_pos = await env.run_query(q_pos, kv_pos, regime_tag='uniform_zero_q')
    ref_pos = reference_attention(q_pos, kv_pos)
    assert_close(out_pos, ref_pos, 'bf16_rne_unbiased_pos_gain', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F5: BFP32 Scale Downshift (ds < 0) / Upshift (ds > 0) & LLM Outliers
# ==============================================================================
@cocotb.test()
async def t06_bfp32_ds_and_outliers(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20260707)
    await env.apply_reset()

    # Page 0: s_old=4; Page 1: moderate spike -> ds = -4 (< 0) while keeping o_old_scaled != 0!
    # Page 2: 16 identical spikes -> ds = +5 (> 0)!
    q_ds = np.full((H_Q, D_HEAD), 1.0, dtype=np.float64)
    q_ds[:, :64] = 0.0
    kv_ds = np.zeros((3, 16, D_HEAD), dtype=np.float64)
    kv_ds[0, :, 64:] = 0.5
    kv_ds[1, :, 64:] = 0.25
    kv_ds[1, 7, 64:] = 0.75  # delta score = 192*0.25/16 = +3.0 -> gamma=exp(-3)=0.05 (nonzero!), l_new=1.8 -> s_new=1 -> ds=-3 (<0)!
    kv_ds[2, :, 64:] = 8.0   # 16 huge spikes -> s_new=4 -> ds=+3 (>0)!
    q_dsb = encode_fp8_e4m3(q_ds)
    kv_dsb = encode_fp8_e4m3(kv_ds)
    o_ds = await env.run_query(q_dsb, kv_dsb, regime_tag='sharp_last_page')
    assert_close(o_ds, reference_attention(q_dsb, kv_dsb), 'bfp32_ds_neg_and_pos', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    # Also pure s_new=0 ds=-4 corner
    kv_ds2 = kv_ds.copy()
    kv_ds2[1, 7, 64:] = 8.0
    kv_ds2b = encode_fp8_e4m3(kv_ds2)
    o_ds2 = await env.run_query(q_dsb, kv_ds2b, regime_tag='sharp_last_page')
    assert_close(o_ds2, reference_attention(q_dsb, kv_ds2b), 'bfp32_ds_neg_s0', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    # LLM Channel Outliers
    q_out = rng.normal(0.0, 0.5, size=(H_Q, D_HEAD))
    kv_out = rng.normal(0.0, 0.5, size=(4, 16, D_HEAD))
    for ch in (3, 17, 35, 49, 70, 95, 130, 180, 210, 240):
        q_out[:, ch] *= 25.0
        kv_out[:, :, ch] *= 25.0
    q_ob = encode_fp8_e4m3(q_out)
    kv_ob = encode_fp8_e4m3(kv_out)
    o_out = await env.run_query(q_ob, kv_ob, regime_tag='outliers')
    assert_close(o_out, reference_attention(q_ob, kv_ob), 'llm_channel_outliers', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F2: Protocol Torture Cross Matrix & B2B
# ==============================================================================
@cocotb.test()
async def t07_protocol_stress_b2b(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20260808)

    await env.apply_reset()
    single_plan = [
        ('none', 'none', 10),
        ('random', 'random', 11),
        ('burst_24cyc', 'boundary_stall', 12),
        ('tlast_stall', 'none', 13),
    ]
    for bp_m, bub_m, sd in single_plan:
        q = encode_fp8_e4m3(rng.normal(0.0, 1.4, size=(H_Q, D_HEAD)))
        kv = encode_fp8_e4m3(rng.normal(0.0, 1.4, size=(1, 16, D_HEAD)))
        out = await env.run_query(q, kv, bp_mode=bp_m, bubble_mode=bub_m, seed=sd, regime_tag='random_balanced')
        assert_close(out, reference_attention(q, kv), f'proto_single_{bp_m}_{bub_m}', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

    multi_plan = [
        (True,  2, 'burst_24cyc', 'boundary_stall', 20),
        (False, 2, 'none',        'none',           21),
        (False, 3, 'random',      'random',         22),
        (False, 2, 'tlast_stall', 'boundary_stall', 23),
    ]
    for do_rst, npg, bp_m, bub_m, sd in multi_plan:
        if do_rst:
            await env.apply_reset()
        q = encode_fp8_e4m3(rng.normal(0.0, 1.3, size=(H_Q, D_HEAD)))
        kv = encode_fp8_e4m3(rng.normal(0.0, 1.3, size=(npg, 16, D_HEAD)))
        out = await env.run_query(q, kv, bp_mode=bp_m, bubble_mode=bub_m, seed=sd, regime_tag='random_balanced')
        assert_close(out, reference_attention(q, kv), f'proto_multi{npg}_{bp_m}_{bub_m}', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F5: Constrained-Random Multi-Transaction Regression
# ==============================================================================
@cocotb.test()
async def t08_constrained_random(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20260901)

    bp_choices = ['none', 'random', 'burst_24cyc', 'tlast_stall']
    bub_choices = ['none', 'random', 'boundary_stall']
    await env.apply_reset()

    for tx in range(CRV_TX_COUNT):
        n_pages = int(rng.choice([1, 2, 3, 4, 6]))
        bp_m = str(rng.choice(bp_choices))
        bub_m = str(rng.choice(bub_choices))
        scale = float(rng.choice([0.5, 1.2, 2.5]))

        q = encode_fp8_e4m3(rng.normal(0.0, scale, size=(H_Q, D_HEAD)))
        kv = encode_fp8_e4m3(rng.normal(0.0, scale, size=(n_pages, 16, D_HEAD)))

        out = await env.run_query(q, kv, bp_mode=bp_m, bubble_mode=bub_m, seed=500 + tx, regime_tag='random_balanced')
        assert_close(out, reference_attention(q, kv), f'crv_tx{tx}_p{n_pages}_{bp_m}', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


# ==============================================================================
# F5: Full-Size 128-Page (2048-Token) Long-Sequence Signoff Tests
# ==============================================================================
@cocotb.test(skip=(not ENABLE_FULL128))
async def t09_full128_random_long_seq(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20261010)
    await env.apply_reset()

    q = encode_fp8_e4m3(rng.normal(0.0, 1.0, size=(H_Q, D_HEAD)))
    q[:4, :] = 0x00  # closes BFP32 s_new = 8..11 upper exponent shifter coverage!
    kv = encode_fp8_e4m3(rng.normal(0.0, 1.0, size=(128, 16, D_HEAD)))

    start_c = env.monitor.cyc
    out = await env.run_query(q, kv, bp_mode='none', bubble_mode='none', regime_tag='random_balanced')
    elapsed_cyc = env.monitor.cyc - start_c
    cocotb.log.info(f"[full128_random] total_cycles={elapsed_cyc}")

    assert_close(out, reference_attention(q, kv), 'full128_random_long_seq', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)


@cocotb.test(skip=(not ENABLE_FULL128))
async def t10_full128_outliers_sink(dut):
    env = TestEnv(dut)
    env.start()
    rng = np.random.default_rng(20261111)
    await env.apply_reset()

    q_f = rng.normal(0.0, 0.6, size=(H_Q, D_HEAD))
    kv_f = rng.normal(0.0, 0.6, size=(128, 16, D_HEAD))
    for ch in (2, 19, 34, 51, 80, 120, 190, 230):
        q_f[:, ch] *= 18.0
        kv_f[:, :, ch] *= 18.0
    kv_f[0, 0, 64:] *= 3.0
    kv_f[127, 15, 64:] *= 3.5

    q = encode_fp8_e4m3(q_f)
    kv = encode_fp8_e4m3(kv_f)
    out = await env.run_query(q, kv, bp_mode='random', bubble_mode='random', seed=1281, regime_tag='outliers')
    assert_close(out, reference_attention(q, kv), 'full128_outliers_sink', atol=BUDGET_ABS, rtol=BUDGET_REL, gain_lim=BUDGET_GAIN)

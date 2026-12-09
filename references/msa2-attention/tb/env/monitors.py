"""Always-On Black-Box Protocol Monitor & Optional White-Box Microarch Monitor for MSA2-V3."""

from __future__ import annotations

import cocotb
from cocotb.triggers import RisingEdge


def _sig_int(sig, name: str) -> int:
    v = sig.value
    if not v.is_resolvable:
        raise AssertionError(f"X/Z detected on port {name}: {v}")
    return int(v)


class BlackBoxProtocolMonitor:
    """Strictly black-box always-on monitor checking AXI4-Stream & reset protocol on EVERY cycle."""

    def __init__(self, dut):
        self.dut = dut
        self.cyc = 0
        self.last_o_end_cyc = 0
        self.last_kv_tuser_cyc = 0
        self.error: Exception | None = None
        self._task = None

    def start(self):
        if self._task is None:
            self._task = cocotb.start_soon(self._run())

    def check_health(self):
        if self.error is not None:
            err = self.error
            self.error = None
            raise err

    async def _run(self):
        dut = self.dut
        held_valid = False
        held_tdata = None
        held_tlast = None
        rst_cycles_seen = 0

        while True:
            await RisingEdge(dut.clk)
            self.cyc += 1
            try:
                rst_n = _sig_int(dut.rst_n, 'rst_n')
                o_tv = _sig_int(dut.m_o_tvalid, 'm_o_tvalid')
                q_tr = _sig_int(dut.s_q_tready, 's_q_tready')
                kv_tr = _sig_int(dut.s_kv_tready, 's_kv_tready')

                if rst_n == 0:
                    rst_cycles_seen += 1
                    held_valid = False
                    held_tdata = None
                    held_tlast = None
                    assert o_tv == 0, f"Reset hygiene violation: m_o_tvalid != 0 at reset cycle {self.cyc}"
                    if rst_cycles_seen >= 2:
                        assert q_tr == 0, f"Reset hygiene violation: s_q_tready != 0 during rst_n==0 (cyc {self.cyc})"
                        assert kv_tr == 0, f"Reset hygiene violation: s_kv_tready != 0 during rst_n==0 (cyc {self.cyc})"
                    continue

                rst_cycles_seen = 0
                o_tr = _sig_int(dut.m_o_tready, 'm_o_tready')
                o_td = _sig_int(dut.m_o_tdata, 'm_o_tdata')
                o_tl = _sig_int(dut.m_o_tlast, 'm_o_tlast')

                if _sig_int(dut.s_kv_tvalid, 's_kv_tvalid') == 1 and kv_tr == 1:
                    if _sig_int(dut.s_kv_tuser, 's_kv_tuser') == 1:
                        self.last_kv_tuser_cyc = self.cyc

                if held_valid:
                    assert o_tv == 1, f"AXI4-Stream violation: m_o_tvalid dropped under backpressure (cyc {self.cyc})"
                    assert o_td == held_tdata, f"AXI4-Stream violation: m_o_tdata changed under backpressure (cyc {self.cyc})"
                    assert o_tl == held_tlast, f"AXI4-Stream violation: m_o_tlast changed under backpressure (cyc {self.cyc})"

                if o_tv == 1 and o_tr == 0:
                    held_valid = True
                    held_tdata = o_td
                    held_tlast = o_tl
                else:
                    held_valid = False
                    held_tdata = None
                    held_tlast = None
            except Exception as exc:
                self.error = exc
                raise


class WhiteBoxMicroarchMonitor:
    """Optional non-intrusive microarch coverage sampler (ONLY active when MSA2_TB_WHITEBOX=1)."""

    Q_STATE_NAMES = {0: 'ST_RESET', 1: 'ST_Q_RECV', 2: 'ST_KV_RUN', 3: 'ST_OUT_DRAIN'}
    PG_STATE_NAMES = {0: 'PG_IDLE', 1: 'PG_PREFETCH', 2: 'PG_PIPE', 3: 'PG_TAIL_FOLD'}
    D_STATE_NAMES = {
        0: 'D_IDLE', 1: 'D_ML_RD', 2: 'D_NR_S1', 3: 'D_NR_S2', 4: 'D_RD_LO',
        5: 'D_CAP_LO', 6: 'D_MUL_LO', 7: 'D_CAP_HI', 8: 'D_MUL_HI',
        9: 'D_PACK', 10: 'D_WAIT_LAST',
    }

    def __init__(self, dut, cov_db):
        self.dut = dut
        self.cov_db = cov_db
        self._task = None

    def start(self):
        if self._task is None and self.cov_db.wb is not None:
            self._task = cocotb.start_soon(self._run())

    async def _run(self):
        dut = self.dut
        wb = self.cov_db.wb
        ctrl = dut.u_ctrl
        drain = dut.u_drain
        lane0 = None
        try:
            lane0 = dut.gen_lane[0].u_lane
        except Exception:
            try:
                lane0 = getattr(dut, 'gen_lane[0]').u_lane
            except Exception:
                lane0 = None

        cyc_cnt = 0
        while True:
            await RisingEdge(dut.clk)
            cyc_cnt += 1
            if (cyc_cnt & 1023) == 0:
                if all(cp.covered == cp.total for cp in wb.coverpoints.values()):
                    break
            try:
                qs = int(ctrl.q_state.value)
                if qs in self.Q_STATE_NAMES:
                    wb.hit('wb_ctrl_q_state', self.Q_STATE_NAMES[qs])

                pg = int(ctrl.pg_state.value)
                if pg in self.PG_STATE_NAMES:
                    wb.hit('wb_ctrl_pg_state', self.PG_STATE_NAMES[pg])

                wr_b = int(ctrl.kv_wr_bank_en.value)
                rd_b = int(ctrl.kv_rd_bank_en.value)
                if (wr_b & 1) and (rd_b & 2):
                    wb.hit('wb_pingpong_concurrent', 'wr0_rd1')
                if (wr_b & 2) and (rd_b & 1):
                    wb.hit('wb_pingpong_concurrent', 'wr1_rd0')

                if int(ctrl.qfetch_en.value) and int(ctrl.comp_en.value) and int(ctrl.fold_en.value):
                    wb.hit('wb_grp_pipe_3way', 'qfetch_comp_fold_all_active')

                ds = int(drain.d_state.value)
                if ds in self.D_STATE_NAMES:
                    wb.hit('wb_drain_d_state', self.D_STATE_NAMES[ds])

                if int(drain.out_hold.value):
                    if ds == 9:
                        wb.hit('wb_drain_bp_states', 'hold_in_D_PACK')
                    elif ds == 10:
                        wb.hit('wb_drain_bp_states', 'hold_in_D_WAIT_LAST')

                if ds == 3:
                    wb.hit('wb_drain_lm_one', 'lm_one_1' if int(drain.lm_one_r.value) else 'lm_one_0')

                if lane0 is not None and int(lane0.comp_en.value):
                    cstep = int(lane0.comp_step.value)
                    # V3 Stage B timestamps: m_new latched at step 71, BFP32 latched at step 91 (valid at 92)
                    if cstep == 71:
                        fp = int(lane0.first_page.value)
                        if fp:
                            wb.hit('wb_smax_branch', 'first_page')
                        else:
                            mp = int(lane0.m_page_r.value.to_signed())
                            mo = int(lane0.m_old_s35.value.to_signed())
                            if mp > mo:
                                wb.hit('wb_smax_branch', 'm_page_gt_old')
                            elif mp == mo:
                                wb.hit('wb_smax_branch', 'm_page_eq_old')
                            else:
                                wb.hit('wb_smax_branch', 'm_page_lt_old')
                    if cstep == 92:
                        ds_val = int(lane0.ds_r.value.to_signed())
                        if ds_val < 0:
                            wb.hit('wb_bfp_ds_sign', 'ds_neg')
                        elif ds_val == 0:
                            wb.hit('wb_bfp_ds_sign', 'ds_zero')
                        else:
                            wb.hit('wb_bfp_ds_sign', 'ds_pos')
                        sn = int(lane0.s_new_r.value)
                        if sn == 0:
                            wb.hit('wb_bfp_s_new', 's_0')
                        elif sn <= 3:
                            wb.hit('wb_bfp_s_new', 's_1_3')
                        elif sn <= 7:
                            wb.hit('wb_bfp_s_new', 's_4_7')
                        else:
                            wb.hit('wb_bfp_s_new', 's_8_11')
                    if int(lane0.exp_d2_tok.value) or int(lane0.exp_d2_gam.value):
                        ew = int(lane0.exp_w_out.value)
                        if ew == 0:
                            wb.hit('wb_exp_regime', 'exp_zero_sat')
                        elif ew == 65536:
                            wb.hit('wb_exp_regime', 'exp_one')
                        else:
                            wb.hit('wb_exp_regime', 'exp_mid')
            except Exception:
                pass

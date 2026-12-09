"""Structured Functional & Microarchitectural Coverage Collector for MSA2-V3 (Pre-Rotated KV + BF16)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


@dataclass
class Coverpoint:
    name: str
    bins: list[str]
    hits: dict[str, int] = field(default_factory=dict)

    def __post_init__(self):
        for b in self.bins:
            self.hits.setdefault(b, 0)

    def sample(self, bin_name: str, count: int = 1):
        if bin_name not in self.hits:
            raise KeyError(f"Unknown bin '{bin_name}' in coverpoint '{self.name}'")
        self.hits[bin_name] += count

    @property
    def covered(self) -> int:
        return sum(1 for v in self.hits.values() if v > 0)

    @property
    def total(self) -> int:
        return len(self.bins)

    @property
    def pct(self) -> float:
        return 100.0 * self.covered / max(self.total, 1)

    def missing_bins(self) -> list[str]:
        return [b for b in self.bins if self.hits.get(b, 0) == 0]


@dataclass
class Covergroup:
    name: str
    coverpoints: dict[str, Coverpoint] = field(default_factory=dict)

    def add(self, name: str, bins: list[str]) -> Coverpoint:
        cp = Coverpoint(name=name, bins=list(bins))
        self.coverpoints[name] = cp
        return cp

    def hit(self, cp_name: str, bin_name: str, count: int = 1):
        self.coverpoints[cp_name].sample(bin_name, count)

    def summary(self) -> dict:
        tot_bins = sum(cp.total for cp in self.coverpoints.values())
        cov_bins = sum(cp.covered for cp in self.coverpoints.values())
        return {
            'name': self.name,
            'covered_bins': cov_bins,
            'total_bins': tot_bins,
            'pct': round(100.0 * cov_bins / max(tot_bins, 1), 2),
            'coverpoints': {
                k: {
                    'covered': cp.covered,
                    'total': cp.total,
                    'pct': round(cp.pct, 2),
                    'hits': dict(cp.hits),
                    'missing': cp.missing_bins(),
                }
                for k, cp in self.coverpoints.items()
            },
        }


def build_blackbox_cg() -> Covergroup:
    cg = Covergroup('cg_blackbox')
    cg.add('cp_reset_phase', [
        'init_reset', 'mid_q', 'mid_kv_p0', 'mid_kv_multi', 'mid_out', 'out_tlast_stalled',
    ])
    cg.add('cp_n_pages', ['single_1', 'pair_2', 'small_3_4', 'medium_5_8', 'full_128'])
    cg.add('cp_out_bp_mode', ['none', 'random', 'burst_24cyc', 'tlast_stall'])
    cg.add('cp_in_bubble_mode', ['none', 'random', 'boundary_stall'])
    cg.add('cp_b2b_seq', ['after_reset', 'back_to_back_no_reset'])
    cg.add('cp_fp8_classes', ['pos_neg_zero', 'subnormal', 'normal', 'extreme_448', 'nan_zeroed'])
    cg.add('cp_bf16_out_classes', ['exact_zero', 'tiny_out', 'normal_mid', 'large_mag'])
    cg.add('cp_softmax_regime', [
        'uniform_zero_q', 'all_negative', 'sharp_first_page',
        'sharp_last_page', 'outliers', 'random_balanced',
    ])
    cg.add('x_pages_x_bp', [
        f'{pg}_x_{bp}'
        for pg in ('single', 'multi')
        for bp in ('none', 'random', 'burst_24cyc', 'tlast_stall')
    ])
    cg.add('x_b2b_x_bp', [
        f'{seq}_x_{bp}'
        for seq in ('after_reset', 'back_to_back_no_reset')
        for bp in ('none', 'stressed_bp')
    ])
    return cg


def build_whitebox_cg() -> Covergroup:
    cg = Covergroup('cg_whitebox')
    cg.add('wb_ctrl_q_state', ['ST_RESET', 'ST_Q_RECV', 'ST_KV_RUN', 'ST_OUT_DRAIN'])
    cg.add('wb_ctrl_pg_state', ['PG_IDLE', 'PG_PREFETCH', 'PG_PIPE', 'PG_TAIL_FOLD'])
    cg.add('wb_pingpong_concurrent', ['wr0_rd1', 'wr1_rd0'])
    cg.add('wb_grp_pipe_3way', ['qfetch_comp_fold_all_active'])
    cg.add('wb_drain_d_state', [
        'D_IDLE', 'D_ML_RD', 'D_NR_S1', 'D_NR_S2', 'D_RD_LO', 'D_CAP_LO',
        'D_MUL_LO', 'D_CAP_HI', 'D_MUL_HI', 'D_PACK', 'D_WAIT_LAST',
    ])
    cg.add('wb_drain_bp_states', ['hold_in_D_PACK', 'hold_in_D_WAIT_LAST'])
    cg.add('wb_drain_lm_one', ['lm_one_0', 'lm_one_1'])
    cg.add('wb_smax_branch', ['first_page', 'm_page_gt_old', 'm_page_eq_old', 'm_page_lt_old'])
    cg.add('wb_bfp_ds_sign', ['ds_neg', 'ds_zero', 'ds_pos'])
    cg.add('wb_bfp_s_new', ['s_0', 's_1_3', 's_4_7', 's_8_11'])
    cg.add('wb_exp_regime', ['exp_zero_sat', 'exp_mid', 'exp_one'])
    return cg


class CoverageDB:
    def __init__(self, json_path: str | None = None, enable_whitebox: bool = False):
        self.json_path = json_path
        self.enable_whitebox = enable_whitebox
        self.bb = build_blackbox_cg()
        self.wb = build_whitebox_cg() if enable_whitebox else None
        if self.json_path and os.path.isfile(self.json_path):
            self._load_existing(self.json_path)

    def _load_existing(self, path: str):
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            return
        self._merge_cg(self.bb, data.get('cg_blackbox'))
        if self.wb is not None:
            self._merge_cg(self.wb, data.get('cg_whitebox'))

    @staticmethod
    def _merge_cg(cg: Covergroup, raw: dict | None):
        if not isinstance(raw, dict):
            return
        cps = raw.get('coverpoints', {})
        for cp_name, cp in cg.coverpoints.items():
            hits = cps.get(cp_name, {}).get('hits', {})
            for b, cnt in hits.items():
                if b in cp.hits:
                    cp.hits[b] += int(cnt)

    def sample_transaction(self, *, n_pages: int, bp_mode: str, bubble_mode: str,
                           is_b2b: bool, regime_tag: str, q_bits, kv_bits, out_bf16_u16):
        import numpy as np

        if n_pages == 1:
            self.bb.hit('cp_n_pages', 'single_1')
            pg_cls = 'single'
        elif n_pages == 2:
            self.bb.hit('cp_n_pages', 'pair_2')
            pg_cls = 'multi'
        elif n_pages <= 4:
            self.bb.hit('cp_n_pages', 'small_3_4')
            pg_cls = 'multi'
        elif n_pages <= 8:
            self.bb.hit('cp_n_pages', 'medium_5_8')
            pg_cls = 'multi'
        else:
            self.bb.hit('cp_n_pages', 'full_128')
            pg_cls = 'multi'

        self.bb.hit('cp_out_bp_mode', bp_mode)
        self.bb.hit('cp_in_bubble_mode', bubble_mode)
        seq_bin = 'back_to_back_no_reset' if is_b2b else 'after_reset'
        self.bb.hit('cp_b2b_seq', seq_bin)
        self.bb.hit('x_pages_x_bp', f'{pg_cls}_x_{bp_mode}')
        self.bb.hit('x_b2b_x_bp', f'{seq_bin}_x_{"none" if bp_mode == "none" else "stressed_bp"}')
        self.bb.hit('cp_softmax_regime', regime_tag)

        # FP8 E4M3 input classes
        all_fp8 = np.concatenate([q_bits.ravel(), kv_bits.ravel()])
        mag7 = all_fp8 & 0x7F
        if np.any(mag7 == 0x00):
            self.bb.hit('cp_fp8_classes', 'pos_neg_zero')
        if np.any((mag7 >= 0x01) & (mag7 <= 0x07)):
            self.bb.hit('cp_fp8_classes', 'subnormal')
        if np.any((mag7 >= 0x08) & (mag7 <= 0x7D)):
            self.bb.hit('cp_fp8_classes', 'normal')
        if np.any(mag7 == 0x7E):
            self.bb.hit('cp_fp8_classes', 'extreme_448')
        if np.any(mag7 == 0x7F):
            self.bb.hit('cp_fp8_classes', 'nan_zeroed')

        # BF16 output classes (exp bias 127: 0=zero, 106..113=tiny <2^-13, 114..132=mid, >=133=large >=64)
        exp8 = (out_bf16_u16 >> 7) & 0xFF
        mant7 = out_bf16_u16 & 0x7F
        if np.any((exp8 == 0) & (mant7 == 0)):
            self.bb.hit('cp_bf16_out_classes', 'exact_zero')
        if np.any((exp8 >= 1) & (exp8 <= 113)):
            self.bb.hit('cp_bf16_out_classes', 'tiny_out')
        if np.any((exp8 >= 114) & (exp8 <= 132)):
            self.bb.hit('cp_bf16_out_classes', 'normal_mid')
        if np.any((exp8 >= 133) & (exp8 <= 254)):
            self.bb.hit('cp_bf16_out_classes', 'large_mag')

    def save(self):
        if not self.json_path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.json_path)), exist_ok=True)
        payload = {'cg_blackbox': self.bb.summary()}
        if self.wb is not None:
            payload['cg_whitebox'] = self.wb.summary()
        with open(self.json_path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

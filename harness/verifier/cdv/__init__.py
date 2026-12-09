"""通用黑盒 CDV（覆盖率驱动验证）基础设施：协议监视器、数学不变量、覆盖率解析与 4-state X-Prop。"""

from .axi_stream import AxiStreamMonitor, collect_axis_frame, drive_axis_beats
from .coverage import (
    BlackboxCovergroup,
    audit_coverage_waivers,
    parse_verilator_coverage_dat,
    render_coverage_markdown,
)
from .invariants import (
    audit_gain_and_bias,
    audit_linear_homogeneity,
    audit_permutation_invariance,
    audit_zero_identity,
)
from .xprop import analyze_4state_log, build_xprop_check_macro

__all__ = [
    'AxiStreamMonitor',
    'drive_axis_beats',
    'collect_axis_frame',
    'BlackboxCovergroup',
    'parse_verilator_coverage_dat',
    'audit_coverage_waivers',
    'render_coverage_markdown',
    'audit_zero_identity',
    'audit_linear_homogeneity',
    'audit_permutation_invariance',
    'audit_gain_and_bias',
    'build_xprop_check_macro',
    'analyze_4state_log',
]

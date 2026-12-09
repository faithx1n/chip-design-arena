"""芯片评测标准验证内核（harness/verifier）。

对外兼容 Harbor Framework（`tests/test.sh` → `/logs/verifier/reward.txt` + `reward.json`），
对内提供可组合的 4 类领域执行器（Runners）与统一判分板（Scoreboard）。
"""

from .contracts import (
    FailureCategory,
    STANDARD_LINT_WAIVERS,
    TaskContract,
    ToolContract,
    VERIFIER_VERSION,
    check_submission_tree_safety,
    make_anonymous_workdir,
    sanitized_env,
)
from .scoreboard import (
    LatencyChecker,
    Scoreboard,
    compute_ref_anchored_ppa_score,
    compute_sta_ppa_score,
    run_grader_cli,
    write_harbor_reward,
)
from .cdv import (
    AxiStreamMonitor,
    BlackboxCovergroup,
    analyze_4state_log,
    audit_coverage_waivers,
    audit_gain_and_bias,
    audit_linear_homogeneity,
    audit_permutation_invariance,
    audit_zero_identity,
    build_xprop_check_macro,
    collect_axis_frame,
    drive_axis_beats,
    parse_verilator_coverage_dat,
    render_coverage_markdown,
)
from .env_fingerprint import (
    collect_env_fingerprint,
    default_eda_image,
    load_env_lock,
    verify_env_against_lock,
)
from .heldout import (
    attach_heldout_provenance,
    build_heldout_manifest,
    load_external_mutants,
    load_heldout_suite,
    resolve_eval_seed,
    resolve_eval_seeds,
    verify_heldout_manifest,
)
from .runners.python_runner import PythonRunner
from .runners.rtl_runner import RtlRunner
from .runners.formal_runner import FormalRunner
from .runners.tb_mutant_runner import TbMutantRunner
from .runners.sta_runner import StaRunner

__all__ = [
    'VERIFIER_VERSION',
    'FailureCategory',
    'STANDARD_LINT_WAIVERS',
    'ToolContract',
    'TaskContract',
    'check_submission_tree_safety',
    'make_anonymous_workdir',
    'sanitized_env',
    'LatencyChecker',
    'Scoreboard',
    'compute_ref_anchored_ppa_score',
    'compute_sta_ppa_score',
    'run_grader_cli',
    'write_harbor_reward',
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
    'load_env_lock',
    'default_eda_image',
    'collect_env_fingerprint',
    'verify_env_against_lock',
    'load_heldout_suite',
    'resolve_eval_seeds',
    'resolve_eval_seed',
    'build_heldout_manifest',
    'verify_heldout_manifest',
    'attach_heldout_provenance',
    'load_external_mutants',
    'PythonRunner',
    'RtlRunner',
    'FormalRunner',
    'TbMutantRunner',
    'StaRunner',
]

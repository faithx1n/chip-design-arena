"""统一判分板（Scoreboard）、有界延迟校验器（LatencyChecker）与 Harbor 奖励输出器。"""

from __future__ import annotations

import json
import math
import os
from collections import deque
from typing import Any

from .contracts import FailureCategory, VERIFIER_VERSION


class LatencyChecker:
    """FIFO 事务级有界响应窗口校验器（[min_lat, max_lat]）。"""

    def __init__(self, min_lat: int, max_lat: int) -> None:
        if min_lat < 0 or max_lat < min_lat:
            raise ValueError(f'非法延迟窗口 [{min_lat}, {max_lat}]')
        self.min_lat = min_lat
        self.max_lat = max_lat
        self._queue: deque[tuple[int, Any]] = deque()
        self.received_count = 0
        self.min_lat_obs: int | None = None
        self.max_lat_obs: int | None = None

    def push(self, issue_cycle: int, expected: Any) -> None:
        self._queue.append((issue_cycle, expected))

    def pop_and_check(self, recv_cycle: int) -> tuple[int, Any]:
        if not self._queue:
            raise AssertionError(f'cycle={recv_cycle}: 出现多余/伪造的 out_valid（输入队列已空）')
        issue_cycle, expected = self._queue.popleft()
        lat = recv_cycle - issue_cycle
        if lat < self.min_lat or lat > self.max_lat:
            raise AssertionError(
                f'延迟窗口违例: issue={issue_cycle}, recv={recv_cycle}, '
                f'lat={lat} 不在允许区间 [{self.min_lat}, {self.max_lat}] 内'
            )
        self.received_count += 1
        self.min_lat_obs = lat if self.min_lat_obs is None else min(self.min_lat_obs, lat)
        self.max_lat_obs = lat if self.max_lat_obs is None else max(self.max_lat_obs, lat)
        return lat, expected

    def assert_drained(self, total_issued: int | None = None) -> None:
        if self._queue:
            raise AssertionError(f'流水线排空后仍有 {len(self._queue)} 笔输出丢失')
        if total_issued is not None and self.received_count != total_issued:
            raise AssertionError(
                f'总输出笔数不匹配: received={self.received_count} != issued={total_issued}'
            )

    def summary(self) -> dict[str, Any]:
        return {
            'received': self.received_count,
            'min_lat_obs': self.min_lat_obs,
            'max_lat_obs': self.max_lat_obs,
            'allowed_window': [self.min_lat, self.max_lat],
        }


class Scoreboard:
    """硬门禁短路判分板，输出标准 EvalResult JSON（兼容 Harbor reward.json/reward.txt）。"""

    def __init__(self, task_id: str, ppa_tier: str | None = None) -> None:
        self.task_id = task_id
        self.ppa_tier = ppa_tier
        self.checks: dict[str, bool] = {}
        self.errors: list[str] = []
        self.metrics: dict[str, Any] = {}
        self.details: dict[str, Any] = {}
        self._failure_category: str | None = None

    def record(
        self,
        check_id: str,
        passed: bool,
        *,
        error_msg: str = '',
        failure_category: str | None = None,
        detail: Any = None,
    ) -> bool:
        self.checks[check_id] = bool(passed)
        if detail is not None:
            self.details[check_id] = detail
        if not passed:
            if error_msg:
                self.errors.append(error_msg)
            if self._failure_category is None and failure_category:
                self._failure_category = failure_category
        return bool(passed)

    def set_metric(self, key: str, value: Any) -> None:
        self.metrics[key] = value

    def fail_early(self, failure_category: str, error_msg: str, check_id: str | None = None) -> dict[str, Any]:
        self.checks[check_id or 'G_fail_early'] = False
        self.errors.append(error_msg)
        self._failure_category = failure_category
        return self.finalize()

    def finalize(self, ppa_score: float = 100.0, expected_checks: int | None = None) -> dict[str, Any]:
        all_ok = (
            bool(self.checks)
            and all(self.checks.values())
            and (self._failure_category in (None, FailureCategory.PASS))
        )
        if expected_checks is not None and len(self.checks) != expected_checks:
            all_ok = False
            self.errors.append(f'检查项数量不匹配: 实际 {len(self.checks)} != 期望 {expected_checks}')
            if self._failure_category is None:
                self._failure_category = FailureCategory.GRADER_ERROR

        score = round(float(ppa_score), 2) if all_ok else 0.0
        reward = round(score / 100.0, 4) if all_ok else 0.0
        cat = FailureCategory.PASS if all_ok else (self._failure_category or FailureCategory.FUNC_MISMATCH)
        report: dict[str, Any] = {
            'task': self.task_id,
            'verifier_version': VERIFIER_VERSION,
            'passed': all_ok,
            'score': score,
            'reward': reward,
            'failure_category': cat,
            'checks': self.checks,
            'errors': self.errors,
        }
        if self.ppa_tier:
            report['ppa_tier'] = self.ppa_tier
        if self.metrics:
            report['metrics'] = self.metrics
        if self.details:
            report['details'] = self.details
        return report


def compute_sta_ppa_score(
    *,
    wns_ps: float | None,
    area_um2: float | None,
    clock_period_ps: float,
    max_area_um2: float | None = None,
    hold_wns_ps: float | None = None,
    latency_cycles: float | None = None,
    max_latency_cycles: float | None = None,
    base_score: float = 65.0,
) -> float:
    """在所有硬门禁通过后，按真实物理 PPA 指标计算连续评分（[base_score, 100.0]）。

    权重分配（总计最多 +35.0 分）：
      - 面积效率（最多 +20.0）：相对 max_area_um2 节省越多得分越高（节省 35% 拿满）；
      - 时序裕量（最多 +15.0）：Setup WNS 相对 clock_period_ps 裕量越多得分越高（25% 裕量拿满）；
      - 若未提供 max_area_um2，则将权重平滑分配给时序裕量与延迟效率。
    """
    if wns_ps is None or wns_ps < 0.0:
        return 0.0
    if hold_wns_ps is not None and hold_wns_ps < 0.0:
        return 0.0
    if max_area_um2 is not None and area_um2 is not None and area_um2 > max_area_um2:
        return 0.0

    rem = max(0.0, 100.0 - float(base_score))
    timing_ratio = max(0.0, min(1.0, float(wns_ps) / max(1.0, 0.25 * float(clock_period_ps))))

    if max_area_um2 is not None and area_um2 is not None and max_area_um2 > 0.0:
        area_ratio = max(0.0, min(1.0, (float(max_area_um2) - float(area_um2)) / max(1.0, 0.35 * float(max_area_um2))))
        if latency_cycles is not None and max_latency_cycles is not None and max_latency_cycles > 0.0:
            lat_ratio = max(0.0, min(1.0, (float(max_latency_cycles) - float(latency_cycles)) / max(1.0, 0.5 * float(max_latency_cycles))))
            bonus = rem * (0.45 * area_ratio + 0.35 * timing_ratio + 0.20 * lat_ratio)
        else:
            bonus = rem * (0.5714 * area_ratio + 0.4286 * timing_ratio)
    else:
        bonus = rem * timing_ratio

    return round(min(100.0, max(float(base_score), float(base_score) + bonus)), 2)


def compute_ref_anchored_ppa_score(
    *,
    wns_ps: float | None = None,
    area_um2: float | None = None,
    clock_period_ps: float | None = None,
    ref_area_um2: float | None = None,
    ref_wns_ps: float | None = None,
    max_area_um2: float | None = None,
    hold_wns_ps: float | None = None,
    latency_cycles: float | None = None,
    ref_latency_cycles: float | None = None,
    max_latency_cycles: float | None = None,
    power_mw: float | None = None,
    ref_power_mw: float | None = None,
    max_power_mw: float | None = None,
    wirelength_um: float | None = None,
    ref_wirelength_um: float | None = None,
    max_wirelength_um: float | None = None,
    resource_val: float | None = None,
    ref_resource_val: float | None = None,
    max_resource_val: float | None = None,
    base_score: float = 60.0,
    steepness: float = 2.0,
) -> float:
    """融合单榜 B：以官方参考解（REF）为 80.0 分锚点的多维无饱和优化评分曲线（(base_score, 100.0)）。

    支持任意子集的“越小越好”优化维度自动归一加权：
      - 面积（area_um2，权重 0.30）
      - 有效周期 / f_max（T_eff = clock_period_ps - wns_ps，权重 0.25）
      - 功耗（power_mw，权重 0.15）
      - 延迟 / 吞吐（latency_cycles，权重 0.15）
      - 绕线线长（wirelength_um，权重 0.08）
      - 附加资源/效率指标（resource_val：如门数/DFF/备用单元数/验证周期/切点数，权重 0.07）

    设计准则：
      - 任一硬门禁未达标（Setup/Hold WNS < 0、面积/延迟/功耗/资源超上限）严格返回 0.0；
      - 通过全部硬门禁后，获得底分 base_score（默认 60.0），剩余 40.0 分由相对 REF 的
        加权对数改进比经 Sigmoid 映射给出：
          - 与 REF 完全一致时 z = 0 -> sigmoid(0) = 0.5 -> 精准 80.00 分；
          - 优于 REF 严格单调递增逼近 100.0 但永不提前封顶，防止榜单饱和；
          - 劣于 REF 但过硬门禁则平滑落在 (60.0, 80.0) 区间。
    """
    if wns_ps is not None and wns_ps < 0.0:
        return 0.0
    if hold_wns_ps is not None and hold_wns_ps < 0.0:
        return 0.0
    if max_area_um2 is not None and area_um2 is not None and area_um2 > max_area_um2:
        return 0.0
    if max_latency_cycles is not None and latency_cycles is not None and latency_cycles > max_latency_cycles:
        return 0.0
    if max_power_mw is not None and power_mw is not None and power_mw > max_power_mw:
        return 0.0
    if max_wirelength_um is not None and wirelength_um is not None and wirelength_um > max_wirelength_um:
        return 0.0
    if max_resource_val is not None and resource_val is not None and resource_val > max_resource_val:
        return 0.0

    terms: list[tuple[float, float]] = []

    if area_um2 is not None and ref_area_um2 is not None and float(area_um2) > 0.0 and float(ref_area_um2) > 0.0:
        terms.append((0.30, math.log(float(ref_area_um2) / float(area_um2))))

    if wns_ps is not None and clock_period_ps is not None and float(clock_period_ps) > 0.0:
        t_eff_dut = max(1.0, float(clock_period_ps) - float(wns_ps))
        t_eff_ref = (
            max(1.0, float(clock_period_ps) - float(ref_wns_ps))
            if ref_wns_ps is not None
            else max(1.0, float(clock_period_ps))
        )
        terms.append((0.25, math.log(t_eff_ref / t_eff_dut)))

    if latency_cycles is not None and ref_latency_cycles is not None and float(latency_cycles) > 0.0 and float(ref_latency_cycles) > 0.0:
        terms.append((0.15, math.log(float(ref_latency_cycles) / float(latency_cycles))))

    if power_mw is not None and ref_power_mw is not None and float(power_mw) > 0.0 and float(ref_power_mw) > 0.0:
        terms.append((0.15, math.log(float(ref_power_mw) / float(power_mw))))

    if wirelength_um is not None and ref_wirelength_um is not None and float(wirelength_um) > 0.0 and float(ref_wirelength_um) > 0.0:
        terms.append((0.08, math.log(float(ref_wirelength_um) / float(wirelength_um))))

    if resource_val is not None and ref_resource_val is not None and float(resource_val) > 0.0 and float(ref_resource_val) > 0.0:
        terms.append((0.07, math.log(float(ref_resource_val) / float(resource_val))))

    if not terms:
        z = 0.0
    else:
        w_sum = sum(w for w, _ in terms)
        z = sum(w * d for w, d in terms) / w_sum

    kz = max(-20.0, min(20.0, float(steepness) * z))
    sig = 1.0 / (1.0 + math.exp(-kz))
    span = max(0.0, 100.0 - float(base_score))
    return round(float(base_score) + span * sig, 2)


def write_harbor_reward(report: dict[str, Any], reward_dir: str) -> None:
    """按 Harbor Framework 规范写出 reward.txt（0/1 标量）与 reward.json（多维指标）。"""
    os.makedirs(reward_dir, exist_ok=True)
    passed = bool(report.get('passed'))
    reward_val = float(report.get('reward', 1.0 if passed else 0.0))
    txt_val = '1' if passed and reward_val >= 1.0 else ('0' if not passed else f'{reward_val:.4f}')

    with open(os.path.join(reward_dir, 'reward.txt'), 'w', encoding='utf-8') as f:
        f.write(txt_val + '\n')

    reward_json: dict[str, int | float] = {
        'reward': reward_val if passed else 0.0,
        'passed': 1 if passed else 0,
        'score': float(report.get('score', 0.0)) if passed else 0.0,
    }
    for k, v in (report.get('metrics') or {}).items():
        if isinstance(v, bool):
            reward_json[f'metric_{k}'] = int(v)
        elif isinstance(v, (int, float)):
            reward_json[f'metric_{k}'] = v
    with open(os.path.join(reward_dir, 'reward.json'), 'w', encoding='utf-8') as f:
        json.dump(reward_json, f, ensure_ascii=False, indent=2)
    with open(os.path.join(reward_dir, 'eval_report.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)


def run_grader_cli(grade_fn: Any) -> int:
    """所有独立评分器共享的统一命令行入口（--submission / --task-dir / --private-dir / --out）。"""
    import argparse
    import inspect

    ap = argparse.ArgumentParser()
    ap.add_argument('--submission', required=True)
    ap.add_argument('--task-dir', default=None)
    ap.add_argument('--private-dir', default=None)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    sig = inspect.signature(grade_fn)
    params = list(sig.parameters.keys())
    kwargs: dict[str, Any] = {}
    if 'task_dir' in params:
        kwargs['task_dir'] = args.task_dir
    if 'private_dir' in params:
        kwargs['private_dir'] = args.private_dir
    res = grade_fn(args.submission, **kwargs)

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    return 0 if res.get('passed') else 1

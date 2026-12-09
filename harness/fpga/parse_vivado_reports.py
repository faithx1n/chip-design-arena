#!/usr/bin/env python3
"""解析 Vivado utilization.rpt 与 timing_summary.rpt，校核 KV260 (XCK26) 资源与时序预算。

用法：
    python3 harness/fpga/parse_vivado_reports.py \
      --util /path/to/utilization.rpt \
      --timing /path/to/timing_summary.rpt \
      --out /path/to/fpga_ooc_report.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

KV260_LIMITS = {
    "clb_luts": 117120,
    "clb_registers": 234240,
    "bram36_equiv": 144.0,
    "uram": 64,
    "dsp": 1248,
}


def parse_utilization(text: str) -> dict[str, Any]:
    """解析 Vivado report_utilization 文本中的关键资源表。"""
    patterns = {
        "clb_luts": r"\|\s*CLB LUTs\*?\s*\|\s*([0-9]+)\s*\|\s*[0-9]+\s*\|\s*[0-9.]+\s*\|\s*([0-9]+)\s*\|\s*([0-9.]+)\s*\|",
        "clb_registers": r"\|\s*CLB Registers\s*\|\s*([0-9]+)\s*\|\s*[0-9]+\s*\|\s*[0-9.]+\s*\|\s*([0-9]+)\s*\|\s*([0-9.]+)\s*\|",
        "bram36_equiv": r"\|\s*Block RAM Tile\s*\|\s*([0-9.]+)\s*\|\s*[0-9.]+\s*\|\s*[0-9.]+\s*\|\s*([0-9.]+)\s*\|\s*([0-9.]+)\s*\|",
        "uram": r"\|\s*URAM\s*\|\s*([0-9]+)\s*\|\s*[0-9]+\s*\|\s*[0-9.]+\s*\|\s*([0-9]+)\s*\|\s*([0-9.]+)\s*\|",
        "dsp": r"\|\s*DSPs\s*\|\s*([0-9]+)\s*\|\s*[0-9]+\s*\|\s*[0-9.]+\s*\|\s*([0-9]+)\s*\|\s*([0-9.]+)\s*\|",
    }
    parsed: dict[str, Any] = {}
    for key, pat in patterns.items():
        m = re.search(pat, text)
        if m:
            val_str, avail_str, pct_str = m.group(1), m.group(2), m.group(3)
            val: int | float = float(val_str) if "." in val_str else int(val_str)
            avail: int | float = float(avail_str) if "." in avail_str else int(avail_str)
            parsed[key] = {
                "used": val,
                "available": avail,
                "util_pct": float(pct_str),
                "within_kv260_budget": val <= KV260_LIMITS[key],
            }
        else:
            parsed[key] = None
    return parsed


def parse_timing_summary(text: str) -> dict[str, Any]:
    """解析 Vivado report_timing_summary 中的 Design Timing Summary（WNS/TNS/WHS/THS）。"""
    # 典型 Vivado 表格行：
    # WNS(ns)  TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints  WHS(ns)  THS(ns) ...
    # -------  -------  ---------------------  -------------------  -------  ------- ...
    #   0.412    0.000                      0                 4821    0.051    0.000 ...
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if "WNS(ns)" in line and "TNS(ns)" in line and "WHS(ns)" in line:
            for data_line in lines[idx + 1 : idx + 6]:
                toks = data_line.strip().split()
                if len(toks) >= 8 and re.match(r"^-?[0-9]+(\.[0-9]+)?$", toks[0]):
                    wns = float(toks[0])
                    tns = float(toks[1])
                    tns_fail = int(toks[2])
                    tns_total = int(toks[3])
                    whs = float(toks[4])
                    ths = float(toks[5])
                    whs_fail = int(toks[6])
                    whs_total = int(toks[7])
                    return {
                        "wns_ns": wns,
                        "tns_ns": tns,
                        "setup_failing_endpoints": tns_fail,
                        "setup_total_endpoints": tns_total,
                        "whs_ns": whs,
                        "ths_ns": ths,
                        "hold_failing_endpoints": whs_fail,
                        "hold_total_endpoints": whs_total,
                        "timing_met": (wns >= 0.0 and whs >= 0.0 and tns_fail == 0 and whs_fail == 0),
                    }
    return {
        "wns_ns": None,
        "tns_ns": None,
        "whs_ns": None,
        "ths_ns": None,
        "timing_met": False,
    }


def build_report(util_text: str, timing_text: str) -> dict[str, Any]:
    util = parse_utilization(util_text)
    timing = parse_timing_summary(timing_text)
    res_checks = [v["within_kv260_budget"] for v in util.values() if isinstance(v, dict)]
    all_fit = bool(res_checks) and all(res_checks)
    return {
        "target_device": "xck26-sfvc784-2LV-c",
        "utilization": util,
        "timing": timing,
        "resources_fit_kv260": all_fit,
        "passed": bool(all_fit and timing.get("timing_met", False)),
    }


def _self_test() -> int:
    sample_util = """
+-------------------------+-------+-------+------------+-----------+-------+
|        Site Type        |  Used | Fixed | Prohibited | Available | Util% |
+-------------------------+-------+-------+------------+-----------+-------+
| CLB LUTs*               | 42150 |     0 |          0 |    117120 | 35.99 |
| CLB Registers           | 58200 |     0 |          0 |    234240 | 24.85 |
| Block RAM Tile          |  88.5 |     0 |          0 |       144 | 61.46 |
| URAM                    |    16 |     0 |          0 |        64 | 25.00 |
| DSPs                    |   256 |     0 |          0 |      1248 | 20.51 |
+-------------------------+-------+-------+------------+-----------+-------+
"""
    sample_timing = """
| Design Timing Summary
| ---------------------
WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)  THS Failing Endpoints  THS Total Endpoints
-------      -------  ---------------------  -------------------      -------      -------  ---------------------  -------------------
  0.385        0.000                      0                12450        0.042        0.000                      0                12450
"""
    rep = build_report(sample_util, sample_timing)
    assert rep["passed"] is True, rep
    assert rep["utilization"]["clb_luts"]["used"] == 42150
    assert rep["utilization"]["bram36_equiv"]["used"] == 88.5
    assert rep["utilization"]["dsp"]["used"] == 256
    assert rep["timing"]["wns_ns"] == 0.385
    print("[OK] parse_vivado_reports.py self-test passed")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="解析 Vivado 资源与时序报告并校核 KV260 预算")
    ap.add_argument("--util", help="utilization.rpt 路径")
    ap.add_argument("--timing", help="timing_summary.rpt 路径")
    ap.add_argument("--out", help="输出 JSON 路径")
    ap.add_argument("--self-test", action="store_true", help="运行内建解析自检")
    args = ap.parse_args()

    if args.self_test:
        return _self_test()

    if not args.util or not args.timing:
        ap.error("必须提供 --util 与 --timing（或使用 --self-test）")

    util_text = Path(args.util).read_text(encoding="utf-8", errors="ignore")
    timing_text = Path(args.timing).read_text(encoding="utf-8", errors="ignore")
    rep = build_report(util_text, timing_text)

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

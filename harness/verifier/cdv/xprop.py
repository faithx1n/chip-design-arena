"""4-State Icarus X-Prop 审计辅助工具（检测无复位 SRAM/数据通路 `'x'` 泄漏）。"""

from __future__ import annotations

import re
from typing import Any

_XPROP_FAIL_RE = re.compile(r'XPROP_FAIL|X/Z detected|is unknown|\b[xXzZ]\b', re.I)


def build_xprop_check_macro() -> str:
    """返回可嵌入 4-state SystemVerilog 测试台的 X/Z 断言宏定义。"""
    return (
        "`define CHECK_NO_XZ(SIG, TAG) \\\n"
        "  if (^((SIG)) === 1'bx) begin \\\n"
        "    $display(\"XPROP_FAIL %s: signal=%b time=%0t\", TAG, (SIG), $time); \\\n"
        "    $fatal(1, \"X/Z leaked to output\"); \\\n"
        "  end\n"
    )


def analyze_4state_log(stdout: str, stderr: str, rc: int) -> dict[str, Any]:
    """解析 4-state Icarus (`vvp`) 仿真日志，区分 X-Prop 污染、功能失败与通过。"""
    combined = (stdout or '') + '\n' + (stderr or '')
    has_xprop = bool(re.search(r'XPROP_FAIL|X/Z leaked|X/Z detected', combined, re.I))
    ok = (rc == 0) and (not has_xprop) and ('FAIL' not in stdout or 'PASS' in stdout)
    if 'XPROP_FAIL' in combined:
        ok = False
    return {
        'ok': ok,
        'xprop_detected': has_xprop,
        'rc': rc,
        'tail': combined[-1200:],
    }

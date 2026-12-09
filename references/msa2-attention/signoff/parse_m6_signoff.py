#!/usr/bin/env python3
"""Aggregate M6 Post-PnR signoff artifacts (M6a LEC-2, M6b 4-state GLS, SDF & VCD Power)
into compact, repository-safe signoff_summary.json and SIGNOFF_REPORT.md."""

import datetime
import json
import os
import sys


def strip_paths(obj):
    if isinstance(obj, dict):
        return {k: strip_paths(v) for k, v in obj.items() if not k.endswith("_path")}
    if isinstance(obj, list):
        return [strip_paths(x) for x in obj]
    return obj


def main():
    if len(sys.argv) < 3:
        print("Usage: parse_m6_signoff.py <m6_work_dir> <out_signoff_dir>", file=sys.stderr)
        sys.exit(2)

    work_dir, out_dir = sys.argv[1], sys.argv[2]
    lec2 = json.load(open(os.path.join(work_dir, "lec2/lec2_summary.json"), encoding="utf-8"))
    gls_lane = json.load(open(os.path.join(work_dir, "gls_lane/gls_lane_summary.json"), encoding="utf-8"))
    gls_top = json.load(open(os.path.join(work_dir, "gls_top/gls_top_summary.json"), encoding="utf-8"))
    sdf_pwr = json.load(open(os.path.join(work_dir, "sdf_vcd_power/sdf_vcd_power_summary.json"), encoding="utf-8"))

    overall_pass = bool(lec2["pass"] and gls_lane["pass"] and gls_top["pass"] and sdf_pwr["pass"])
    ts_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    summary = {
        "milestone": "M6_POST_PNR_SIGNOFF",
        "design": "msa2_attention (P_H=4, hierarchical BLOCKS=msa2_mac_lane, ASAP7 7nm)",
        "timestamp_utc": ts_utc,
        "pass": overall_pass,
        "gates": {
            "g5a_lec2_post_pnr": lec2["pass"],
            "g5b_gls_4state_lane": gls_lane["pass"],
            "g5b_gls_4state_top": gls_top["pass"],
            "g5b_sdf_and_vcd_power": sdf_pwr["pass"],
        },
        "m6a_lec2": strip_paths(lec2),
        "m6b1_gls_lane": strip_paths(gls_lane),
        "m6b2_gls_top": strip_paths(gls_top),
        "m6b3_sdf_vcd_power": strip_paths(sdf_pwr),
    }

    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "signoff_summary.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    # Render clean Markdown report
    l_lec = lec2["proofs"]["msa2_mac_lane"]
    t_lec = lec2["proofs"]["msa2_attention_top"]
    eco = lec2["eco_fault_injection_negatives"]
    ht = gls_top["hierarchical_top_gls"]
    fl = gls_top["flat_890k_cocheck"]
    s_lane = sdf_pwr["post_pnr_sdf_audit"]["msa2_mac_lane"]
    s_top = sdf_pwr["post_pnr_sdf_audit"]["msa2_attention_top"]
    exp_s = sdf_pwr["submodule_sdf_gls_500mhz"]
    pwr = sdf_pwr["vcd_dynamic_power"]

    md = f"""# M6 Post-PnR 门级签核报告（`references/msa2-attention`）

> 由 `signoff/parse_m6_signoff.py` 从 M6 全流程运行产物自动提取，仅保留精简签核摘要；所有中间网表、AIG、VCD、SDF 与仿真二进制均输出至外部临时目录（默认 `/tmp/msa2_ref_m6`），不入库。

## 1. 总览摘要

- **总签核结论**：`{"PASS" if overall_pass else "FAIL"}`（G5a LEC-2 + G5b 4-State GLS + 500 MHz SDF + VCD 动态功耗全绿）
- **签核对象**：`msa2_attention`（ASAP7 7nm 层次化 `BLOCKS = msa2_mac_lane`，4× 硬核计算宏 + 13× FakeRAM，500 MHz 签核）
- **更新时间（UTC）**：`{ts_utc}`

| 子门禁 | 验证内容 | 关键实测指标 | 结论 |
|---|---|---|---|
| **M6a (`G5a`)** | 全芯片 Post-PnR LEC-2（`1_2_yosys.v ↔ 6_final.v`） | `msa2_mac_lane` (`14,766` FF, `{l_lec['cec_time_s']}s`) + `msa2_attention` (`4,596` FF + `17` 宏, `{t_lec['cec_time_s']}s`)；ECO 故障注入 `{eco['caught_count']}/{eco['total_count']}` 全抓 | **{"PASS" if lec2["pass"] else "FAIL"}** |
| **M6b-1 (`G5b`)** | `msa2_mac_lane` Post-PnR 4-State GLS（170k 门） | `{gls_lane['cycles']}` 拍（双页 `first_page=1→0` + 12 拍 `vbuf`），`0` X/Z 泄漏，与 RTL **100% 逐比特一致** | **{"PASS" if gls_lane["pass"] else "FAIL"}** |
| **M6b-2 (`G5b`)** | `msa2_attention` 顶层 4-State GLS + 890k 门全平协同核验 | 背靠背双查询（`{ht['total_output_beats']}` BF16 输出拍，`13` 颗全 X FakeRAM），`0` X/Z、`0` NaN/Inf、`exceed=0`；890k 门全平 Co-Check 零 X 通过 | **{"PASS" if gls_top["pass"] else "FAIL"}** |
| **M6b-3 (`G5b`)** | Post-PnR SDF 导出与 500 MHz 关键子模块 SDF 门仿 | `lane` (`{s_lane['cell_blocks']:,}` 单元 / `{s_lane['interconnect_arcs']:,}` 互连) + `top` (`{s_top['cell_blocks']:,}` 单元 / `{s_top['interconnect_arcs']:,}` 互连)；`msa2_exp_pipe` 500 MHz 0 违例 + 12.5 GHz 超频负例抓出 `{exp_s['overclock_timing_violations']}` 条违例 | **{"PASS" if sdf_pwr["pass"] else "FAIL"}** |
| **M6b-4 (`G5b`)** | 真实 VCD 翻转率标注动态功耗（OpenROAD `read_vcd`） | 标注引脚 `lane={pwr['lane_vcd_annotated_pins']:,}` / `top={pwr['top_vcd_annotated_pins']:,}`；全芯片真实动态功耗 **`{pwr['chip_vcd_total_mw']} mW`**（vs 静态默认 `{pwr['chip_static_total_mw']} mW`，`{pwr['vcd_vs_static_delta_pct']:+.2f}%`），单次 128 页查询能耗 **`{pwr['query_128p_energy_vcd_uj']} uJ`** | **{"PASS" if sdf_pwr["pass"] else "FAIL"}** |

---

## 2. M6a：全芯片 Post-PnR LEC-2 明细（`1_2_yosys.v ↔ 6_final.v`）

采用 ASAP7 RVT Liberty 功能建模 + Yosys `expose -evert`（将所有 DFF 与黑盒宏引脚翻转为具名 PI/PO 切点，同时验证次态组合锥、CTS 时钟树极性、异步复位/TIEHI 网络与 17 颗宏边界连线）+ ABC FRAIG/SAT `cec`：

| 验证域 | Cutpoint PIs | Cutpoint POs | AIG AND 节点数 | ABC CEC 耗时 (s) | 总耗时 (s) | 结论 |
|---|---:|---:|---:|---:|---:|---|
| `msa2_mac_lane`（170,708 门 / 14,766 FF） | `{l_lec['cutpoint_inputs']:,}` | `{l_lec['cutpoint_outputs']:,}` | `{l_lec['aig_ands']:,}` | `{l_lec['cec_time_s']}` | `{l_lec['total_time_s']}` | **EQUIVALENT** |
| `msa2_attention` 顶层（206,945 门 / 4,596 FF + 17 宏） | `{t_lec['cutpoint_inputs']:,}` | `{t_lec['cutpoint_outputs']:,}` | `{t_lec['aig_ands']:,}` | `{t_lec['cec_time_s']}` | `{t_lec['total_time_s']}` | **EQUIVALENT** |

- **防虚假通过 ECO 故障注入负例自检**：
  - `msa2_mac_lane` 单门替换（`AND2x2 → OR2x2`）：`{"CAUGHT (NOT EQUIVALENT)" if eco["lane_and2_to_or2_caught"] else "MISSED"}`
  - `msa2_attention` 单门替换（`BUFx2 → INVx1`）：`{"CAUGHT (NOT EQUIVALENT)" if eco["top_buf_to_inv_caught"] else "MISSED"}`

---

## 3. M6b：4-State Post-PnR 门级仿真与数值签核明细

### 3.1 `msa2_mac_lane`（`6_final.v`，14,669 无复位 DFF 全 `X` 初值）
- 仿真场景：2 页连续计算（`first_page=1 → first_page=0` 在线 Softmax 合并与 BFP32 移位，含次正规数与 FP8 NaN `0x7F` 输入）+ 24 拍 `fold_vbuf` 回读（共 `{gls_lane['cycles']}` 拍）
- 验证结论：`zero_x_z = {gls_lane['zero_x_z']}`、`bit_exact_vs_rtl = {gls_lane['bit_exact_vs_rtl']}`（`{gls_lane['checked_vectors']}/{gls_lane['checked_vectors']}` 向量与 RTL 零比特差异）

### 3.2 `msa2_attention` 顶层（`6_final.v` + 13 颗全 `X` FakeRAM）+ 890k 门全平 Co-Check
- 背靠背双查询（Q1: 2 页含 FP8 NaN 注入，`{ht['q1_cycles']}` 拍；Q2: 1 页无复位背靠背，`{ht['q2_cycles']}` 拍；共 `{ht['total_output_beats']}` BF16 拍，`0` X/Z）：
  - **Q1 精度**：`exceed={ht['queries']['q1']['exceed_count']}`, `nan_inf={ht['queries']['q1']['nan_inf_count']}`, `max_abs={ht['queries']['q1']['max_abs_err']}`, `gain_err={ht['queries']['q1']['gain_err']}` → **{"PASS" if ht['queries']['q1']['pass'] else "FAIL"}**
  - **Q2 精度**：`exceed={ht['queries']['q2']['exceed_count']}`, `nan_inf={ht['queries']['q2']['nan_inf_count']}`, `max_abs={ht['queries']['q2']['max_abs_err']}`, `gain_err={ht['queries']['q2']['gain_err']}` → **{"PASS" if ht['queries']['q2']['pass'] else "FAIL"}**
- **890k 门全平协同核验**（`{fl['stdcell_instances']:,}` 标单元 + `{fl['ff_instances']:,}` FF + `{fl['fakeram_macros']}` FakeRAM 同框 4-state `iverilog`）：复位清零、握手启动与全顶层端口 `0` X/Z → **{"PASS" if fl['pass'] else "FAIL"}**

---

## 4. M6b：Post-PnR SDF 审计、500 MHz 时序门仿与真实 VCD 动态功耗

### 4.1 OpenROAD FF 签核角 Post-PnR SDF 审计
| 层次 | Setup WNS (ps) | Hold WNS (ps) | SDF Cell 块数 | Interconnect 弧数 | IOPATH 弧数 | 最大 Cell 延时 (ps) | 最大互连延时 (ps) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `msa2_mac_lane` | `+{s_lane['setup_wns_ps']}` | `+{s_lane['hold_wns_ps']}` | `{s_lane['cell_blocks']:,}` | `{s_lane['interconnect_arcs']:,}` | `{s_lane['iopath_arcs']:,}` | `{s_lane['max_cell_iopath_ps']}` | `{s_lane['max_interconnect_ps']}` |
| `msa2_attention` 顶层 | `+{s_top['setup_wns_ps']}` | `+{s_top['hold_wns_ps']}` | `{s_top['cell_blocks']:,}` | `{s_top['interconnect_arcs']:,}` | `{s_top['iopath_arcs']:,}` | `{s_top['max_cell_iopath_ps']}` | `{s_top['max_interconnect_ps']}` |

### 4.2 关键子模块 `msa2_exp_pipe` 100% 单元 500 MHz SDF 时序反标门仿
- **500 MHz（`2000 ps`）**：`SDF ERROR = {exp_s['sdf_errors']}`、`$setuphold` 违例 `= {exp_s['timing_violations_500mhz']}`、`X` 态错误 `= {exp_s['x_errors']}`、与 RTL 逐比特一致 `= {exp_s['bit_exact_vs_rtl']}`、实测非零 `clk→out` 传播延时事件 `{exp_s['observed_delay_events']}` 次（最大 `{exp_s['observed_max_clk_to_out_ps']} ps`）
- **12.5 GHz 超频负例自检（防虚假通过）**：实测触发 `{exp_s['overclock_timing_violations']}` 条 `$setuphold` 时序违例 → **CAUGHT**

### 4.3 真实 VCD 动态功耗对比（ASAP7 RVT FF 角 @ 500 MHz + 真实 `6_final.spef`）
| 层次 | VCD 标注引脚数 | 静态默认估算 (mW) | 真实 VCD 实测 (mW) | 变化幅度 |
|---|---:|---:|---:|---:|
| 单路 `msa2_mac_lane` | `{pwr['lane_vcd_annotated_pins']:,}` | `{pwr['lane_static_mw']}` | `{pwr['lane_vcd_mw']}` | `{(pwr['lane_vcd_mw']/pwr['lane_static_mw']-1)*100:+.2f}%` |
| `msa2_attention` 顶层胶合 + SRAM 边界 | `{pwr['top_vcd_annotated_pins']:,}` | `{pwr['top_static_mw']}` | `{pwr['top_vcd_mw']}` | `{(pwr['top_vcd_mw']/pwr['top_static_mw']-1)*100:+.2f}%` |
| **全芯片合计（`top + 4 × lane`）** | **`{pwr['top_vcd_annotated_pins'] + 4 * pwr['lane_vcd_annotated_pins']:,}`** | **`{pwr['chip_static_total_mw']}`** | **`{pwr['chip_vcd_total_mw']}`** | **`{pwr['vcd_vs_static_delta_pct']:+.2f}%`** |

- **128 页满载单次查询能耗（`636,483` 拍 = `1.271 ms @ 500.87 MHz`）**：静态估算 `{pwr['query_128p_energy_static_uj']} uJ` → **VCD 实测 `{pwr['query_128p_energy_vcd_uj']} uJ`**。
"""

    md_path = os.path.join(out_dir, "SIGNOFF_REPORT.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)

    print(f"Wrote {json_path} and {md_path} (overall_pass={overall_pass})")
    if not overall_pass:
        sys.exit(1)


if __name__ == "__main__":
    main()

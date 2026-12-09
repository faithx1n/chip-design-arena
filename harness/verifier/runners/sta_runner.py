"""多工艺节点静态时序、面积与全局绕线寄生验证器（StaRunner）。

支持三代开源工艺节点（PDK）：
  - `sky130hd`  : SkyWater 130nm HD Typical (`1ns` 库单位，100–350 MHz 档，真实流片开源 PDK)
  - `nangate45` : Nangate 45nm OpenCellLibrary Typical (`1ns` 库单位，300–700 MHz 档)
  - `asap7`     : ASU/ARM 7nm FinFET RVT TT (`1ps` 库单位，700 MHz–2.8 GHz 档)

支持三种签核模式：
  1. `synth_sta`（默认，3–10 秒）：Yosys 展平综合 + ABC 时序驱动映射 + OpenSTA 零线载静态时序与面积签核；
  2. `global_route_sta`（约 20–45 秒）：在映射后继续运行 OpenROAD 轻量物理流（Floorplan -> Global Placement
     -> Detailed Placement -> CTS -> Global Route -> `estimate_parasitics -global_routing`），
     返回包含**真实金属层绕线 RC 延迟、扇出负载与 GRT 拥塞溢出（`grt_overflow`）**的物理时序报告；
  3. `yosys_ltp_proxy`：纯轻量开源 Yosys 综合 + ABC 通用门映射 + `ltp` 最长拓扑逻辑级数。

所有对外返回时序指标（`wns_ps`、`hold_wns_ps`、`tns_ps`）均统一换算为皮秒（`ps`）。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import uuid
from typing import Any

from ..contracts import FailureCategory, make_anonymous_workdir, sanitized_env

DEFAULT_STA_IMAGE = 'chip-eval-eda:v1.2'
DEFAULT_ORFS_IMAGE = (
    'openroad/orfs@sha256:'
    '355097a984b45239b8af4569d954b4241db0c8196be047df1e7c100c6a6abdbd'
)

ASAP7_RVT_TT_LIBS = (
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_AO_RVT_TT_nldm_211120.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_OA_RVT_TT_nldm_211120.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_TT_nldm_211120.lib.gz',
)
ASAP7_RVT_SS_LIBS = (
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_AO_RVT_SS_nldm_211120.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_INVBUF_RVT_SS_nldm_220122.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_OA_RVT_SS_nldm_211120.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SEQ_RVT_SS_nldm_220123.lib',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_SS_nldm_211120.lib.gz',
)
ASAP7_RVT_FF_LIBS = (
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib',
    '/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz',
)

PDK_SPECS: dict[str, dict[str, Any]] = {
    'asap7': {
        'node_nm': 7,
        'libs': ASAP7_RVT_TT_LIBS,
        'libs_ss': ASAP7_RVT_SS_LIBS,
        'libs_ff': ASAP7_RVT_FF_LIBS,
        'lefs': (
            '/OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7_tech_1x_201209.lef',
            '/OpenROAD-flow-scripts/flow/platforms/asap7/lef/asap7sc7p5t_28_R_1x_220121a.lef',
        ),
        'time_unit_ps': 1.0,
        'set_rc': '/OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl',
        'make_tracks': '/OpenROAD-flow-scripts/flow/platforms/asap7/openRoad/make_tracks.tcl',
        'site': 'asap7sc7p5t',
        'io_h': 'M4',
        'io_v': 'M5',
        'sig_layers': 'M2-M7',
        'clk_layers': 'M3-M7',
        'grt_adj': 0.5,
        'density': 0.60,
        'util': 45,
        'core_space': 1.0,
    },
    'nangate45': {
        'node_nm': 45,
        'libs': (
            '/OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib',
        ),
        'lefs': (
            '/OpenROAD-flow-scripts/flow/platforms/nangate45/lef/NangateOpenCellLibrary.tech.lef',
            '/OpenROAD-flow-scripts/flow/platforms/nangate45/lef/NangateOpenCellLibrary.macro.mod.lef',
        ),
        'time_unit_ps': 1000.0,
        'set_rc': '/OpenROAD-flow-scripts/flow/platforms/nangate45/setRC.tcl',
        'make_tracks': '/OpenROAD-flow-scripts/flow/platforms/nangate45/make_tracks.tcl',
        'site': 'FreePDK45_38x28_10R_NP_162NW_34O',
        'io_h': 'metal5',
        'io_v': 'metal6',
        'sig_layers': 'metal2-metal10',
        'clk_layers': 'metal3-metal10',
        'grt_adj': 0.3,
        'density': 0.60,
        'util': 45,
        'core_space': 2.0,
    },
    'sky130hd': {
        'node_nm': 130,
        'libs': (
            '/OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib',
        ),
        'lefs': (
            '/OpenROAD-flow-scripts/flow/platforms/sky130hd/lef/sky130_fd_sc_hd.tlef',
            '/OpenROAD-flow-scripts/flow/platforms/sky130hd/lef/sky130_fd_sc_hd_merged.lef',
        ),
        'time_unit_ps': 1000.0,
        'set_rc': '/OpenROAD-flow-scripts/flow/platforms/sky130hd/setRC.tcl',
        'make_tracks': '/OpenROAD-flow-scripts/flow/platforms/sky130hd/make_tracks.tcl',
        'site': 'unithd',
        'io_h': 'met3',
        'io_v': 'met2',
        'sig_layers': 'met2-met5',
        'clk_layers': 'met3-met5',
        'grt_adj': 0.3,
        'density': 0.55,
        'util': 40,
        'core_space': 2.0,
    },
}


def _parse_yosys_ltp(text: str) -> int:
    m = re.search(r'Longest topological path[^\n]*length\s*=\s*(\d+)', text, re.I)
    return int(m.group(1)) if m else -1


def _parse_yosys_cells(text: str) -> tuple[int, int]:
    cells = 0
    latches = 0
    for line in text.splitlines():
        m_tot = (
            re.search(r'Number of cells:\s*(\d+)', line)
            or re.match(r'^\s*(\d+)\s+(?:[\d.]+\s+)?cells\s*$', line)
        )
        if m_tot:
            cells = int(m_tot.group(1))
        m_lat = re.search(r'(?:^|\s)(\d+)\s+\$dlatch\w*|\$dlatch\w*\s+(\d+)', line)
        if m_lat:
            latches += int(m_lat.group(1) or m_lat.group(2))
    return cells, latches


def _parse_grt_overflow(sta_log: str) -> int | None:
    """从 OpenROAD global_route 日志中解析最终全局布线总溢出量（Total overflow）。"""
    matches = re.findall(r'Total\s+\d+\s+\d+\s+\d+\.\d+%\s+\d+\s*/\s*\d+\s*/\s*(\d+)', sta_log)
    if matches:
        return int(matches[-1])
    m2 = re.findall(r'(?:Final\s+total\s+overflow|Total\s+overflow)\s*[:=]\s*(\d+)', sta_log, re.I)
    if m2:
        return int(m2[-1])
    if 'GRT-0018' in sta_log or 'Routing congestion' in sta_log:
        m3 = re.search(r'overflow\s*[:=]?\s*(\d+)', sta_log, re.I)
        if m3:
            return int(m3.group(1))
    return 0 if '=== GRT_DONE ===' in sta_log else None


def _parse_grt_wirelength_um(sta_log: str) -> float | None:
    """从 OpenROAD global_route 日志中解析全局布线总金属线长（um）。"""
    matches = re.findall(r'Total\s+wirelength:\s*([\d.]+)\s*um', sta_log, re.I)
    return round(float(matches[-1]), 3) if matches else None


def _parse_power_mw(sta_log: str) -> float | None:
    """从 OpenSTA/OpenROAD report_power 输出中解析总功耗（Total Power，换算为 mW）。"""
    m = re.search(
        r'=== POWER ===[\s\S]{0,1600}?\nTotal\s+[\d.eE+-]+\s+[\d.eE+-]+\s+[\d.eE+-]+\s+([\d.eE+-]+)',
        sta_log,
    )
    if not m:
        return None
    val_mw = float(m.group(1)) * 1000.0
    return round(val_mw, 6) if val_mw > 0.0 else None


def _format_sta_log(combined: str, sta_log: str, ys_log: str, *, ok: bool, limit: int = 2500) -> str:
    """格式化 STA/OpenROAD 诊断日志；失败时在尾部追加精炼的 `[ERROR ...]` 根因行，防止被 Tcl 调用栈截断。"""
    tail = combined[-limit:]
    if ok:
        return tail
    err_lines: list[str] = []
    seen: set[str] = set()
    for src in (sta_log, ys_log, combined):
        for raw in src.splitlines():
            s = raw.strip()
            if not s or s in seen:
                continue
            if re.match(r'^\[ERROR(?:\s+[A-Z0-9_-]+)?\]', s) or re.match(r'^ERROR:\s+', s):
                seen.add(s)
                err_lines.append(s[:220])
    if not err_lines:
        return tail
    root_block = '\n[ROOT_CAUSE] ' + ' | '.join(err_lines[-3:])
    if len(root_block) >= limit:
        return root_block[-limit:]
    return (tail[-(limit - len(root_block)):] + root_block)


class StaRunner:
    """单模块/子系统级多工艺节点静态时序、面积与全局绕线寄生验证器。"""

    def __init__(self, timeout_sec: int = 360, orfs_image: str | None = None):
        # Under high multi-container concurrency (e.g., 20-way fleet evaluation),
        # OpenROAD global_route_sta can exceed 180s on complex RTL; enforce a 360s floor
        # for standard STA timeouts (>=120s) while keeping tiny unit-test timeouts intact.
        t_val = int(timeout_sec)
        self.timeout_sec = max(t_val, 360) if t_val >= 120 else t_val
        self.orfs_image = (
            orfs_image
            or os.environ.get('MSA2_STA_IMAGE')
            or os.environ.get('MSA2_ORFS_IMAGE')
            or DEFAULT_STA_IMAGE
        )

    def run_yosys_ltp(
        self,
        sv_files: list[str],
        top: str,
        defines: list[str] | None = None,
        extra_yosys_read: str = '-sv',
    ) -> dict[str, Any]:
        """秒级 Yosys 综合 + 通用门映射 + 最长拓扑逻辑深度（ltp）。"""
        def_flags = ' '.join(f'-D{d}' for d in (defines or []))
        reads = '\n'.join(f'read_verilog {extra_yosys_read} {def_flags} "{os.path.abspath(p)}"' for p in sv_files)
        script = (
            f'{reads}\n'
            f'synth -top {top} -flatten\n'
            'check -assert\n'
            'abc -g AND,NAND,OR,NOR,XOR,XNOR,MUX -script +strash;balance;dc2;balance;strash;map\n'
            'opt_clean\n'
            'ltp\n'
            'stat\n'
        )
        with make_anonymous_workdir() as tmp:
            ys_path = os.path.join(tmp, 'run_ltp.ys')
            with open(ys_path, 'w', encoding='utf-8') as f:
                f.write(script)
            try:
                proc = subprocess.run(
                    ['yosys', '-s', ys_path],
                    cwd=tmp,
                    capture_output=True,
                    text=True,
                    env=sanitized_env(),
                    timeout=self.timeout_sec,
                )
            except subprocess.TimeoutExpired:
                return {
                    'ok': False,
                    'engine': 'yosys_ltp_proxy',
                    'failure_category': FailureCategory.TIMEOUT,
                    'log': f'yosys ltp timed out after {self.timeout_sec}s',
                }
            out = proc.stdout + '\n' + proc.stderr
            cells, latches = _parse_yosys_cells(out)
            ltp = _parse_yosys_ltp(out)
            ok = (proc.returncode == 0 and latches == 0 and cells > 0)
            cat = (
                FailureCategory.PASS if ok else
                (FailureCategory.SYNTH_LATCH if latches > 0 else FailureCategory.SYNTH_ERROR)
            )
            return {
                'ok': ok,
                'engine': 'yosys_ltp_proxy',
                'cell_count': cells,
                'latches': latches,
                'max_logic_depth': ltp,
                'failure_category': cat,
                'log': out[-2000:],
            }

    def run_sta(
        self,
        sv_files: list[str],
        top: str,
        clock_period_ps: float,
        *,
        pdk: str = 'asap7',
        mode: str = 'synth_sta',
        corners: str = 'tt',
        ocv_derate: float = 0.08,
        clock_port: str = 'clk',
        io_delay_ratio: float = 0.2,
        false_path_ports: list[str] | None = None,
        defines: list[str] | None = None,
        skip_synth: bool = False,
        extra_clocks: list[tuple[str, float]] | None = None,
        async_clock_groups: bool = False,
        port_io_delays: list[tuple[str, str, str, float]] | None = None,
        util_pct: int | None = None,
    ) -> dict[str, Any]:
        """在指定工艺节点（`asap7` / `nangate45` / `sky130hd`）运行 OpenSTA 或 Global-Route 寄生估算 STA。

        `corners` 模式：
          - `'tt'`（默认）：单 Typical 角静态时序签核；
          - `'ss_ff'`：多角联合签核——ASAP7 自动启用真实 NLDM `SS`（最坏 Setup）+ `FF`（最坏 Hold）双角库，
            Sky130HD/Nangate45 自动启用 OpenSTA OCV Min/Max Derate（`late=1+ocv`, `early=1-ocv`），
            并同时强制检查 Setup WNS >= 0 与 Hold WNS >= 0；
          - `'ocv'`：在任意 PDK 上显式启用 OCV Min/Max Derate。
        """
        if pdk not in PDK_SPECS:
            raise ValueError(f'Unsupported pdk={pdk!r}, expected one of {sorted(PDK_SPECS)}')
        if mode not in ('synth_sta', 'global_route_sta'):
            raise ValueError(f'Unsupported mode={mode!r}, expected synth_sta or global_route_sta')
        if corners not in ('tt', 'ss_ff', 'ocv'):
            raise ValueError(f'Unsupported corners={corners!r}, expected tt, ss_ff, or ocv')

        spec = PDK_SPECS[pdk]
        use_true_ss_ff = bool(corners == 'ss_ff' and spec.get('libs_ss') and spec.get('libs_ff'))
        use_ocv_derate = bool((corners == 'ocv') or (corners == 'ss_ff' and not use_true_ss_ff))
        corners_mode = (
            'true_ss_ff' if use_true_ss_ff else
            (f'ocv_derate_{int(round(ocv_derate * 100))}pct' if use_ocv_derate else 'single_tt')
        )

        libs: tuple[str, ...] = spec['libs_ss'] if use_true_ss_ff else spec['libs']
        libs_ff: tuple[str, ...] = spec.get('libs_ff', ()) if use_true_ss_ff else ()
        lefs: tuple[str, ...] = spec['lefs']
        tu_ps: float = float(spec['time_unit_ps'])
        period_lib = clock_period_ps / tu_ps

        has_local_or = (
            bool(shutil.which('openroad'))
            and os.path.isfile(libs[0])
            and os.path.isfile(lefs[0])
            and (not use_true_ss_ff or os.path.isfile(libs_ff[0]))
        )
        has_docker = bool(shutil.which('docker'))
        if not has_local_or and not has_docker:
            return {
                'ok': False,
                'pdk': pdk,
                'sta_mode': mode,
                'corners_mode': corners_mode,
                'engine': f'{pdk}_{mode}_{corners_mode}',
                'failure_category': FailureCategory.GRADER_ERROR,
                'log': f'未找到本地 openroad+{pdk} 或 docker，无法执行 OpenSTA',
            }

        with make_anonymous_workdir() as tmp:
            rtl_dir = os.path.join(tmp, 'rtl')
            out_dir = os.path.join(tmp, 'out')
            os.makedirs(rtl_dir, exist_ok=True)
            os.makedirs(out_dir, exist_ok=True)

            rel_names: list[str] = []
            for p in sv_files:
                bn = os.path.basename(p)
                shutil.copy2(p, os.path.join(rtl_dir, bn))
                rel_names.append(bn)

            def_flags = ' '.join(f'-D{d}' for d in (defines or []))
            fp_cmds = '\n'.join(
                f'if {{[llength [get_ports -quiet {p}]] > 0}} {{ set_false_path -from [get_ports {p}] }}'
                for p in (false_path_ports or ['rst_n'])
            )

            # ABC -D always expects picoseconds in Yosys/ABC
            abc_d_ps = clock_period_ps
            if skip_synth:
                synth_block = f'cp "$RTL_DIR/{rel_names[0]}" "$WORK_DIR/mapped.v"\n'
            else:
                synth_block = (
                    'LIB_FLAGS=""\n'
                    'for lb in "${LIBS[@]}"; do LIB_FLAGS="$LIB_FLAGS -liberty $lb"; done\n'
                    'cat > "$WORK_DIR/synth.ys" <<YSEOF\n'
                    + ''.join(f'read_verilog -sv {def_flags} "$RTL_DIR/{bn}"\n' for bn in rel_names)
                    + f'synth -top {top} -flatten\n'
                    'check -assert\n'
                    'dfflibmap $LIB_FLAGS\n'
                    f'abc $LIB_FLAGS -D {abc_d_ps:.1f} -script +strash;balance;dc2;balance;strash;&get,-n;&dch,-f;&nf,-D,{abc_d_ps:.1f};&put;buffer;upsize,-D,{abc_d_ps:.1f};dnsize,-D,{abc_d_ps:.1f}\n'
                    'opt_clean\n'
                    'ltp\n'
                    'stat $LIB_FLAGS\n'
                    'write_verilog -noattr "$WORK_DIR/mapped.v"\n'
                    'YSEOF\n'
                    'yosys -s "$WORK_DIR/synth.ys" > "$WORK_DIR/yosys.log" 2>&1\n'
                )

            extra_clk_tcl_lines: list[str] = []
            clk_groups: list[str] = ['core_clk']
            for c_port, c_per_ps in (extra_clocks or []):
                c_per_lib = c_per_ps / tu_ps
                extra_clk_tcl_lines.append(
                    f'  if {{[llength [get_ports -quiet {c_port}]] > 0}} {{ create_clock -name {c_port} -period {c_per_lib:.6f} [get_ports {c_port}] }}'
                )
                clk_groups.append(c_port)
            if async_clock_groups and len(clk_groups) > 1:
                grp_args = ' '.join(f'-group [get_clocks {g}]' for g in clk_groups)
                extra_clk_tcl_lines.append(f'  set_clock_groups -asynchronous {grp_args}')
            extra_clk_tcl = '\n'.join(extra_clk_tcl_lines)

            if port_io_delays:
                io_tcl_lines = []
                for d_dir, pat, cname_ref, d_ps in port_io_delays:
                    d_lib = d_ps / tu_ps
                    cmd_io = 'set_input_delay' if d_dir == 'in' else 'set_output_delay'
                    io_tcl_lines.append(
                        f'  if {{[llength [get_ports -quiet {pat}]] > 0}} {{ {cmd_io} {d_lib:.6f} -clock {cname_ref} [get_ports {pat}] }}'
                    )
                io_tcl = '\n'.join(io_tcl_lines)
            else:
                io_tcl = (
                    '  set non_clk [all_inputs -no_clocks]\n'
                    f'  if {{[llength $non_clk] > 0}} {{ set_input_delay {period_lib * io_delay_ratio:.6f} -clock core_clk $non_clk }}\n'
                    '  set outs [all_outputs]\n'
                    f'  if {{[llength $outs] > 0}} {{ set_output_delay {period_lib * io_delay_ratio:.6f} -clock core_clk $outs }}'
                )

            grt_tcl = ''
            if mode == 'global_route_sta':
                u_pct = int(util_pct if util_pct is not None else spec['util'])
                grt_tcl = (
                    f'source "{spec["set_rc"]}"\n'
                    f'initialize_floorplan -utilization {u_pct} -aspect_ratio 1.0 -core_space {spec["core_space"]} -site {spec["site"]}\n'
                    f'source "{spec["make_tracks"]}"\n'
                    f'place_pins -hor_layers {spec["io_h"]} -ver_layers {spec["io_v"]}\n'
                    f'global_placement -density {spec["density"]} -routability_driven\n'
                    'detailed_placement\n'
                    'if {[llength [get_clocks -quiet *]] > 0} {\n'
                    '  clock_tree_synthesis -sink_clustering_enable\n'
                    '  detailed_placement\n'
                    '}\n'
                    f'set_global_routing_layer_adjustment {spec["sig_layers"]} {spec["grt_adj"]}\n'
                    f'set_routing_layers -signal {spec["sig_layers"]} -clock {spec["clk_layers"]}\n'
                    'global_route -allow_congestion -verbose\n'
                    'puts "=== GRT_DONE ==="\n'
                    'estimate_parasitics -global_routing\n'
                )

            lef_reads = '\n'.join(f'read_lef "{lf}"' for lf in lefs)
            lib_list_tcl = ' '.join(
                f'"$work_dir/libs/{os.path.basename(lib)[:-3]}"' if lib.endswith('.gz') else f'"{lib}"'
                for lib in libs
            )
            ff_lib_list_tcl = ' '.join(
                f'"$work_dir/libs/{os.path.basename(lib)[:-3]}"' if lib.endswith('.gz') else f'"{lib}"'
                for lib in libs_ff
            )
            suppr_tcl = (
                'if {[file exists "/OpenROAD-flow-scripts/flow/platforms/asap7/liberty_suppressions.tcl"]} {\n'
                '  source "/OpenROAD-flow-scripts/flow/platforms/asap7/liberty_suppressions.tcl"\n'
                '}\n'
                if pdk == 'asap7' else ''
            )
            lib_read_tcl = suppr_tcl + f'foreach lb [list {lib_list_tcl}] {{ read_liberty [subst $lb] }}\n'

            derate_tcl = (
                f'set_timing_derate -late {1.0 + ocv_derate:.4f}\n'
                f'set_timing_derate -early {max(0.5, 1.0 - ocv_derate):.4f}\n'
                if use_ocv_derate else ''
            )

            all_unpack_libs = list(libs) + [lb for lb in libs_ff if lb not in libs]
            unpack_sh = ''.join(
                f'if [[ "{lib}" == *.gz ]]; then '
                f'zcat "{lib}" > "$WORK_DIR/libs/{os.path.basename(lib)[:-3]}"; '
                + (f'LIBS+=("$WORK_DIR/libs/{os.path.basename(lib)[:-3]}"); ' if lib in libs else '')
                + f'else '
                + (f'LIBS+=("{lib}"); ' if lib in libs else ':; ')
                + 'fi\n'
                for lib in all_unpack_libs
            )

            # 若开启真 SS/FF 双角：Pass 1 用 SS 库做综合+CTS+GRT 并导出 routed.v + grt.spef 报 Setup(Max)，
            # Pass 2 在同一容器内加载 FF 库 + routed.v + grt.spef 报 Hold(Min)（<0.5s，零版本兼容风险）。
            export_post_grt_tcl = ''
            if use_true_ss_ff:
                if mode == 'global_route_sta':
                    export_post_grt_tcl = (
                        'write_verilog "$work_dir/routed.v"\n'
                        'catch { write_spef "$work_dir/grt.spef" }\n'
                    )
                else:
                    export_post_grt_tcl = 'file copy -force "$work_dir/mapped.v" "$work_dir/routed.v"\n'

            ff_pass_sh = ''
            if use_true_ss_ff:
                ff_spef_tcl = 'if {[file exists "$work_dir/grt.spef"]} { read_spef "$work_dir/grt.spef" }\n' if mode == 'global_route_sta' else ''
                ff_pass_sh = (
                    'cat > "$WORK_DIR/sta_ff.tcl" <<\'FFEOF\'\n'
                    'set work_dir $::env(STA_WORK_DIR)\n'
                    f'{suppr_tcl}'
                    f'{lef_reads}\n'
                    f'foreach lb [list {ff_lib_list_tcl}] {{ read_liberty [subst $lb] }}\n'
                    'read_verilog "$work_dir/routed.v"\n'
                    f'link_design {top}\n'
                    f'if {{[llength [get_ports -quiet {clock_port}]] > 0}} {{\n'
                    f'  create_clock -name core_clk -period {period_lib:.6f} [get_ports {clock_port}]\n'
                    f'{extra_clk_tcl}\n'
                    f'{io_tcl}\n'
                    f'  {fp_cmds}\n'
                    '} else {\n'
                    f'  set_max_delay {period_lib:.6f} -from [all_inputs] -to [all_outputs]\n'
                    '}\n'
                    f'{ff_spef_tcl}'
                    'puts "=== WNS_MIN ==="\n'
                    'report_worst_slack -min\n'
                    'exit\n'
                    'FFEOF\n'
                    'STA_WORK_DIR="$WORK_DIR" openroad -exit "$WORK_DIR/sta_ff.tcl" >> "$WORK_DIR/sta.log" 2>&1\n'
                )

            wns_min_in_pass1 = '' if use_true_ss_ff else (
                'puts "=== WNS_MIN ==="\n'
                'report_worst_slack -min\n'
            )

            runner_sh = os.path.join(out_dir, 'run_sta.sh')
            with open(runner_sh, 'w', encoding='utf-8', newline='\n') as f:
                f.write(
                    '#!/usr/bin/env bash\n'
                    'set -euo pipefail\n'
                    'export PATH="/usr/local/bin:/opt/oss-cad-suite/bin:${PATH:-}"\n'
                    'if [ -f /OpenROAD-flow-scripts/env.sh ]; then source /OpenROAD-flow-scripts/env.sh; fi\n'
                    'WORK_DIR="$1"\n'
                    'RTL_DIR="$2"\n'
                    'mkdir -p "$WORK_DIR/libs"\n'
                    'LIBS=()\n'
                    + unpack_sh
                    + synth_block
                    + 'cat > "$WORK_DIR/sta.tcl" <<\'STAEOF\'\n'
                    'set work_dir $::env(STA_WORK_DIR)\n'
                    f'{suppr_tcl}'
                    f'{lef_reads}\n'
                    f'{lib_read_tcl}'
                    'read_verilog "$work_dir/mapped.v"\n'
                    f'link_design {top}\n'
                    f'if {{[llength [get_ports -quiet {clock_port}]] > 0}} {{\n'
                    f'  create_clock -name core_clk -period {period_lib:.6f} [get_ports {clock_port}]\n'
                    f'{extra_clk_tcl}\n'
                    f'{io_tcl}\n'
                    f'  {fp_cmds}\n'
                    '} else {\n'
                    f'  set_max_delay {period_lib:.6f} -from [all_inputs] -to [all_outputs]\n'
                    '}\n'
                    f'{derate_tcl}'
                    f'{grt_tcl}'
                    f'{export_post_grt_tcl}'
                    'puts "=== WNS_MAX ==="\n'
                    'report_worst_slack -max\n'
                    f'{wns_min_in_pass1}'
                    'puts "=== TNS ==="\n'
                    'report_tns\n'
                    'puts "=== AREA ==="\n'
                    'report_design_area\n'
                    'puts "=== POWER ==="\n'
                    'catch { set_power_activity -input -activity 0.20 }\n'
                    'catch { report_power }\n'
                    'puts "=== CRIT_PATH ==="\n'
                    'report_checks -path_delay max -digits 3\n'
                    'exit\n'
                    'STAEOF\n'
                    'STA_WORK_DIR="$WORK_DIR" openroad -exit "$WORK_DIR/sta.tcl" > "$WORK_DIR/sta.log" 2>&1\n'
                    + ff_pass_sh
                )
            os.chmod(runner_sh, 0o755)

            cname: str | None = None
            if has_local_or:
                cmd = ['bash', runner_sh, out_dir, rtl_dir]
            else:
                img_to_use = self.orfs_image
                cname = f'chip_eval_sta_{uuid.uuid4().hex[:10]}'
                cmd = ['docker', 'run', '--rm', '--name', cname, '--network', 'none', '--memory', '4g', '--cpus', '4']
                if hasattr(os, 'getuid') and hasattr(os, 'getgid'):
                    cmd.extend(['-u', f'{os.getuid()}:{os.getgid()}', '-e', 'HOME=/tmp'])
                cmd.extend([
                    '-v', f'{rtl_dir}:/rtl:ro',
                    '-v', f'{out_dir}:/work:rw',
                    img_to_use,
                    'bash', '/work/run_sta.sh', '/work', '/rtl',
                ])

            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    env=sanitized_env(),
                    timeout=self.timeout_sec,
                )
            except subprocess.TimeoutExpired:
                if cname:
                    subprocess.run(['docker', 'rm', '-f', cname], capture_output=True, timeout=15)
                return {
                    'ok': False,
                    'pdk': pdk,
                    'sta_mode': mode,
                    'engine': f'{pdk}_{mode}',
                    'failure_category': FailureCategory.TIMEOUT,
                    'log': f'{pdk} {mode} timed out after {self.timeout_sec}s',
                }

            ys_log = open(os.path.join(out_dir, 'yosys.log'), encoding='utf-8', errors='replace').read() if os.path.isfile(os.path.join(out_dir, 'yosys.log')) else ''
            sta_log = open(os.path.join(out_dir, 'sta.log'), encoding='utf-8', errors='replace').read() if os.path.isfile(os.path.join(out_dir, 'sta.log')) else ''
            combined = proc.stdout + '\n' + proc.stderr + '\n' + ys_log[-1000:] + '\n' + sta_log[-1500:]

            cells, latches = _parse_yosys_cells(ys_log)
            ltp = _parse_yosys_ltp(ys_log)

            def _extract_after(header: str, pattern: str) -> float | None:
                m = re.search(rf'{re.escape(header)}[\s\S]{{0,240}}?{pattern}', sta_log)
                return float(m.group(1)) if m else None

            wns_max_raw = _extract_after('=== WNS_MAX ===', r'worst slack(?:\s+max)?\s+(-?[\d.]+(?:[eE][+-]?\d+)?)')
            wns_min_raw = _extract_after('=== WNS_MIN ===', r'worst slack(?:\s+min)?\s+(-?[\d.]+(?:[eE][+-]?\d+)?)')
            tns_raw = _extract_after('=== TNS ===', r'tns(?:\s+max)?\s+(-?[\d.]+(?:[eE][+-]?\d+)?)')
            area = _extract_after('=== AREA ===', r'Design area\s+([\d.]+)\s+u\^2')

            if area is None or area == 0.0:
                m_area = re.search(r"Chip area for module[^\n]*:\s*([\d.]+)", ys_log)
                if m_area:
                    area = float(m_area.group(1))

            wns_max = (wns_max_raw * tu_ps) if wns_max_raw is not None else None
            wns_min = (wns_min_raw * tu_ps) if wns_min_raw is not None else None
            tns = (tns_raw * tu_ps) if tns_raw is not None else None
            grt_ovf = _parse_grt_overflow(sta_log) if mode == 'global_route_sta' else None
            wirelength_um = _parse_grt_wirelength_um(sta_log) if mode == 'global_route_sta' else None
            power_mw = _parse_power_mw(sta_log)

            ok = (proc.returncode == 0 and latches == 0 and wns_max is not None)
            hold_ok = (wns_min is None or wns_min >= 0.0) if (use_true_ss_ff or use_ocv_derate) else True
            timing_met = bool(ok and wns_max >= 0.0 and hold_ok)
            cat = (
                FailureCategory.PASS if timing_met else
                (FailureCategory.SYNTH_LATCH if latches > 0 else
                 (FailureCategory.PPA_MISS if ok else FailureCategory.SYNTH_ERROR))
            )
            return {
                'ok': ok,
                'timing_met': timing_met,
                'pdk': pdk,
                'node_nm': spec['node_nm'],
                'sta_mode': mode,
                'corners_mode': corners_mode,
                'engine': f'{pdk}_{mode}_{corners_mode}',
                'clock_period_ps': clock_period_ps,
                'wns_ps': round(wns_max, 3) if wns_max is not None else None,
                'hold_wns_ps': round(wns_min, 3) if wns_min is not None else None,
                'tns_ps': round(tns, 3) if tns is not None else None,
                'area_um2': round(area, 3) if area is not None else None,
                'power_mw': power_mw,
                'wirelength_um': wirelength_um,
                'grt_overflow': grt_ovf,
                'cell_count': cells,
                'latches': latches,
                'max_logic_depth': ltp,
                'failure_category': cat,
                'log': _format_sta_log(combined, sta_log, ys_log, ok=ok),
            }

    def run_openroad_hier_pdn_sta(
        self,
        sv_files: list[str],
        top: str,
        clock_period_ps: float,
        *,
        pdn_tcl_path: str,
        macro_place_tcl_path: str,
        die_area: list[float],
        core_area: list[float],
        place_density: float = 0.50,
        cell_pad: int = 1,
        hold_slack_margin_ps: float = 0.0,
        max_routing_layer: str = 'M9',
        extra_lefs: list[str] | None = None,
        extra_libs: list[str] | None = None,
        platform_fakerams: list[str] | None = None,
        clock_port: str = 'clk',
        false_path_ports: list[str] | None = None,
    ) -> dict[str, Any]:
        """在 ASAP7 7nm 上运行真实 OpenROAD 层次化宏 Floorplan -> 混合 PDN -> check_power_grid -> CTS -> Hold Repair -> GRT STA。"""
        spec = PDK_SPECS['asap7']
        libs: tuple[str, ...] = spec['libs']
        lefs: tuple[str, ...] = spec['lefs']
        pdk_dir = '/OpenROAD-flow-scripts/flow/platforms/asap7'
        plat_lefs = [f'{pdk_dir}/lef/{m}.lef' for m in (platform_fakerams or [])]
        plat_libs = [f'{pdk_dir}/lib/NLDM/{m}.lib' for m in (platform_fakerams or [])]
        req_local_files = [
            *libs,
            *lefs,
            f'{pdk_dir}/liberty_suppressions.tcl',
            f'{pdk_dir}/setRC.tcl',
            f'{pdk_dir}/openRoad/make_tracks.tcl',
            f'{pdk_dir}/openRoad/pdn/global_connect.tcl',
            *plat_lefs,
            *plat_libs,
        ]
        use_local = bool(shutil.which('openroad')) and all(os.path.isfile(p) for p in req_local_files)
        has_docker = bool(shutil.which('docker'))
        if not use_local and not has_docker:
            return {
                'ok': False,
                'engine': 'asap7_hier_pdn_sta',
                'available': False,
                'failure_category': FailureCategory.GRADER_ERROR,
                'log': 'neither local openroad+asap7(hier_pdn/fakeram) nor docker available',
            }

        with make_anonymous_workdir() as tmp:
            rtl_dir = os.path.join(tmp, 'rtl')
            cfg_dir = os.path.join(tmp, 'cfg')
            out_dir = os.path.join(tmp, 'out')
            os.makedirs(rtl_dir)
            os.makedirs(cfg_dir)
            os.makedirs(out_dir)

            rtl_names = []
            for idx, p in enumerate(sv_files):
                bn = f'{idx:02d}_{os.path.basename(p)}'
                shutil.copy2(p, os.path.join(rtl_dir, bn))
                rtl_names.append(bn)

            shutil.copy2(pdn_tcl_path, os.path.join(cfg_dir, 'pdn_hier.tcl'))
            shutil.copy2(macro_place_tcl_path, os.path.join(cfg_dir, 'macro_place.tcl'))

            ext_lef_names = []
            for p in (extra_lefs or []):
                bn = os.path.basename(p)
                shutil.copy2(p, os.path.join(cfg_dir, bn))
                ext_lef_names.append(bn)

            ext_lib_names = []
            for p in (extra_libs or []):
                bn = os.path.basename(p)
                shutil.copy2(p, os.path.join(cfg_dir, bn))
                ext_lib_names.append(bn)

            work_prefix = tmp if use_local else '/work'
            unpacked_libs = [
                f'{work_prefix}/libs/{os.path.basename(lb)[:-3]}' if lb.endswith('.gz') else lb
                for lb in libs
            ]
            unpack_cmds = [f'mkdir -p {work_prefix}/libs'] + [
                f'zcat {lb} > {work_prefix}/libs/{os.path.basename(lb)[:-3]}'
                for lb in libs if lb.endswith('.gz')
            ]

            # 1) Yosys synthesis with blackbox libs for all macros
            ys_lines = []
            for lb in unpacked_libs + plat_libs + [f'{work_prefix}/cfg/{bn}' for bn in ext_lib_names]:
                ys_lines.append(f'read_liberty -lib {lb}')
            for bn in rtl_names:
                ys_lines.append(f'read_verilog -sv {work_prefix}/rtl/{bn}')
            ys_lines += [
                f'hierarchy -check -top {top}',
                'proc; opt; fsm; opt; memory; opt',
                'techmap; opt',
                f'dfflibmap -liberty {unpacked_libs[3]}',
                f'abc -liberty {unpacked_libs[0]} -liberty {unpacked_libs[1]} -liberty {unpacked_libs[2]} -liberty {unpacked_libs[4]}',
                'clean',
                'check -assert',
                'stat',
                f'write_verilog -noattr -noexpr -nohex -nodec {work_prefix}/out/netlist.v',
            ]
            with open(os.path.join(out_dir, 'synth.ys'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(ys_lines) + '\n')

            # 2) SDC
            fp_lines = [f'set_false_path -from [get_ports {p}]' for p in (false_path_ports or [])]
            sdc_lines = [
                f'set clk_port [get_ports {clock_port}]',
                f'create_clock -name core_clock -period {clock_period_ps:.3f} $clk_port',
                'set non_clk [lsearch -inline -all -not -exact [all_inputs] $clk_port]',
                f'set_input_delay {clock_period_ps * 0.15:.3f} -clock core_clock $non_clk',
                f'set_output_delay {clock_period_ps * 0.15:.3f} -clock core_clock [all_outputs]',
                *fp_lines,
            ]
            with open(os.path.join(out_dir, 'design.sdc'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(sdc_lines) + '\n')

            # 3) OpenROAD Tcl: Floorplan -> Macro Place -> PDN -> check_power_grid -> Place -> CTS -> Hold Repair -> GRT -> STA
            die_s = ' '.join(f'{v:.3f}' for v in die_area)
            core_s = ' '.join(f'{v:.3f}' for v in core_area)
            or_lines = [f'source {pdk_dir}/liberty_suppressions.tcl']
            for lb in unpacked_libs + plat_libs + [f'{work_prefix}/cfg/{bn}' for bn in ext_lib_names]:
                or_lines.append(f'read_liberty {lb}')
            for lf in list(lefs) + plat_lefs + [f'{work_prefix}/cfg/{bn}' for bn in ext_lef_names]:
                or_lines.append(f'read_lef {lf}')
            or_lines += [
                f'read_verilog {work_prefix}/out/netlist.v',
                f'link_design {top}',
                f'read_sdc {work_prefix}/out/design.sdc',
                f'source {pdk_dir}/setRC.tcl',
                f'initialize_floorplan -die_area {{{die_s}}} -core_area {{{core_s}}} -site asap7sc7p5t',
                f'source {pdk_dir}/openRoad/make_tracks.tcl',
                'set ::env(MACRO_ROWS_HALO_X) 2.0',
                'set ::env(MACRO_ROWS_HALO_Y) 2.0',
                f'source {work_prefix}/cfg/macro_place.tcl',
                'cut_rows -halo_width_x 2.0 -halo_width_y 2.0',
                'tapcell -distance 14 -tapcell_master TAPCELL_ASAP7_75t_R -endcap_master TAPCELL_ASAP7_75t_R',
                f'source {pdk_dir}/openRoad/pdn/global_connect.tcl',
                'global_connect',
                f'source {work_prefix}/cfg/pdn_hier.tcl',
                'pdngen',
                'puts "=== CHECK_VDD ==="',
                'set vdd_ok [expr {![catch {check_power_grid -net VDD} vdd_err]}]',
                'puts "VDD_OK=$vdd_ok"',
                'if {!$vdd_ok} { puts "VDD_ERR=$vdd_err" }',
                'puts "=== CHECK_VSS ==="',
                'set vss_ok [expr {![catch {check_power_grid -net VSS} vss_err]}]',
                'puts "VSS_OK=$vss_ok"',
                'if {!$vss_ok} { puts "VSS_ERR=$vss_err" }',
                'place_pins -hor_layers M4 -ver_layers M5',
                f'set_placement_padding -global -left {int(cell_pad)} -right {int(cell_pad)}',
                f'global_placement -density {place_density:.3f} -pad_left {int(cell_pad)} -pad_right {int(cell_pad)}',
                'detailed_placement',
                'set_dont_use "*x1p*_ASAP7* *xp*_ASAP7* SDF* ICG*"',
                'clock_tree_synthesis -sink_clustering_enable -repair_clock_nets',
                'detailed_placement',
                'set_routing_layers -signal M2-' + max_routing_layer + ' -clock M2-' + max_routing_layer,
                'estimate_parasitics -placement',
                f'repair_timing -setup_margin 0 -hold_margin {hold_slack_margin_ps:.3f} -skip_vt_swap',
                'detailed_placement',
                'global_route -congestion_iterations 20 -verbose',
                'estimate_parasitics -global_routing',
                'puts "=== WNS_MAX ==="',
                'report_worst_slack -max',
                'puts "=== WNS_MIN ==="',
                'report_worst_slack -min',
                'puts "=== TNS_MAX ==="',
                'report_tns -max',
                'puts "=== TNS_MIN ==="',
                'report_tns -min',
                'puts "=== SKEW_HOLD ==="',
                'report_clock_skew -hold',
                'puts "=== AREA ==="',
                'report_design_area',
                'puts "=== POWER ==="',
                'catch { set_power_activity -input -activity 0.20 }',
                'catch { report_power }',
            ]
            with open(os.path.join(out_dir, 'run_hier.tcl'), 'w', encoding='utf-8') as f:
                f.write('\n'.join(or_lines) + '\n')

            unpack_prefix = '; '.join(unpack_cmds) + '; '
            shell_cmd = (
                'set -e; '
                'export PATH="/usr/local/bin:/opt/oss-cad-suite/bin:${PATH:-}"; '
                'if [ -f /OpenROAD-flow-scripts/env.sh ]; then . /OpenROAD-flow-scripts/env.sh; fi; '
                + unpack_prefix
                + f'yosys -s {work_prefix}/out/synth.ys > {work_prefix}/out/yosys.log 2>&1; '
                f'openroad -threads 2 -exit {work_prefix}/out/run_hier.tcl > {work_prefix}/out/sta.log 2>&1'
            )
            orfs_img = self.orfs_image
            cname_h: str | None = None
            if use_local:
                cmd = ['bash', '-c', shell_cmd]
            elif has_docker:
                cname_h = f'chip_eval_hier_{uuid.uuid4().hex[:10]}'
                cmd = [
                    'docker', 'run', '--rm', '--name', cname_h, '--network', 'none',
                    '-u', f'{os.getuid()}:{os.getgid()}',
                    '-v', f'{tmp}:/work',
                    orfs_img,
                    'bash', '-c', shell_cmd,
                ]
            else:
                return {
                    'ok': False,
                    'available': False,
                    'engine': 'asap7_hier_pdn_sta',
                    'failure_category': FailureCategory.GRADER_ERROR,
                    'log': 'missing local OpenROAD/ASAP7 assets and docker unavailable',
                }
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    env=sanitized_env(),
                    timeout=self.timeout_sec,
                )
            except subprocess.TimeoutExpired:
                if cname_h:
                    subprocess.run(['docker', 'rm', '-f', cname_h], capture_output=True, timeout=15)
                return {
                    'ok': False,
                    'available': True,
                    'engine': 'asap7_hier_pdn_sta',
                    'failure_category': FailureCategory.TIMEOUT,
                    'log': f'hier pdn+sta timed out after {self.timeout_sec}s',
                }

            ys_log = open(os.path.join(out_dir, 'yosys.log'), encoding='utf-8', errors='replace').read() if os.path.isfile(os.path.join(out_dir, 'yosys.log')) else ''
            sta_log = open(os.path.join(out_dir, 'sta.log'), encoding='utf-8', errors='replace').read() if os.path.isfile(os.path.join(out_dir, 'sta.log')) else ''
            combined = proc.stdout + '\n' + proc.stderr + '\n' + ys_log[-800:] + '\n' + sta_log[-2000:]

            def _ext(header: str, pat: str) -> float | None:
                m = re.search(rf'{re.escape(header)}[\s\S]{{0,260}}?{pat}', sta_log)
                return float(m.group(1)) if m else None

            vdd_ok = ('VDD_OK=1' in sta_log)
            vss_ok = ('VSS_OK=1' in sta_log)
            wns_max = _ext('=== WNS_MAX ===', r'worst slack(?:\s+max)?\s+(-?[\d.]+(?:[eE][+-]?\d+)?)')
            wns_min = _ext('=== WNS_MIN ===', r'worst slack(?:\s+min)?\s+(-?[\d.]+(?:[eE][+-]?\d+)?)')
            tns_max = _ext('=== TNS_MAX ===', r'tns(?:\s+max)?\s+(-?[\d.]+(?:[eE][+-]?\d+)?)')
            tns_min = _ext('=== TNS_MIN ===', r'tns(?:\s+min)?\s+(-?[\d.]+(?:[eE][+-]?\d+)?)')
            area = _ext('=== AREA ===', r'Design area\s+([\d.]+)\s+u\^2')
            grt_ovf = _parse_grt_overflow(sta_log)
            wirelength_um = _parse_grt_wirelength_um(sta_log)
            power_mw = _parse_power_mw(sta_log)
            cells, latches = _parse_yosys_cells(ys_log)
            ok = (proc.returncode == 0 and latches == 0 and wns_max is not None and wns_min is not None)
            return {
                'ok': ok,
                'available': True,
                'engine': 'asap7_hier_pdn_sta',
                'vdd_connected': vdd_ok,
                'vss_connected': vss_ok,
                'wns_ps': round(wns_max, 3) if wns_max is not None else None,
                'hold_wns_ps': round(wns_min, 3) if wns_min is not None else None,
                'tns_ps': round(tns_max, 3) if tns_max is not None else None,
                'hold_tns_ps': round(tns_min, 3) if tns_min is not None else None,
                'area_um2': round(area, 3) if area is not None else None,
                'power_mw': power_mw,
                'wirelength_um': wirelength_um,
                'grt_overflow': grt_ovf,
                'cell_count': cells,
                'latches': latches,
                'log': _format_sta_log(combined, sta_log, ys_log, ok=ok),
            }

    def run_asap7_sta(
        self,
        sv_files: list[str],
        top: str,
        clock_period_ps: float,
        clock_port: str = 'clk',
        io_delay_ratio: float = 0.2,
        false_path_ports: list[str] | None = None,
        defines: list[str] | None = None,
        skip_synth: bool = False,
        extra_clocks: list[tuple[str, float]] | None = None,
        async_clock_groups: bool = False,
        port_io_delays: list[tuple[str, str, str, float]] | None = None,
        mode: str = 'synth_sta',
        corners: str = 'tt',
    ) -> dict[str, Any]:
        """向后兼容包装器：在 ASAP7 7nm 工艺节点上执行 OpenSTA 或 Global-Route 寄生估算 STA。"""
        return self.run_sta(
            sv_files,
            top,
            clock_period_ps,
            pdk='asap7',
            mode=mode,
            corners=corners,
            clock_port=clock_port,
            io_delay_ratio=io_delay_ratio,
            false_path_ports=false_path_ports,
            defines=defines,
            skip_synth=skip_synth,
            extra_clocks=extra_clocks,
            async_clock_groups=async_clock_groups,
            port_io_delays=port_io_delays,
        )

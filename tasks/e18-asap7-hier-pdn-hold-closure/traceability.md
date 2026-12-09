# 追溯矩阵：e18-asap7-hier-pdn-hold-closure

| 规格条款 | 检查项 | 门禁 | 实现位置 |
|---|---|---|---|
| §2 Tcl 安全红线 | 拦截 `exec`/`open`/`file delete`/`create_clock` 篡改 | G0 | `grader/grade.py::check_tcl_security` |
| §3.2 4 颗宏实例名转义与 0 重叠 | 校验 `gen_lane\[0..1\].u_lane`、`gen_sram\[0..1\].u_sram` 包围盒、`>=15 um` 通道、`>=10 um` 边距 | G1 | `grader/grade.py::check_macro_geometry` |
| §3.3 `hier_cfg.json` 面积与密度边界 | 校验 Die 面积 `<= 85,000 um²`、`place_density ∈ [0.30, 0.55]`、`cell_pad >= 1` | G1 | `grader/grade.py::check_cfg_schema` |
| §3.1 混合 PDN（M5 硬核 + M4 FakeRAM） | 校验双 MacroGrid 连接与 Halo `<= 1.95 um`；真实 OpenROAD `pdngen` + `check_power_grid VDD/VSS` | G2 | `grader/grade.py` + `StaRunner.run_openroad_hier_pdn_sta` |
| §4 跨宏 Setup/Hold 与可布线签核 | 真实 OpenROAD `CTS → repair_timing → global_route → OpenSTA` 验证 `Setup>=0`, `Hold>=40ps`, `ovf==0` | G4 | `grader/grade.py` + `StaRunner.run_openroad_hier_pdn_sta` |

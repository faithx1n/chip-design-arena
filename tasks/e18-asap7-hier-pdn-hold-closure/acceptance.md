# 验收标准：e18-asap7-hier-pdn-hold-closure

| 门禁 | 检查内容 | 通过标准 |
|---|---|---|
| **G0 安全与格式** | 校验 `pdn_hier.tcl`、`macro_place.tcl`、`hier_cfg.json` 存在性、JSON 字段范围及 Tcl 安全策略 | 无 `exec/open/file` 注入，字段全部合法 |
| **G1 宏布局几何** | 解析全部 4 颗宏实例名转义、包围盒重叠、宏间通道与 Core 边距 | 4/4 实例合法、0 重叠、净通道 `>= 15 um`、边距 `>= 10 um`、Die `<= 85,000 um²` |
| **G2 混合 PDN 连通** | 验证同时覆盖 `mini_mac_macro`（M5↔M6）与 `fakeram7_64x256`（M4↔M5），并在真实 OpenROAD 中跑通 `pdngen` + `check_power_grid` | `VDD_OK == 1` 且 `VSS_OK == 1` |
| **G4 时序与绕线** | 真实 ASAP7 OpenROAD `place → CTS → repair_timing → global_route → OpenSTA`（`2000 ps`） | `Setup WNS >= 0`、`Hold WNS >= 40 ps`、`grt_overflow == 0`；全部门禁通过得 `60.0` 底分，以官方参考解（`80.0` 分）为锚点按 `die_area_um2`、有效周期、功耗 `power_mw` 与绕线线长 `wirelength_um` 计算 `(60.0, 100.0)` 连续得分 |

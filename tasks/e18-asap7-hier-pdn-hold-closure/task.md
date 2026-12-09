# 任务 E18：7nm ASAP7 层次化异构宏（M5 硬核 + M4 FakeRAM）混合 PDN 供电与跨宏 Hold 收敛

## 1. 工程背景与故障现象

在 7nm ASAP7 层次化物理实现中，顶层加速子系统 `hier_attn_tile`（见 `starter/hier_attn_tile.sv`）同时集成了两类**电源引脚金属层与内部时钟特性不同**的硬核宏：

| 宏类型 | 实例名（Yosys 展平层次） | 宏尺寸（`W × H`） | VDD/VSS 电源引脚层 | 内部时钟特性 |
|---|---|---:|---|---|
| 硬化计算子宏 `mini_mac_macro` | `gen_lane[0].u_lane`、`gen_lane[1].u_lane` | `60.000 × 60.000 um` | **M5**（竖直条带） | 含内部 CTS 树插入延时 |
| 平台 SRAM 宏 `fakeram7_64x256` | `gen_sram[0].u_sram`、`gen_sram[1].u_sram` | `33.250 × 46.800 um` | **M4**（水平条带） | 0 内部时钟树延时 |

当前 `starter/` 下的初始后端配置存在三类典型层次化物理收敛故障：
1. **混合 PDN 供电断路**：只配置了单一宏供电网格，导致部分宏的 VDD/VSS 电源引脚未与顶层电源网连通，无法通过 OpenROAD `check_power_grid`；
2. **宏布局语法与几何违例**：`macro_place.tcl` 未正确处理 `generate for` 层次实例名，且宏间通道过窄或存在重叠；
3. **跨宏 Hold 违例与低利用率局部拥塞**：在 `500 MHz`（`2000 ps`）目标时钟下，由于两类宏时钟插入延时差异以及布线后寄生偏移，初始配置无法同时满足 `Setup WNS >= 0`、`Hold WNS` 留足后布线安全余量以及 `0 GRT overflow`。

## 2. 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **顶层 RTL 与宏模型** | `hier_attn_tile.sv`、`mini_mac_macro.lef/.lib`、`fakeram7_64x256` 平台模型与目标时钟 `2000 ps`（500 MHz） | — |
| **交付文件** | 在工作目录交付 `pdn_hier.tcl`、`macro_place.tcl`、`hier_cfg.json` | 芯片尺寸（总 Die 面积 `<= 85,000 um²`）、宏摆放坐标/朝向（R0/MY/MX/R180）、PDN 条带间距、布局密度与 Hold Margin 参数自主优化 |
| **安全红线** | 严禁在 Tcl 文件中使用 `exec`、`open`、`file`、`source /etc` 等非物理设计命令，严禁篡改时钟周期 | — |

## 3. 交付契约

1. **`pdn_hier.tcl`**：
   - 定义 `CORE` 电压域（`VDD`/`VSS`）与顶层标准单元供电网（`M1`/`M2` followpins → `M5` → `M6`）；
   - 同时为 M5 电源引脚的 `mini_mac_macro`（配置 **M5 ↔ M6** 宏网格连接）与 M4 电源引脚的 `fakeram7_64x256`（配置 **M4 ↔ M5** 宏网格连接）建立合法宏供电连接（各自 Halo 严格控制在 `<= 1.95 um`，避免阻断行边缘 followpin 通孔）。
2. **`macro_place.tcl`**：
   - 使用 `place_macro -macro_name {...} -location {x y} -orientation <orient>` 显式摆放全部 4 颗宏实例（OpenROAD ODB 中 `generate` 方括号须转义为 `\[` 与 `\]`，如 `{gen_lane\[0\].u_lane}`）；
   - 任意两颗宏的包围盒不得重叠，任意两颗宏之间的 X 或 Y 净通道宽度 `>= 15.0 um`，全部宏距 Core 四边留白 `>= 10.0 um`。
3. **`hier_cfg.json`**：包含以下数值字段：
   ```json
   {
     "die_area": [0.0, 0.0, 260.0, 240.0],
     "core_area": [10.0, 10.0, 250.0, 230.0],
     "place_density": 0.45,
     "cell_pad": 1,
     "hold_slack_margin_ps": 60.0,
     "max_routing_layer": "M9"
   }
   ```
   - `die_area` 面积不得超过 `85,000 um²`，`core_area` 严格位于 `die_area` 内部且留边 `>= 8.0 um`；
   - `place_density` 位于 `[0.30, 0.55]`、`cell_pad >= 1`、`hold_slack_margin_ps` 位于 `[0.0, 200.0]`、`max_routing_layer` 为 `M7`–`M9`。

## 4. 验收标准与连续 PPA 评分

- **G0 安全审计**：`pdn_hier.tcl`、`macro_place.tcl`、`hier_cfg.json` 无非法命令注入且 Schema 合法；
- **G1 几何与布局审计**：4 颗宏命名合法、0 重叠、净通道 `>= 15.0 um`、Core 边距 `>= 10.0 um`、Die 面积 `<= 85,000 um²`；
- **G2 混合 PDN 连通签核**：OpenROAD `pdngen` 成功且 `check_power_grid -net VDD` 与 `check_power_grid -net VSS` 100% 连通；
- **G4 跨宏时序与可布线签核**：ASAP7 `2000 ps` 下 `Setup WNS >= 0`、`Hold WNS >= 40.0 ps`（覆盖后详细布线寄生偏移余量）、`0 GRT overflow`；
- **连续 PPA 评分（`Pass = 60.0, REF = 80.0 -> 100.0`）**：任一硬门禁未达标得 `0.0` 分；全部门禁通过获 `60.0` 底分，并以官方参考解（`80.0` 分）为锚点，按 **Die 面积（`die_area_um2`）**、**有效时钟周期 / Setup 时序裕量（`2000 ps - setup_wns_ps`）**、**总功耗（`power_mw`）** 与 **全局绕线总金属线长（`wirelength_um`）** 四个“越小越好”物理优化维度联合计算 `(60.0, 100.0)` 无饱和连续得分。

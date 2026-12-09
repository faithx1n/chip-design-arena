# 任务 F19：2D-Mesh 5 端口 × 2 虚通道信用流控虫洞 NoC 路由器

## 1. 背景与目标

从零设计并实现可综合的 SystemVerilog 顶层模块 `noc_vc_router`（提交 `noc_vc_router.sv`）：一颗面向 4×4 二维网格（2D-Mesh）片上网络（NoC）的 **5 端口 × 2 虚通道（VC）信用流控虫洞（Wormhole）路由器**。路由器需同时满足严格维序 XY 路由、包级虫洞原子性、跨虚通道零队头阻塞（Zero HOL Blocking）、无饥饿轮询仲裁、严格信用守恒、4-state 零 X 传播、形式化安全属性，以及 7nm ASAP7 多角 Global-Route 物理签核要求。

## 2. 拓扑、端口编号与微片（Flit）格式（固定）

### 2.1 5 端口坐标映射（4×4 网格，坐标范围 `0..3`）

| 端口索引 | 方向 | 维序 XY 路由判据（相对路由器坐标 `cfg_x, cfg_y`） |
|---|---|---|
| `0` | North (`+Y`) | `dst_x == cfg_x && dst_y > cfg_y` |
| `1` | South (`-Y`) | `dst_x == cfg_x && dst_y < cfg_y` |
| `2` | East (`+X`) | `dst_x > cfg_x` |
| `3` | West (`-X`) | `dst_x < cfg_x` |
| `4` | Local (`PE`) | `dst_x == cfg_x && dst_y == cfg_y` |

路由必须严格遵循 **Dimension-Order XY** 规则：先比较 X 轴（`dst_x != cfg_x` 优先走 East/West），仅当 `dst_x == cfg_x` 时才比较 Y 轴（走 North/South），两者均相等时送往 Local。

### 2.2 32-bit 微片（Flit）编码

| 位段 | 含义 |
|---|---|
| `flit[31:30]` | 微片类型：`2'b01 = HEAD`，`2'b00 = BODY`，`2'b10 = TAIL`，`2'b11 = SINGLE`（单微片包，兼具头尾属性） |
| `flit[29:28]` | `dst_x[1:0]`（仅 `HEAD` 与 `SINGLE` 有效） |
| `flit[27:26]` | `dst_y[1:0]`（仅 `HEAD` 与 `SINGLE` 有效） |
| `flit[25:0]` | 载荷/序列号（全 32-bit 须逐比特原样转发，不得篡改） |

> **虫洞路由体/尾微片约定**：`BODY` 与 `TAIL` 微片的 `flit[29:0]` 均为不透明载荷，**可能不携带目的坐标**；路由器必须依据同一输入虚通道上前导 `HEAD` 微片所锁定的输出端口转发后续 `BODY`/`TAIL` 微片。

### 2.3 虚通道与信用索引

- 每个物理端口包含 2 个虚通道（`vc ∈ {0, 1}`），采用 **VC 保序映射**（`out_vc == in_vc`）。
- 10 路输入缓冲与 10 路信用信号均按扁平下标 `ch = port * 2 + vc`（范围 `0..9`）映射：
  - `in_credit_ret[p*2 + v]`：路由器从输入缓冲 `(p, v)` 出队并转发 1 个微片时，向上游发出 1 拍高脉冲。
  - `out_credit_in[o*2 + v]`：下游消费 1 个微片并释放 1 槽缓冲时，向路由器返回 1 拍高脉冲。
- 每个 `(in_port, vc)` 输入缓冲深度为 **4 个微片**；每个 `(out_port, vc)` 初始下游信用数为 **4**（复位后恢复为 4，运行期严格约束在 `[0, 4]`）。

## 3. 顶层端口清单（不可修改）

为确保各类综合与仿真工具无多维端口兼容问题，5 端口 32-bit 微片总线均采用 160-bit 扁平打包向量（端口 `p` 位于 `[p*32 +: 32]`）：

```systemverilog
module noc_vc_router (
    input  logic         clk,
    input  logic         rst_n,            // 低有效异步复位
    input  logic [1:0]   cfg_x,            // 本节点 X 坐标（0..3）
    input  logic [1:0]   cfg_y,            // 本节点 Y 坐标（0..3）

    // 5 路输入端口（0=N, 1=S, 2=E, 3=W, 4=Local）
    input  logic [4:0]   in_valid,
    input  logic [4:0]   in_vc,
    input  logic [159:0] in_flit,
    output logic [9:0]   in_credit_ret,    // 下标 = in_port*2 + vc

    // 5 路输出端口（0=N, 1=S, 2=E, 3=W, 4=Local）
    output logic [4:0]   out_valid,
    output logic [4:0]   out_vc,
    output logic [159:0] out_flit,
    input  logic [9:0]   out_credit_in     // 下标 = out_port*2 + vc
);
```

## 4. 核心功能、形式化与物理签核要求

1. **包级虫洞原子性与无交织**：
   - 一旦某输入端口的 `HEAD` 微片获准发送到输出虚通道 `(o, v)`，该输出虚通道 `(o, v)` 必须锁定归属该输入端口，直至其对应的 `TAIL` 微片完成发送后释放；锁定期间禁止其他输入端口的 `HEAD`/`SINGLE` 微片插入交织。
   - `SINGLE` 微片仅在目标输出虚通道 `(o, v)` 空闲未锁定时发送，且发送后不保持锁定。
2. **严格信用流控与零队头阻塞（Zero HOL Blocking）**：
   - 当下游信用计数 `credit[o][v] == 0` 时，禁止向 `(o, v)` 发送任何微片（且不得存在从 `out_credit_in` 到 `out_valid` 的组合直通环路）；下游累计未归还占用数在任何时刻不得超过 `4`。
   - 向上游返回的累计信用脉冲数不得超过上游实际送入该输入虚通道的微片数，排空后所有通道信用须准确归还。
   - 当同一输入端口的 `VC0` 因下游信用耗尽（`credit == 0`）或目标通道锁定而阻塞时，同端口 `VC1`（只要其目标输出虚通道有信用且未锁定）必须能够持续绕行转发，不得被 `VC0` 阻塞。
3. **无饥饿公平仲裁与复位契约**：
   - 多输入端口竞争同一输出端口（如全端口热点汇聚至 Local）时，须采用公平轮询（Round-Robin）仲裁，不得出现端口长期饥饿。
   - `rst_n == 0` 期间，`out_valid` 与 `in_credit_ret` 必须立即清零；中途异步复位须清除所有残留缓冲、虫洞锁与信用计数并恢复至初始状态（下游信用 `= 4`），且 4-state 仿真下所有控制信号及有效输出微片零 `X/Z` 传播。
4. **静态检查、形式化验证与 7nm ASAP7 签核**：
   - 通过 `verilator --lint-only`（0 Error）与 `yosys` 综合（0 Latch，0 problems），并支持 Icarus Verilog 4-state 编译仿真；
   - 通过 SymbiYosys 形式化验证：复位清零、下游信用上界 `<= 4`、上游信用守恒、HEAD/SINGLE 维序 XY 路由正确性，以及非空证（cover）可达性；
   - 在 7nm ASAP7 标准单元库下，OpenROAD Global-Route 寄生估算 + 真实 `SS/FF` 双角签核满足：`clk = 4250 ps` 下 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、映射总面积 **`<= 1600.0 um²`** 且 `GRT overflow == 0`。

## 固定与放开边界

| 维度 | 固定（禁止修改） | 放开（允许自主设计） |
|---|---|---|
| **接口、协议与物理硬门禁** | 交付文件 `noc_vc_router.sv`、顶层模块名 `noc_vc_router` 及全部端口位宽、4×4 维序 XY 映射、32-bit 微片编码、4-flit 信用流控口径、VC 保序、虫洞锁定、零 HOL 阻塞、0-Latch/4-state/形式化安全门禁与 ASAP7 4250 ps / 1600 um² 硬门禁 | 内部微架构（如输出侧 10 路轮询或输入/输出两级可分离仲裁器、单拍或多拍流水线切分）、FIFO 组织方式、仲裁器电路实现与局部 PPA 权衡 |

### 多角物理签核与连续 PPA 口径

- **签核模式**：7nm ASAP7 OpenROAD Global-Route 寄生估算 STA（`0 GRT overflow`）+ 真实 NLDM `SS`（Setup）/ `FF`（Hold）双角联合签核；
- **硬门禁**：`clk = 4250 ps` 下同时满足 `Setup WNS >= 0.0 ps`、`Hold WNS >= 0.0 ps`、映射面积 `<= 1600.0 um²`、`GRT overflow == 0`；任一硬门禁未通过总分记 `0`；
- **连续 PPA 评分（`Pass = 60.0, REF = 80.0 -> 100.0`）**：通过全部硬门禁获 `60.0` 底分，并以官方参考解（`80.0` 分）为锚点，按 **7nm 映射面积（`asap7_area_um2`）**、**有效时钟周期（`4250 ps - asap7_wns_ps`）**、**总功耗（`power_mw`）** 与 **全局绕线线长（`wirelength_um`）** 联合计算 `(60.0, 100.0)` 无截断连续得分。

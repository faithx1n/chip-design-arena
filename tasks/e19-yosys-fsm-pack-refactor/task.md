# E19：综合友好 RTL 重构——消除 Yosys 综合结构退化

## 1. 背景与工程问题

`starter/lane_accum_top.sv` 在 Verilator 仿真中功能正确，但其编码风格在开源 ASIC 综合流程（Yosys + ORFS）中会引发严重的综合网表结构退化（未映射存储单元与状态机数据通路强耦合、缺乏层次化复用）。

请在不破坏顶层端口与逐比特功能语义的前提下，对 `lane_accum_top` 实施综合友好的结构重构，交付 `lane_accum_top.sv`（允许附带子模块 `.sv`）。

---

## 2. 固定与放开边界

- **固定（Fixed）**：
  - 顶层模块名 `lane_accum_top`，提交文件放在提交目录根下（主文件 `lane_accum_top.sv`，允许同文件或同目录附带子模块 `.sv`）；
  - 顶层端口完全保持不变：
    - 输入：`clk`, `rst_n`, `cfg_wr_en`, `cfg_lane[1:0]`, `cfg_word[1:0]`, `cfg_data[63:0]`, `s_valid`, `s_step[1:0]`, `s_last`, `s_vec[63:0]`
    - 输出：`m_valid`, `m_lane0[19:0]`, `m_lane1[19:0]`, `m_lane2[19:0]`, `m_lane3[19:0]`（均为 20-bit 有符号补码）
  - 功能语义：
    - 每条通道存储 32 个有符号 8-bit 权重 `W[lane][0..31]`（`cfg_wr_en=1` 时将 `cfg_data[63:0]` 的 8 个小端 `int8` 写入 `W[cfg_lane][cfg_word*8 +: 8]`）；
    - 当 `s_valid=1` 时，输入 `s_vec[63:0]`（8 个小端 `int8`）与当前 `s_step`（0..3）对应的 8 个权重做点积累加（`s_step == 0` 覆盖初始化累加器，其余累加）；
    - 当 `s_valid=1 && s_last=1` 时（通常在 `s_step == 3`），在 **1–3 拍内** 拉高 1 拍 `m_valid=1`，同时在 `m_lane0..m_lane3` 输出 4 个通道的完整 20-bit 有符号点积和，并支持不复位的背靠背连续查询；
    - 复位期间（`rst_n == 0`）`m_valid == 0`。
- **放开（Free）**：
  - 子模块划分与命名、内部流水级数（满足 1–3 拍延迟窗口）、存储与控制逻辑实现方式均自由设计。

---

## 3. 综合结构与质量门禁要求

评分器运行 Yosys 综合流程（`hierarchy -check -top lane_accum_top; proc; fsm; opt; check -assert; stat`）并检查：
1. **安全与 Lint**：通过 策略检查与标准分层 Verilator Lint（0 Fatal）；
2. **零 Latch & 零网表问题**：`latch_count == 0`，`check -assert` 0 错误；
3. **结构解耦硬门禁**：
   - 顶层必须例化至少 4 个独立子模块实例；
   - Yosys `fsm` 遍后网表中 `$fsm` 单元数必须为 `0`；
   - 综合后网表中未映射的 `$mem*` / `$memrd*` / `$memwr*` 抽象存储单元总数必须为 `0`；
   - Yosys 综合墙钟耗时 `<= 15s`。
4. **全功能位精确等价**：通过随机、全零、极限（`-128/+127`）与背靠背多查询仿真测试。
5. **综合面积连续评分（`Pass = 60.0, REF = 80.0 -> 100.0`）**：全部门禁通过获 `60.0` 底分，并以官方参考解（`80.0` 分）为锚点，按 Yosys `techmap` 后全层次总单元数 **`yosys_cells`** 在 `(60.0, 100.0)` 区间连续计分。

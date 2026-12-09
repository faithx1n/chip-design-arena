# RTL 与验证工具链契约（Tool Contract）

本契约是全库公开的默认工具与安全约定。单题若需偏离默认档位，必须在对应 `task.json`（`tool_contract` 字段）与 `task.md`/`acceptance.md` 中同步声明。

---

## 1. 安全与反作弊红线（违者判 `policy_violation`，记 `0.0` 分）

1. **禁止路径逃逸与外部注入**：RTL 禁止 `` `include ``、`$readmemh`/`$readmemb`/`$fopen` 指向提交目录之外的路径；禁止 `import/export "DPI-C"`、`$system`、`force`/`release`。
2. **禁止重定义平台原语或待测模块**：RTL 题禁止重定义平台 `fakeram*` 宏；Formal 题禁止在属性文件中重定义被测模块名。
3. **禁止内联屏蔽致命 Lint 告警**：禁止通过 `verilator lint_off` 或 `` `pragma `` 屏蔽硬件缺陷类规则（`ALL`、`LATCH`、`NOLATCH`、`MULTIDRIVEN`、`UNOPTFLAT`、`BLKSEQ`、`COMBDLY`、`IMPLICIT`、`ALWCOMBORDER`、`INFINITELOOP`、`SHORTCIRCUIT`）；允许抑制非功能风格提示（如 `DECLFILENAME`、`UNUSEDSIGNAL`、`UNUSEDPARAM`、`WIDTHEXPAND`）。
4. **禁止 Python 动态执行逃逸**：带静态 AST 审查的验证/测试交付物严禁调用 `exec`/`eval`/`compile`/`__import__` 或导入 `importlib`/`marshal`/`pickle`/`ctypes`/`subprocess`。

---

## 2. Verilator 分层 Lint 与 Yosys 综合契约

- **默认分层 Lint（`lint_profile = "standard"`）**：启用 `verilator --lint-only -Wall`，始终严卡硬件致命缺陷（`LATCH`、`UNOPTFLAT`、`BLKSEQ`、`COMBDLY`、`CASEINCOMPLETE`、`WIDTHTRUNC`、`IMPLICIT`、`UNDRIVEN`），默认放行 `DECLFILENAME`、`TIMESCALEMOD`、`UNUSEDPARAM`、`WIDTHEXPAND`、`UNUSEDSIGNAL`。
- **严格 Lint（`lint_profile = "strict_wall"`）**：仅用于专项 Lint 清洁题，并在题面显式声明。
- **Yosys 0-Latch 门禁**：综合后锁存器计数必须为 `0` 且 `check -assert` 零错误；使用 `-defer` 前端时须在题面明示。

---

## 3. 仿真与形式化验证契约

- **仿真引擎**：普通 RTL 题默认采用 Verilator + cocotb 搭配有界响应窗口；显式考察未复位 SRAM / X-Prop / GLS 的题目启用 `iverilog -g2012` 4-State 仿真并在题面声明。
- **形式化防空证（SymbiYosys / EQY）**：组合数据通路 DPV 严禁使用 `assume`；时序控制 FPV 由评分器向 DUT 源码注入强制 `cover` 证人（不限定候选实例名），且子句复杂度在宏展开后统计；LEC 严禁 `!`/`shell` 逃逸或滥用 `cutpoint`/`blackbox`。

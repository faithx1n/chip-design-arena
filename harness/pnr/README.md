# harness/pnr：通用物理实现驱动（ORFS）

基于锁定不可变 SHA256 Digest 的 `openroad/orfs` 镜像，在 `--network none` 断网隔离下为端到端芯片设计提供可复现的综合、布局布线、多角 STA 与 DRC 评测。

```bash
bash harness/pnr/run_pnr.sh \
  --design-dir references/msa2-attention/pnr \
  --rtl <rtl_dir> \
  --out /tmp/pnr_out
```

- **设计解耦**：任务专属 `config.mk` 与 `constraint.sdc` 存放在各自设计目录中，公共驱动不耦合具体芯片。
- **宏白名单安全**：需要 ASAP7 FakeRAM 宏时仅接受声明式 `pnr_macros.json`（由 `macros_gen.py` 校验），严禁提交自定义 `.mk` 文件。
- **核心门禁**：`1_synth`（0 Latch / 可综合）→ `4_cts` & `5_route`（Setup/Hold 收敛）→ `6_final`（0 DRC / 0 未布线网络）。

# 追溯矩阵：msa2-attention

> 作用：证明「规格覆盖了测试检查的一切」与「每条规格要求都有测试」（方法学 §3.2）。
> 左→右为「规格条款 → 验收检查」，右→左为「检查项 → 规格依据」。

| 规格条款 | 检查项 | 门禁 | 实现位置 |
|---|---|---|---|
| §2 数学与架构规格：$H_q=128$、$d_h=256$、$d_R=64$、$d_v=192$、缩放 `1/16`、$B_k=16$、预旋转 `K=KV[0:255], V=KV[64:255]` | 形状断言、缩放因子与预旋转切片公式检验 | G1 | `ref/msa2_oracle.py`、`ref/test_oracle.py`、`sim/vip_msa2.py` |
| §3.1 平台 FakeRAM 宏白名单与防作弊边界 | 禁止重定义平台宏或提供 raw `pnr_macros.mk`，声明式校验 `pnr_macros.json` | G1 / G2 | `harness/sim/check_rtl_policy.py`、`harness/pnr/macros_gen.py` |
| §4 数据布局与字节序：Q 512 拍、KV 64 拍/页、O 768 拍（BF16），小端 | 向量打包、拍数断言（O 必须恰好 `H_Q * 6` 拍）与小端解码 | G1 | `ref/gen_vectors.py`、`sim/vip_msa2.py` |
| §4.1 OCP FP8 E4M3FN 编解码与 NaN 安全归零；BF16 RNE 舍入与零 NaN/Inf | FP8 编解码往返、FP8 `0x7F/0xFF` 注入归零测试、BF16 `exp != 0xFF` 断言、`gain_err <= 5e-4` | G1 / G1b | `ref/msa2_oracle.py`、`ref/test_oracle.py`、`sim/vip_msa2.py`（`MSA2_TEST_FP8_NAN=1`） |
| §5.1 模块名 `msa2_attention` 与参数 `H_Q` | 故障注入设计直接替换 DUT 与参数化小头数测试 | G1b | 私有仓 `mutants/`、`harness/sim/run_sim.sh` |
| §5.2 时钟与异步复位：复位期间 `m_o_tvalid==0`；释放后 16 拍内可接收首笔查询；中途复位可恢复 | 复位期间逐拍采样、16 拍就绪断言、中途复位探测 | G1 / G1b | `sim/vip_msa2.py`（`_reset_and_check_ready` / `_run_mid_reset_probe`） |
| §5.3 AXI4-Stream 协议：`s_kv_tuser` 仅末页末拍置 1、`m_o_tlast` 晚于 KV 末拍、反压锁存不变、无复位背靠背 | 反压期间 `m_o_tvalid/tdata/tlast` 稳定断言、`cycle['end'] > cycle['kv_end']`、背靠背双查询 | G1 / G1b | `sim/vip_msa2.py`（`MSA2_STRESS_BP=1`, `MSA2_B2B=1`） |
| §1.2 有界响应窗口 $W(N_{\text{page}}) = 20{,}000 N_{\text{page}} + 20{,}000$ | 非反压模式下强制断言 `resp_cycles <= W` | G1 | `sim/vip_msa2.py` |
| §6 物理签核与 PPA 基线（`CLK_PS=2000` / 500 MHz，0 latch、Setup/Hold >= 0、0 DRC） | Yosys latch/`synth_check`、Post-RCX STA、DRT 0 DRC、层次化/扁平面积功耗归集 | G2–G4 | `pnr/config.mk`、`pnr/constraint.sdc`、`harness/metrics/collect.py` |

## 已知缺口

无（所有门禁阈值、响应窗口、误差预算与 PPA 标定基线均已基于全尺寸签核参考实现锁定）。

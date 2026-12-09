"""MSA2 主分支注意力核参考 VIP（预旋转 OCP FP8 E4M3FN KV + BF16 输出）。

按 references/msa2-attention/spec/task.md §5 驱动 1,548-pin 顶层接口，支持：
- 三联数值误差门禁：逐元素 |hw - ref| <= atol + rtol * |ref|、gain_err <= 5e-4、0 BF16 NaN/Inf
- 严格 AXI4-Stream 协议与反压锁存稳定性审计
- 有界响应窗口 W(N_pages) = 20000 * N_pages + 20000 检查
- 无复位背靠背双查询、随机气泡/反压压力、中途异步复位恢复、FP8 NaN 安全归零探测

环境变量：
    MSA2_VECTOR           向量 .npz 路径（必填）
    MSA2_VECTOR_2         可选第二笔向量 .npz 路径（或 MSA2_B2B=1 时自动生成第二笔背靠背查询）
    MSA2_B2B              设为 1 时，不复位连续跑背靠背双查询
    MSA2_STRESS_BP        设为 1 时，开启随机输入气泡与输出反压（此时不检查 W）
    MSA2_STRESS_SEED      压力模式随机种子（默认 1001）
    MSA2_TEST_MID_RST     设为 1 时，先发半截事务再拉低异步复位 rst_n
    MSA2_TEST_FP8_NAN     设为 1 时，在 Q/KV 注入 FP8 0x7F/0xFF NaN 码检验安全归零
    MSA2_H_Q              可选参数化查询头数（默认取向量 q_bits.shape[0]）
    MSA2_BUDGET_ABS       逐元素绝对误差预算 atol（默认 5e-4）
    MSA2_BUDGET_REL       逐元素相对误差预算 rtol（默认 1e-2）
    MSA2_BUDGET_GAIN_ERR  系统性增益误差预算（默认 5e-4；设 <=0 关闭）
    MSA2_WINDOW_W         显式覆盖响应窗口上限；默认 <0 时按 20000*N_pages+20000 计算，=0 关闭
    MSA2_WATCHDOG         防死锁看门狗周期上限（默认 10000000）
"""

import os

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

from msa2_oracle import bf16_bits_to_float, msa2_attention

BUS_BYTES = 64
D_HEAD = 256
D_VAL = 192
BLOCK_TOKENS = 16
WATCHDOG = int(os.environ.get("MSA2_WATCHDOG", "10000000"))


def _beats(payload: bytes):
    return [payload[i:i + BUS_BYTES] for i in range(0, len(payload), BUS_BYTES)]


def _sig_int(sig, name: str) -> int:
    val = sig.value
    if not val.is_resolvable:
        raise AssertionError(f"协议/X态违例: 信号 {name} 出现 X/Z ({val})")
    return int(val)


async def _reset_and_check_ready(dut):
    dut.rst_n.value = 0
    dut.s_q_tvalid.value = 0
    dut.s_q_tlast.value = 0
    dut.s_q_tdata.value = 0
    dut.s_kv_tvalid.value = 0
    dut.s_kv_tlast.value = 0
    dut.s_kv_tuser.value = 0
    dut.s_kv_tdata.value = 0
    dut.m_o_tready.value = 0
    for _ in range(5):
        await RisingEdge(dut.clk)
        assert _sig_int(dut.m_o_tvalid, "m_o_tvalid") == 0, "复位期间 m_o_tvalid 必须为 0"
    dut.rst_n.value = 1
    ready_at = None
    for i in range(16):
        await RisingEdge(dut.clk)
        if _sig_int(dut.s_q_tready, "s_q_tready") == 1:
            ready_at = i + 1
            break
    assert ready_at is not None, "复位释放后 16 周期内必须能接受第一笔查询"
    return ready_at


async def _send(
    dut,
    tdata,
    tvalid,
    tready,
    tlast,
    payload: bytes,
    tuser=None,
    tuser_last_beat: bool = False,
    stress_rng=None,
    cycle=None,
    record_first_beat_key=None,
):
    beats = _beats(payload)
    for i, beat in enumerate(beats):
        if stress_rng is not None and stress_rng.random() < 0.25:
            tvalid.value = 0
            tlast.value = 0
            if tuser is not None:
                tuser.value = 0
            for _ in range(int(stress_rng.integers(1, 4))):
                await RisingEdge(dut.clk)
        is_last = i == len(beats) - 1
        tdata.value = int.from_bytes(beat, "little")
        tvalid.value = 1
        tlast.value = 1 if is_last else 0
        if tuser is not None:
            tuser.value = 1 if (tuser_last_beat and is_last) else 0
        while True:
            await RisingEdge(dut.clk)
            if _sig_int(tready, "tready") == 1:
                if i == 0 and cycle is not None and record_first_beat_key is not None:
                    cycle[record_first_beat_key] = cycle["n"]
                break
    tvalid.value = 0
    tlast.value = 0
    if tuser is not None:
        tuser.value = 0


async def _recv_o(dut, cycle, stress_rng=None, tag: str = "q1") -> bytes:
    out = bytearray()
    got_last = False
    held_valid = False
    held_tdata = None
    held_tlast = None

    while not got_last:
        ready = 1
        if stress_rng is not None and stress_rng.random() < 0.35:
            ready = 0
        dut.m_o_tready.value = ready
        await RisingEdge(dut.clk)

        if cycle["start"] is not None and cycle["n"] - cycle["start"] > WATCHDOG:
            raise AssertionError(f"[{tag}] 看门狗超时：O 的 tlast 一直没来（协议或实现有问题）")

        tv = _sig_int(dut.m_o_tvalid, "m_o_tvalid")
        if held_valid:
            assert tv == 1, f"[{tag}] AXI4-Stream 协议违例：反压期间 m_o_tvalid 被撤销（1 -> 0）"
            cur_tdata = _sig_int(dut.m_o_tdata, "m_o_tdata")
            cur_tlast = _sig_int(dut.m_o_tlast, "m_o_tlast")
            assert cur_tdata == held_tdata, f"[{tag}] AXI4-Stream 协议违例：反压期间 m_o_tdata 发生跳变"
            assert cur_tlast == held_tlast, (
                f"[{tag}] AXI4-Stream 协议违例：反压期间 m_o_tlast 发生跳变 ({held_tlast} -> {cur_tlast})"
            )

        if tv == 1:
            cur_tdata = _sig_int(dut.m_o_tdata, "m_o_tdata")
            cur_tlast = _sig_int(dut.m_o_tlast, "m_o_tlast")
            if ready == 1:
                held_valid = False
                held_tdata = None
                held_tlast = None
                out += cur_tdata.to_bytes(BUS_BYTES, "little")
                if cur_tlast == 1:
                    got_last = True
                    cycle["end"] = cycle["n"]
            else:
                held_valid = True
                held_tdata = cur_tdata
                held_tlast = cur_tlast
        else:
            held_valid = False
            held_tdata = None
            held_tlast = None

    dut.m_o_tready.value = 0
    return bytes(out)


async def _run_mid_reset_probe(dut, q_bits):
    """发送前 8 拍 Q（不拉 tlast）后在中途拉低异步复位，检验状态清零与恢复。"""
    q_beats = _beats(q_bits.tobytes())
    for beat in q_beats[: min(8, len(q_beats))]:
        dut.s_q_tdata.value = int.from_bytes(beat, "little")
        dut.s_q_tvalid.value = 1
        dut.s_q_tlast.value = 0
        while True:
            await RisingEdge(dut.clk)
            if _sig_int(dut.s_q_tready, "s_q_tready") == 1:
                break
    dut.s_q_tvalid.value = 0
    await _reset_and_check_ready(dut)


async def _run_single_query(
    dut,
    q_bits,
    kv_bits,
    o_ref,
    cycle,
    budget_abs: float,
    budget_rel: float,
    budget_gain: float,
    window_w: int,
    stress_bp: bool = False,
    stress_seed: int = 1001,
    tag: str = "q1",
):
    h_q = q_bits.shape[0]
    o_beats = h_q * D_VAL * 2 // BUS_BYTES
    n_pages = kv_bits.shape[0]
    eff_w = (20000 * n_pages + 20000) if window_w < 0 else window_w
    send_rng = np.random.default_rng(stress_seed) if stress_bp else None
    recv_rng = np.random.default_rng(stress_seed + 1001) if stress_bp else None

    cycle["start"] = None
    cycle["kv_end"] = None
    cycle["end"] = None

    o_task = cocotb.start_soon(_recv_o(dut, cycle, stress_rng=recv_rng, tag=tag))

    await _send(
        dut,
        dut.s_q_tdata,
        dut.s_q_tvalid,
        dut.s_q_tready,
        dut.s_q_tlast,
        q_bits.tobytes(),
        stress_rng=send_rng,
        cycle=cycle,
        record_first_beat_key="start",
    )

    for n in range(n_pages):
        await _send(
            dut,
            dut.s_kv_tdata,
            dut.s_kv_tvalid,
            dut.s_kv_tready,
            dut.s_kv_tlast,
            kv_bits[n].tobytes(),
            tuser=dut.s_kv_tuser,
            tuser_last_beat=(n == n_pages - 1),
            stress_rng=send_rng,
        )
    cycle["kv_end"] = cycle["n"]

    o_bytes = await o_task
    resp_cycles = cycle["end"] - cycle["start"]
    dut._log.info("[%s] 响应周期数 %d (W=%d)", tag, resp_cycles, eff_w)
    assert cycle["end"] > cycle["kv_end"], (
        f"[{tag}] 协议违例：O 的 tlast（周期 {cycle['end']}）未晚于最后一页末拍（周期 {cycle['kv_end']}）"
    )
    if eff_w > 0 and not stress_bp:
        assert resp_cycles <= eff_w, f"[{tag}] 超响应窗口：实测 {resp_cycles} 周期 > W={eff_w}"

    if len(o_bytes) != o_beats * BUS_BYTES:
        raise AssertionError(
            f"[{tag}] O 拍数不对：期望 {o_beats} 拍，实得 {len(o_bytes) // BUS_BYTES}"
        )

    bf16_bits = np.frombuffer(o_bytes, dtype=np.uint16).reshape(h_q, D_VAL)
    bad_exp = ((bf16_bits >> np.uint16(7)) & np.uint16(0xFF)) == np.uint16(0xFF)
    assert not np.any(bad_exp), f"[{tag}] 输出包含 {int(np.sum(bad_exp))} 个 BF16 NaN/Inf (exp==0xFF)"

    o = bf16_bits_to_float(bf16_bits)
    assert np.all(np.isfinite(o)), f"[{tag}] 输出包含非有限值"

    abs_err = np.abs(o - o_ref)
    tol = budget_abs + budget_rel * np.abs(o_ref)
    exceed = abs_err > tol
    max_abs = float(np.max(abs_err))
    ref_norm = float(np.linalg.norm(o_ref))
    rel_l2 = float(np.linalg.norm(o - o_ref) / ref_norm) if ref_norm > 1e-12 else max_abs
    rmse = float(np.sqrt(np.mean((o - o_ref) ** 2)))
    if ref_norm > 1e-6:
        gain = float(np.sum(o * o_ref) / np.sum(o_ref * o_ref))
        gain_err = abs(gain - 1.0)
    else:
        gain_err = 0.0
    dut._log.info(
        "[%s] max_abs=%.6g rel_l2=%.6g rmse=%.6g gain_err=%.6g exceed=%d atol=%.6g rtol=%.6g",
        tag,
        max_abs,
        rel_l2,
        rmse,
        gain_err,
        int(np.sum(exceed)),
        budget_abs,
        budget_rel,
    )

    assert not np.any(exceed), (
        f"[{tag}] 逐元素误差超预算：{int(np.sum(exceed))}/{o.size} 个元素超限"
        f"（max_abs={max_abs:.6g}, atol={budget_abs:.6g}, rtol={budget_rel:.6g}）"
    )
    if budget_gain > 0.0 and ref_norm > 1e-6:
        assert gain_err <= budget_gain, (
            f"[{tag}] 系统性增益偏移超预算：gain_err={gain_err:.6g} > {budget_gain:.6g}"
        )


@cocotb.test()
async def test_msa2_attention(dut):
    vec = np.load(os.environ["MSA2_VECTOR"])
    budget_abs = float(os.environ.get("MSA2_BUDGET_ABS", "5e-4"))
    budget_rel = float(os.environ.get("MSA2_BUDGET_REL", "1e-2"))
    budget_gain = float(os.environ.get("MSA2_BUDGET_GAIN_ERR", "5e-4"))
    window_w = int(os.environ.get("MSA2_WINDOW_W", "-1"))
    stress_bp = os.environ.get("MSA2_STRESS_BP", "0") == "1"
    stress_seed = int(os.environ.get("MSA2_STRESS_SEED", "1001"))
    do_b2b = os.environ.get("MSA2_B2B", "0") == "1" or bool(os.environ.get("MSA2_VECTOR_2"))
    do_mid_rst = os.environ.get("MSA2_TEST_MID_RST", "0") == "1"
    test_fp8_nan = os.environ.get("MSA2_TEST_FP8_NAN", "0") == "1"

    q_bits = vec["q_bits"].copy()
    kv_bits = vec["kv_bits"].copy()
    h_q_env = int(os.environ.get("MSA2_H_Q", "0"))
    if h_q_env > 0 and h_q_env != q_bits.shape[0]:
        q_bits = q_bits[:h_q_env].copy()
        recompute = True
    else:
        recompute = False

    if test_fp8_nan:
        q_bits[::16, 0] = np.uint8(0x7F)
        q_bits[1::16, 128] = np.uint8(0xFF)
        kv_bits[0, ::4, 64] = np.uint8(0x7F)
        kv_bits[-1, 1::4, 192] = np.uint8(0xFF)
        recompute = True

    if recompute:
        o_ref = msa2_attention(q_bits, kv_bits)
    else:
        o_ref = vec["o_ref"] if "o_ref" in vec else vec["o_fp64"]

    cycle = {"n": 0, "start": None, "kv_end": None, "end": None}

    async def _count():
        while True:
            await RisingEdge(dut.clk)
            cycle["n"] += 1

    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    cocotb.start_soon(_count())

    await _reset_and_check_ready(dut)

    if do_mid_rst:
        await _run_mid_reset_probe(dut, q_bits)

    await _run_single_query(
        dut,
        q_bits,
        kv_bits,
        o_ref,
        cycle,
        budget_abs,
        budget_rel,
        budget_gain,
        window_w,
        stress_bp=stress_bp,
        stress_seed=stress_seed,
        tag="q1",
    )

    if do_b2b:
        vec2_path = os.environ.get("MSA2_VECTOR_2")
        if vec2_path:
            vec2 = np.load(vec2_path)
            q2, kv2 = vec2["q_bits"].copy(), vec2["kv_bits"].copy()
            if h_q_env > 0 and h_q_env != q2.shape[0]:
                q2 = q2[:h_q_env].copy()
                o2 = msa2_attention(q2, kv2)
            else:
                o2 = vec2["o_ref"] if "o_ref" in vec2 else vec2["o_fp64"]
        else:
            # 翻转符号位生成完全不同分布的第二笔短查询（不复位直接发，检验状态零残留）
            q2 = q_bits ^ np.uint8(0x80)
            n2 = min(2, kv_bits.shape[0])
            kv2 = kv_bits[:n2].copy()
            kv2[:, :, 64:] ^= np.uint8(0x80)
            o2 = msa2_attention(q2, kv2)
        await _run_single_query(
            dut,
            q2,
            kv2,
            o2,
            cycle,
            budget_abs,
            budget_rel,
            budget_gain,
            window_w,
            stress_bp=stress_bp,
            stress_seed=stress_seed + 77,
            tag="q2_b2b",
        )

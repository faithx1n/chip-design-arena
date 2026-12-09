"""黑盒 AXI4-Stream 协议监视器与可配置反压/气泡驱动器（纯顶层端口观测，零白盒信号依赖）。"""

from __future__ import annotations

from typing import Any


def _sig_int(sig: Any, name: str) -> int:
    v = sig.value
    if hasattr(v, 'is_resolvable') and not v.is_resolvable:
        raise AssertionError(f'端口 {name} 检测到 X/Z 不定态: {v}')
    return int(v)


class AxiStreamMonitor:
    """通用黑盒 AXI4-Stream 常驻协议监视器。

    每拍检查：
      1. 复位期（rst_n == 0）输出 `tvalid == 0`，可选检查输入 `tready == 0`；
      2. 反压期（tvalid == 1 且 tready == 0）`tvalid` 不得撤回，且 `tdata` / `tlast` / `tuser` 逐比特冻结；
      3. 统计总拍数、握手次数与帧数（`tlast` 计数），无任何内部信号依赖。
    """

    def __init__(
        self,
        clk: Any,
        rst_n: Any,
        *,
        tvalid: Any,
        tready: Any,
        tdata: Any,
        tlast: Any | None = None,
        tuser: Any | None = None,
        input_treadys: list[tuple[str, Any]] | None = None,
        name: str = 'axis',
        check_reset_tready_after_cycles: int = 2,
    ) -> None:
        self.clk = clk
        self.rst_n = rst_n
        self.tvalid = tvalid
        self.tready = tready
        self.tdata = tdata
        self.tlast = tlast
        self.tuser = tuser
        self.input_treadys = list(input_treadys or [])
        self.name = name
        self.check_reset_tready_after_cycles = check_reset_tready_after_cycles

        self.cycles = 0
        self.beats = 0
        self.frames = 0
        self.stall_cycles = 0
        self.error: Exception | None = None
        self._task: Any = None

    def start(self) -> None:
        import cocotb

        if self._task is None:
            self._task = cocotb.start_soon(self._run())

    def stop(self) -> None:
        if self._task is not None:
            self._task.kill()
            self._task = None

    def check_health(self) -> None:
        if self.error is not None:
            err = self.error
            self.error = None
            raise err

    async def _run(self) -> None:
        from cocotb.triggers import RisingEdge

        held_valid = False
        held_data = None
        held_last = None
        held_user = None
        rst_seen = 0

        while True:
            await RisingEdge(self.clk)
            self.cycles += 1
            try:
                rn = _sig_int(self.rst_n, f'{self.name}.rst_n')
                tv = _sig_int(self.tvalid, f'{self.name}.tvalid')
                if rn == 0:
                    rst_seen += 1
                    held_valid = False
                    held_data = held_last = held_user = None
                    assert tv == 0, f'[{self.name}] 复位期 tvalid 必须为 0 (cyc={self.cycles})'
                    if rst_seen >= self.check_reset_tready_after_cycles:
                        for pname, psig in self.input_treadys:
                            assert _sig_int(psig, pname) == 0, (
                                f'[{self.name}] 复位期 {pname} 必须为 0 (cyc={self.cycles})'
                            )
                    continue

                rst_seen = 0
                tr = _sig_int(self.tready, f'{self.name}.tready')
                td = _sig_int(self.tdata, f'{self.name}.tdata')
                tl = _sig_int(self.tlast, f'{self.name}.tlast') if self.tlast is not None else None
                tu = _sig_int(self.tuser, f'{self.name}.tuser') if self.tuser is not None else None

                if held_valid:
                    assert tv == 1, f'[{self.name}] AXI4-Stream 违例: 反压期 tvalid 撤回 (cyc={self.cycles})'
                    assert td == held_data, f'[{self.name}] AXI4-Stream 违例: 反压期 tdata 改变 (cyc={self.cycles})'
                    if self.tlast is not None:
                        assert tl == held_last, f'[{self.name}] AXI4-Stream 违例: 反压期 tlast 改变 (cyc={self.cycles})'
                    if self.tuser is not None:
                        assert tu == held_user, f'[{self.name}] AXI4-Stream 违例: 反压期 tuser 改变 (cyc={self.cycles})'

                if tv == 1 and tr == 0:
                    held_valid = True
                    held_data = td
                    held_last = tl
                    held_user = tu
                    self.stall_cycles += 1
                else:
                    if tv == 1 and tr == 1:
                        self.beats += 1
                        if tl == 1:
                            self.frames += 1
                    held_valid = False
                    held_data = held_last = held_user = None
            except Exception as exc:
                self.error = exc
                raise


async def drive_axis_beats(
    clk: Any,
    *,
    tdata: Any,
    tvalid: Any,
    tready: Any,
    beats: list[int],
    tlast: Any | None = None,
    tuser: Any | None = None,
    tuser_values: list[int] | None = None,
    bubble_mode: str = 'none',
    rng: Any = None,
    watchdog_cycles: int = 50000,
) -> int:
    """通用黑盒 AXI4-Stream 发送驱动器（支持 none / boundary_stall / random 气泡注入）。"""
    from cocotb.triggers import RisingEdge

    n = len(beats)
    boundary_pts = {0, max(1, n // 2), max(1, n - 1)}
    total_cyc = 0

    for i, word in enumerate(beats):
        bubbles = 0
        if bubble_mode == 'boundary_stall' and i in boundary_pts:
            bubbles = 2
        elif bubble_mode == 'random' and rng is not None and float(rng.random()) < 0.25:
            bubbles = int(rng.integers(1, 4)) if hasattr(rng, 'integers') else rng.randint(1, 3)

        if bubbles > 0:
            tvalid.value = 0
            if tlast is not None:
                tlast.value = 0
            if tuser is not None:
                tuser.value = 0
            for _ in range(bubbles):
                await RisingEdge(clk)
                total_cyc += 1

        tdata.value = int(word)
        tvalid.value = 1
        if tlast is not None:
            tlast.value = 1 if (i == n - 1) else 0
        if tuser is not None:
            tuser.value = int(tuser_values[i]) if tuser_values is not None else 0

        waited = 0
        while True:
            await RisingEdge(clk)
            total_cyc += 1
            waited += 1
            if _sig_int(tready, 'tready') == 1:
                break
            if waited > watchdog_cycles:
                raise AssertionError(f'AXI-Stream 驱动超时: beat {i}/{n} 等待 tready 超过 {watchdog_cycles} 拍')

    tvalid.value = 0
    if tlast is not None:
        tlast.value = 0
    if tuser is not None:
        tuser.value = 0
    return total_cyc


async def collect_axis_frame(
    clk: Any,
    *,
    tdata: Any,
    tvalid: Any,
    tready: Any,
    tlast: Any | None = None,
    expected_beats: int | None = None,
    bp_mode: str = 'none',
    rng: Any = None,
    watchdog_cycles: int = 50000,
) -> list[int]:
    """通用黑盒 AXI4-Stream 接收驱动器（支持 none / tlast_stall / burst_stall / random 反压模式）。"""
    from cocotb.triggers import RisingEdge

    out: list[int] = []
    stall_rem = 0
    stalled_here = False
    cyc = 0

    while True:
        beat_idx = len(out)
        if stall_rem > 0:
            ready = 0
            stall_rem -= 1
        elif bp_mode == 'tlast_stall' and expected_beats is not None and beat_idx == expected_beats - 1 and not stalled_here:
            ready = 0
            stall_rem = 6
            stalled_here = True
        elif bp_mode == 'burst_stall' and beat_idx in (0, 3, (expected_beats or 8) // 2) and not stalled_here:
            ready = 0
            stall_rem = 8
            stalled_here = True
        elif bp_mode == 'random' and rng is not None and float(rng.random()) < 0.35:
            ready = 0
        else:
            ready = 1

        tready.value = ready
        await RisingEdge(clk)
        cyc += 1
        if cyc > watchdog_cycles:
            raise AssertionError(f'AXI-Stream 接收超时（>{watchdog_cycles} 拍，已收 {len(out)} 拍）')

        if _sig_int(tvalid, 'tvalid') == 1 and ready == 1:
            out.append(_sig_int(tdata, 'tdata'))
            stalled_here = False
            got_last = (_sig_int(tlast, 'tlast') == 1) if tlast is not None else False
            if tlast is not None and got_last:
                break
            if tlast is None and expected_beats is not None and len(out) >= expected_beats:
                break

    tready.value = 0
    if expected_beats is not None:
        assert len(out) == expected_beats, f'帧拍数违例: expected={expected_beats}, got={len(out)}'
    return out

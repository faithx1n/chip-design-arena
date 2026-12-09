"""cocotb 冒烟测试：复位后计数器每拍 +1。

要点：RisingEdge 之后立刻读寄存器拿到的是非阻塞赋值生效前的旧值，
要用 ReadOnly() 进入只读阶段（NBA 已生效）再读。
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge


@cocotb.test()
async def test_counter_increments(dut):
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())

    # 复位三拍，计数器应停在 0
    dut.rst.value = 1
    for _ in range(3):
        await RisingEdge(dut.clk)
    await ReadOnly()
    assert int(dut.count.value) == 0, f"复位后应为 0，实际 {int(dut.count.value)}"

    # 释放复位，再走一拍让释放沿过去
    await RisingEdge(dut.clk)
    dut.rst.value = 0
    await RisingEdge(dut.clk)
    await ReadOnly()
    prev = int(dut.count.value)

    # 之后每拍 +1
    for i in range(1, 6):
        await RisingEdge(dut.clk)
        await ReadOnly()
        got = int(dut.count.value)
        assert got == prev + 1, f"第 {i} 拍应 +1：期望 {prev + 1}，实际 {got}"
        prev = got

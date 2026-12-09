"""Starter weak random testbench (passes clean RTL, but misses s_new=9..11, ds<0, and FP8 NaN!)."""

import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge


@cocotb.test()
async def test_basic_random(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit='ns').start())
    dut.rst_n.value = 0
    dut.valid_in.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    rng = random.Random(42)
    # Weak random stimulus: l_old stays small (<= 64), s_old=0 so ds>=0, normal FP8 only
    for i in range(20):
        dut.valid_in.value = 1
        dut.first_page.value = 1 if i == 0 else 0
        dut.m_page.value = rng.randint(100, 500)
        dut.m_old.value = rng.randint(100, 500)
        dut.l_old_q8.value = rng.randint(256, 64 * 256)
        dut.l_loc_q8.value = rng.randint(256, 15 * 256)
        dut.gamma_q8.value = rng.randint(128, 256)
        dut.s_old.value = 0
        dut.o_old.value = rng.randint(-10000, 10000)
        dut.v_new.value = rng.randint(-10000, 10000)
        dut.fp8_sample.value = rng.randint(0x08, 0x70)
        await RisingEdge(dut.clk)
    dut.valid_in.value = 0
    await RisingEdge(dut.clk)

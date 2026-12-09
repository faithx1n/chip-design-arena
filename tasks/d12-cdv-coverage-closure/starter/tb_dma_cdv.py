"""Starter skeletal cocotb testbench for stream_arb_dma (D12).

Only exercises a trivial single-channel transfer; extend this black-box CDV
testbench to close the full VPlan within the <= 3000 clock-cycle budget.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge


@cocotb.test()
async def test_basic_ch0_smoke(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit='ns').start())
    dut.rst_n.value = 0
    dut.soft_rst.value = 0
    dut.cfg_rr_mode.value = 0
    dut.cfg_burst_len.value = 3
    dut.abort_req.value = 0
    dut.s0_tvalid.value = 0
    dut.s0_tdata.value = 0
    dut.s0_tlast.value = 0
    dut.s1_tvalid.value = 0
    dut.s1_tdata.value = 0
    dut.s1_tlast.value = 0
    dut.m_tready.value = 1

    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    dut.s0_tvalid.value = 1
    dut.s0_tdata.value = 0x1234
    dut.s0_tlast.value = 1
    await RisingEdge(dut.clk)
    while int(dut.s0_tready.value) == 0:
        await RisingEdge(dut.clk)
    dut.s0_tvalid.value = 0
    dut.s0_tlast.value = 0

    for _ in range(4):
        await RisingEdge(dut.clk)
        if int(dut.m_tvalid.value) == 1:
            assert int(dut.m_tdata.value) == 0x1234
            assert int(dut.m_tlast.value) == 1
            assert int(dut.m_tid.value) == 0
            return
    raise AssertionError('No output beat observed on m_tvalid')

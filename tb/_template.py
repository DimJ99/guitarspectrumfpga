"""Template for a block testbench. Copy to tb/test_<block>.py and fill in.

Pattern:
  1. cocotb coroutines (decorated with @cocotb.test, NOT named test_*) drive the
     DUT and compare against the Python model, bit for bit.
  2. A pytest function named test_* calls tools.runner.run(), which builds the
     RTL and runs those coroutines in the simulator.

Run with:  make test T=<block>      (or WAVES=1, SIM=icarus, SEED=..., TESTCASE=...)
"""

import cocotb
import pytest  # noqa: F401  (for @pytest.mark.parametrize)

from tools.bitexact import assert_bit_exact
from tools.runner import run
from tools.stream import StreamSink, StreamSource, clock_reset

TOPLEVEL = "my_block"  # SystemVerilog module name


@cocotb.test()
async def basic(dut):
    await clock_reset(dut)  # 250 MHz clock on dut.clk, active-low reset on dut.nrst

    stimulus = []  # integer inputs, e.g. from your model in model/
    expected = []  # what your model says the block should output

    src = StreamSource(dut.clk, dut.s_valid, dut.s_data, ready=dut.s_ready)
    snk = StreamSink(dut.clk, dut.m_valid, dut.m_data, ready=dut.m_ready).start()
    await src.send(stimulus)
    got = await snk.wait_for(len(expected))
    assert_bit_exact(got, expected, name=TOPLEVEL)


@cocotb.test()
async def backpressure(dut):
    """Same thing with random input bubbles and output stalls."""
    await clock_reset(dut)
    src = StreamSource(dut.clk, dut.s_valid, dut.s_data, ready=dut.s_ready, idle_prob=0.3)
    snk = StreamSink(dut.clk, dut.m_valid, dut.m_data, ready=dut.m_ready, stall_prob=0.3).start()
    ...


# pytest entry point. Parametrize to test several SV parameter sets, e.g.
# @pytest.mark.parametrize("n", [8, 16, 1024, 4096])
# def test_my_block(n):
#     run(TOPLEVEL, __name__, parameters={"N": n})
def test_my_block():
    run(TOPLEVEL, __name__)

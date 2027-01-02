"""power.sv against power_f from the fixed-point model.

Every test is the same four steps:
    1. make a list of (re, im) inputs
    2. ask the Python model what the outputs should be
    3. play the inputs into the hardware and write down what comes out
    4. compare the two lists
"""

import random

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

import model.fixed as mf
from tools.runner import run

W = 24                                       # bits in re, and in im
LO, HI = -(1 << (W - 1)), (1 << (W - 1)) - 1  # smallest and largest 24-bit values


def golden(samples):
    """Step 2. The right answers. No math in here, the model does it all."""
    x = np.array(samples, dtype=np.int64).reshape(1, -1, 2)   # the shape power_f wants
    return [int(y) for y in mf.power_f(x)[0]]


def pack(re, im):
    """x is one 48-bit port, {re, im}: re in the top half, im in the bottom half.

    The mask turns a negative Python int into its 24-bit two's complement pattern.
    """
    mask = (1 << W) - 1
    return ((re & mask) << W) | (im & mask)


async def monitor(dut, got):
    """Runs in the background. Every clock, if valido is high, save y."""
    while True:
        await RisingEdge(dut.clk)
        await ReadOnly()                     # wait for the outputs to settle first
        if dut.valido.value == 1:
            got.append(dut.y.value.to_signed())


async def check(dut, samples, gap_chance=0.0):
    """Steps 2 to 4. gap_chance is how often to leave an idle clock between inputs."""
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())

    # reset
    dut.nrst.value = 0
    dut.valid.value = 0
    dut.x.value = 0
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    dut.nrst.value = 1

    # start listening before sending anything
    got = []
    cocotb.start_soon(monitor(dut, got))

    # Inputs change on the falling edge, halfway between the rising edges the
    # hardware looks at, so there is never any doubt about which value it saw.
    for re, im in samples:
        while random.random() < gap_chance:
            dut.valid.value = 0
            dut.x.value = pack(random.randint(LO, HI), 0)   # junk it must ignore
            await FallingEdge(dut.clk)
        dut.valid.value = 1
        dut.x.value = pack(re, im)
        await FallingEdge(dut.clk)
    dut.valid.value = 0
    await ClockCycles(dut.clk, 20)           # let the last ones come out

    # compare: first how many, then each one
    want = golden(samples)
    assert len(got) == len(want), f"got {len(got)} outputs, want {len(want)}"
    for k, (g, w) in enumerate(zip(got, want, strict=True)):
        assert g == w, f"output {k}, input {samples[k]}: got {g}, want {w}"


@cocotb.test()
async def edge_cases(dut):
    """Every pair of awkward values: the limits, zero, and exact rounding ties.

    32*32 = 1024 is exactly half of an output step (2**11), so 32 and 96 are ties.
    LO with LO is the largest result possible, and it has to saturate.
    """
    values = [LO, LO + 1, -96, -32, -1, 0, 1, 32, 96, HI - 1, HI]
    await check(dut, [(re, im) for re in values for im in values])


@cocotb.test()
async def back_to_back(dut):
    """A new input on every clock, no gaps."""
    await check(dut, [(random.randint(LO, HI), random.randint(LO, HI)) for _ in range(2000)])


@cocotb.test()
async def small_values_with_gaps(dut):
    """Quiet bins, where rounding matters most, with idle clocks in between."""
    await check(dut, [(random.randint(-300, 300), random.randint(-300, 300))
                      for _ in range(2000)], gap_chance=0.3)


def test_power():
    """What pytest runs: build power.sv, then run the cocotb tests above on it."""
    run("power", __name__)

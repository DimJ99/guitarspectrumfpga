import random

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

import model.chord as cp
from tools.runner import run

SAMPLE_RATE = 48_000
E_MAJOR_FREQS = [82.41, 123.47, 164.81, 207.65, 246.94, 329.63]
N_FFT = 1024
DRAIN = 20    # clocks to wait after the last input (the RTL needs 3)

# ---- Copy these from spectrum_pkg ----
FFT_OUT_F = 11
POWER_F = 11

# ---- Set these to match narrow.sv ----
ROUND = True 
SATURATE = True 
Y_SIGNED = True 


def width(dut):
    """Bits in re (and in im). x is {re, im} packed together."""
    return len(dut.x) // 2


def drive(dut, re, im):
    """Pack re into the top half of x and im into the bottom half."""
    w = width(dut)
    mask = (1 << w) - 1
    dut.x.value = ((re & mask) << w) | (im & mask)


def narrow(value, y_bits):
    """Python copy of narrow.sv: drop fraction bits, then fit into y_bits."""
    shift = 2 * FFT_OUT_F - POWER_F
    if shift > 0:
        if ROUND:
            value += 1 << (shift - 1)
        value >>= shift
    else:
        value <<= -shift
    if SATURATE:
        return min(value, (1 << (y_bits - Y_SIGNED)) - 1)
    return value & ((1 << y_bits) - 1)


def golden(samples, y_bits):
    """What the RTL should output: one power value per (re, im) input."""
    return [narrow(re * re + im * im, y_bits) for re, im in samples]


# ---- Testbench ----

async def monitor(dut, got):
    """Save y on every clock where valido is high."""
    while True:
        await RisingEdge(dut.clk)
        await ReadOnly()
        if dut.valido.value == 1:
            got.append(dut.y.value.to_unsigned())    # raw bits; power is never negative


async def check(dut, samples, gap=0):
    """Reset, play the (re, im) pairs, compare every output with golden.

    gap is the number of idle clocks between inputs.
    """
    samples = [(int(re), int(im)) for re, im in samples]
    dut.valid.value = 0
    drive(dut, 0, 0)
    dut.nrst.value = 0
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    dut.nrst.value = 1

    got = []
    task = cocotb.start_soon(monitor(dut, got))
    for re, im in samples:
        await FallingEdge(dut.clk)
        drive(dut, re, im)
        dut.valid.value = 1
        if gap:
            await FallingEdge(dut.clk)
            dut.valid.value = 0
            await ClockCycles(dut.clk, gap)
    await FallingEdge(dut.clk)
    dut.valid.value = 0
    await ClockCycles(dut.clk, DRAIN)
    task.cancel()

    want = golden(samples, len(dut.y))
    assert len(got) == len(want), f"got {len(got)} outputs, want {len(want)}"
    for k, (g, w) in enumerate(zip(got, want)):
        assert g == w, f"output {k}, input {samples[k]}: got {g}, want {w}"


def start(dut):
    """Start the clock and return the smallest and largest input values."""
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    bits = width(dut)
    return -(1 << (bits - 1)), (1 << (bits - 1)) - 1


@cocotb.test()
async def worst_case(dut):
    """lo*lo + lo*lo is the largest output possible."""
    lo, _ = start(dut)
    await check(dut, [(lo, lo)])


@cocotb.test()
async def edge_cases(dut):
    """Every pairing of the awkward values, so signs and zeros are covered."""
    lo, hi = start(dut)
    values = [lo, lo + 1, -1, 0, 1, hi - 1, hi]
    await check(dut, [(re, im) for re in values for im in values])


@cocotb.test()
async def random_samples(dut):
    lo, hi = start(dut)
    samples = [(random.randint(lo, hi), random.randint(lo, hi)) for _ in range(600)]
    await check(dut, samples)           # one input every clock
    await check(dut, samples, gap=3)    # idle clocks between inputs


@cocotb.test()
async def e_chord(dut):
    """A realistic spectrum: FFT of the chord, scaled to fit the input width."""
    _, hi = start(dut)
    raw = cp.generate_chord(E_MAJOR_FREQS, sample_rate=SAMPLE_RATE)
    raw = np.asarray(raw, dtype=float).ravel()[:N_FFT]
    spec = np.fft.fft(raw)
    spec = np.round(spec / np.abs(spec).max() * 0.9 * hi)
    await check(dut, zip(spec.real, spec.imag))


def test_power():
    run("power", __name__, parameters={})
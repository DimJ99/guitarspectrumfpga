import random

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

import model.chord as cp                     
import model.fixed as mf
from tools.runner import run

DOWN = 4
L = 129
SAMPLE_RATE = 48_000
E_MAJOR_FREQS = [82.41, 123.47, 164.81, 207.65, 246.94, 329.63]
GAP = (L + 6) // DOWN + 1    # idle clocks between samples, so each MAC can finish


def golden(samples):
    # The model is centred and the RTL is causal. Delaying the model's input by
    # half a filter lines up every output, including the first few after reset.
    half = L // 2
    delayed = np.concatenate([np.zeros(half, dtype=np.int64), samples])
    return mf.downsample_f(delayed, DOWN, SAMPLE_RATE, L)[: -(-len(samples) // DOWN)]


async def monitor(dut, got):
    while True:
        await RisingEdge(dut.clk)
        await ReadOnly()
        if dut.valido.value == 1:
            got.append(dut.out_data.value.to_signed())


async def check(dut, samples):
    """Reset, play the samples, compare every output with downsample_f."""
    samples = np.asarray(samples, dtype=np.int64)
    dut.nrst.value = 0
    dut.valid.value = 0
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    dut.nrst.value = 1

    got = []
    task = cocotb.start_soon(monitor(dut, got))
    for x in samples:
        await FallingEdge(dut.clk)
        dut.sample_in.value = int(x)
        dut.valid.value = 1
        await FallingEdge(dut.clk)
        dut.valid.value = 0
        await ClockCycles(dut.clk, GAP)
    await ClockCycles(dut.clk, 2 * L)
    task.cancel()

    want = [int(w) for w in golden(samples)]
    assert len(got) == len(want), f"got {len(got)} outputs, want {len(want)}"
    for k, (g, w) in enumerate(zip(got, want)):
        assert g == w, f"output {k}: got {g}, want {w}"


def start(dut):
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    bits = len(dut.sample_in)
    return -(1 << (bits - 1)), (1 << (bits - 1)) - 1
@cocotb.test()
async def worst_case(dut):
    """Every product adds up, so this is the largest output possible."""
    lo, hi = start(dut)
    taps = np.sinc(0.2 * np.arange(-(L // 2), L // 2 + 1))
    await check(dut, np.where(taps >= 0, hi, lo))

@cocotb.test()
async def edge_cases(dut):
    lo, hi = start(dut)
    n = L + 2 * DOWN
    await check(dut, [lo] * n)
    await check(dut, [hi] * n)
    await check(dut, [lo, hi] * (n // 2))
    await check(dut, [hi])                        # a single sample
    for phase in range(DOWN):                     # impulses, hit every coefficient
        x = np.zeros(n, dtype=np.int64)
        x[phase] = lo
        await check(dut, x)


@cocotb.test()
async def random_samples(dut):
    lo, hi = start(dut)
    await check(dut, [random.randint(lo, hi) for _ in range(600)])  # wraps the RAM


@cocotb.test()
async def e_chord(dut):
    _, hi = start(dut)
    raw = cp.generate_chord(E_MAJOR_FREQS, sample_rate=SAMPLE_RATE)
    raw = np.asarray(raw, dtype=float).ravel()[:1024]
    await check(dut, np.round(raw / np.abs(raw).max() * 0.9 * hi))


def test_decimator():
    run("decimator", __name__, parameters={"DOWNSAMPLE": DOWN, "L": L})
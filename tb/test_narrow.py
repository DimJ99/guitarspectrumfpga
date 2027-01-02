import random

import cocotb
import pytest
from cocotb.triggers import Timer

import model.fl_to_fx as cov
from tools.runner import run

CASES = {
    "decimator":       (42, 32, cov.DEC_OUT),    # accumulator width in decimator.sv
    "pfb":             (34, 30, cov.PFB_OUT),
    "fft_early":       (44, 31, cov.Q(24, 15)), 
    "fft_halving":     (44, 28, cov.Q(24, 11)),
    "fft_add":         (25, 15, cov.Q(24, 15)),
    "fft_add_halving": (25, 15, cov.Q(24, 14)),
    "power":           (49, 22, cov.POWER),
}


@cocotb.test()
async def random_values(dut):
    frac_in = int(dut.FRAC_I.value)
    q = cov.Q(len(dut.y), int(dut.FRAC_F.value))
    shift = frac_in - q.frac
    bits_in = len(dut.x)
    lo, hi = -(1 << (bits_in - 1)), (1 << (bits_in - 1)) - 1

    values = [lo, hi, 0, 1, -1]
    half = (1 << shift) >> 1
    for limit in (-(1 << (q.bits - 1)), (1 << (q.bits - 1)) - 1):   # where saturation starts
        for k in range(limit - 2, limit + 3):
            values += [v for v in ((k << shift) + half + d for d in (-1, 0, 1)) if lo <= v <= hi]
    for _ in range(5000):
        size = random.randint(1, bits_in - 1)                  # mix of small and large
        x = random.randint(-(1 << size), (1 << size) - 1)
        values.append(x)
        if shift > 0:                                          # force an exact tie
            tie = (x >> shift << shift) + (1 << (shift - 1))
            values.append(max(lo, min(hi, tie)))

    for x in values:
        dut.x.value = x
        await Timer(1, "ns")
        got = dut.y.value.to_signed()
        want = int(cov.narrow(x, frac_in, q))
        assert got == want, f"x={x}: got {got}, want {want}"


@pytest.mark.parametrize("case", CASES)
def test_narrow(case):
    bits_in, frac_in, q = CASES[case]
    run("narrow", __name__, parameters={
        "TOTAL_i": bits_in, "FRAC_I": frac_in,
        "TOTAL_f": q.bits, "FRAC_F": q.frac,
    })
"""Write the ROM contents used by rtl/rom.sv, taken from the fixed-point model.

    python -m tools.gen_mem        (or: make mem)

Files go to rtl/rom/, one hex word per line ($readmemh format, two's complement):
    dec.mem      129   x 18 bits  decimator coefficients
    pfb.mem      16384 x 18 bits  filter bank prototype, h * 4096, in order h[0] .. h[16383]
    twiddle.mem  2048  x 36 bits  {re, im}, 18 bits each, same layout as twiddle_cplx_t
    log          256   x 14 bits  log2 fraction table, unsigned
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

import model.fixed as fx
import model.fl_to_fx as cov
import model.mode as fm
from tools.vecio import pack, write_hex

OUT = Path(__file__).resolve().parents[1] / "rtl" / "rom"
N = 4096


def decimator_coefs(taps: int = 129, down: int = 4) -> np.ndarray:
    """Same formula as downsample_f in model/fixed.py."""
    n = np.arange(-(taps // 2), taps // 2 + 1)
    fc = 2 * 0.4 / down
    h = fc * np.sinc(fc * n) * np.kaiser(taps, 8)
    return cov.to_fixed(h / np.sum(h), cov.DEC_COEF)


def pfb_coefs() -> np.ndarray:
    return cov.to_fixed(fm.kaiserf(4 * N, 8, 1.025 / N) * N, cov.PFB_COEF)


def main() -> None:
    tw = fx.generate_fixed_twiddles(N, cov.TWIDDLE.frac, cov.TWIDDLE.bits)
    w = cov.TWIDDLE.bits
    for name, values, width in (
        ("dec.mem", decimator_coefs(), cov.DEC_COEF.bits),
        ("pfb.mem", pfb_coefs(), cov.PFB_COEF.bits),
        ("twiddle.mem", pack([tw[:, 0], tw[:, 1]], [w, w]), 2 * w),
        ("log", fx.LOG2_FRAC_TABLE, 14),
    ):
        p = write_hex(OUT / name, values, width)
        print(f"{p.relative_to(OUT.parents[1])}: {len(values)} x {width} bits")


if __name__ == "__main__":
    main()

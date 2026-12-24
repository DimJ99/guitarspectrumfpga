"""Integer test-vector I/O and two's-complement bit helpers.

Hex files are one word per line, zero-padded, no prefix, so they load directly
with $readmemh in a SystemVerilog testbench. Complex or multi-field words are
packed MSB-first, e.g. pack([re, im], [16, 16]) -> {re, im} in a 32-bit word.

    from tools.vecio import write_hex, read_hex, pack, unpack
    write_hex("build/vec/x.hex", x_int, width=16)
    y = read_hex("build/vec/y.hex", width=32)
    re, im = unpack(y, [16, 16])
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np


def to_unsigned(x, width: int) -> np.ndarray:
    """Two's-complement wrap to [0, 2**width). Raises if any value doesn't fit signed or unsigned."""
    a = np.asarray(x, dtype=object)
    lo, hi = -(1 << (width - 1)), (1 << width) - 1
    flat = a.ravel()
    bad = [v for v in flat if not (lo <= int(v) <= hi)]
    if bad:
        raise OverflowError(f"{len(bad)} value(s) don't fit in {width} bits, e.g. {bad[0]}")
    mask = (1 << width) - 1
    return np.array([int(v) & mask for v in flat], dtype=object).reshape(a.shape)


def to_signed(x, width: int) -> np.ndarray:
    """Interpret [0, 2**width) words as two's-complement signed values."""
    a = np.asarray(x, dtype=object)
    half, full = 1 << (width - 1), 1 << width
    out = [(int(v) - full) if int(v) >= half else int(v) for v in a.ravel()]
    return np.array(out, dtype=object).reshape(a.shape)


def fits(x, width: int, signed: bool = True) -> bool:
    """True if every value is representable in `width` bits."""
    a = np.asarray(x, dtype=object).ravel()
    lo, hi = (-(1 << (width - 1)), (1 << (width - 1)) - 1) if signed else (0, (1 << width) - 1)
    return all(lo <= int(v) <= hi for v in a)


def pack(fields: Sequence, widths: Sequence[int]) -> np.ndarray:
    """Pack equal-length integer arrays into words, first field in the MSBs."""
    if len(fields) != len(widths):
        raise ValueError("fields and widths must have the same length")
    n = len(fields[0])
    words = [0] * n
    for f, w in zip(fields, widths, strict=True):
        u = to_unsigned(f, w)
        if len(u) != n:
            raise ValueError("all fields must have the same length")
        words = [(acc << w) | int(v) for acc, v in zip(words, u, strict=True)]
    return np.array(words, dtype=object)


def unpack(words, widths: Sequence[int], signed: bool | Sequence[bool] = True) -> list[np.ndarray]:
    """Inverse of pack(). Returns one array per field, MSB field first."""
    signs = [signed] * len(widths) if isinstance(signed, bool) else list(signed)
    out = []
    shift = sum(widths)
    for w, s in zip(widths, signs, strict=True):
        shift -= w
        mask = (1 << w) - 1
        f = np.array([(int(v) >> shift) & mask for v in np.asarray(words).ravel()], dtype=object)
        out.append(to_signed(f, w) if s else f)
    return out


def write_hex(path, values, width: int) -> Path:
    """Write one zero-padded hex word per line ($readmemh format). Negative values are wrapped."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    digits = (width + 3) // 4
    u = to_unsigned(values, width)
    p.write_text("".join(f"{int(v):0{digits}x}\n" for v in u))
    return p


def read_hex(path, width: int, signed: bool = True) -> np.ndarray:
    """Read a hex file ($writememh or write_hex format). Skips blank lines, // comments and @addr."""
    vals = []
    for line in Path(path).read_text().splitlines():
        line = line.split("//")[0].strip()
        if not line or line.startswith("@"):
            continue
        for tok in line.split():
            v = int(tok.replace("_", ""), 16)
            if v >> width:
                raise ValueError(f"{path}: word {tok} wider than {width} bits")
            vals.append(v)
    arr = np.array(vals, dtype=object)
    return to_signed(arr, width) if signed else arr

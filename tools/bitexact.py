"""Bit-exact comparison of RTL output against the Python model.

In a test:
    from tools.bitexact import assert_bit_exact
    assert_bit_exact(got=rtl_out, expected=model_out, name="fft8 re")

From the shell (compares two hex files):
    python -m tools.bitexact build/vec/model.hex build/vec/rtl.hex --width 32 --fields 16,16
"""

from __future__ import annotations

import argparse
import sys

import numpy as np


def mismatches(got, expected) -> tuple[np.ndarray, str | None]:
    """Return (indices of mismatches, length error message or None)."""
    g = np.asarray(got, dtype=object).ravel()
    e = np.asarray(expected, dtype=object).ravel()
    n = min(len(g), len(e))
    idx = np.array([i for i in range(n) if int(g[i]) != int(e[i])], dtype=int)
    lenmsg = None if len(g) == len(e) else f"length mismatch: got {len(g)}, expected {len(e)}"
    return idx, lenmsg


def report(got, expected, name: str = "", max_rows: int = 10) -> str | None:
    """Human-readable mismatch report, or None if bit-exact."""
    idx, lenmsg = mismatches(got, expected)
    if len(idx) == 0 and lenmsg is None:
        return None
    g = np.asarray(got, dtype=object).ravel()
    e = np.asarray(expected, dtype=object).ravel()
    n = min(len(g), len(e))
    lines = [f"{name or 'output'}: {len(idx)}/{n} samples differ" + (f"; {lenmsg}" if lenmsg else "")]
    if len(idx):
        diffs = np.array([int(g[i]) - int(e[i]) for i in idx], dtype=object)
        lines.append(
            f"  first at index {idx[0]}, last at {idx[-1]}, "
            f"diff range [{min(diffs)}, {max(diffs)}]"
        )
        lines.append(f"  {'index':>8} {'got':>14} {'expected':>14} {'diff':>8}")
        for i in idx[:max_rows]:
            lines.append(f"  {i:>8} {int(g[i]):>14} {int(e[i]):>14} {int(g[i]) - int(e[i]):>8}")
        if len(idx) > max_rows:
            lines.append(f"  ... {len(idx) - max_rows} more")
    return "\n".join(lines)


def assert_bit_exact(got, expected, name: str = "", max_rows: int = 10) -> None:
    msg = report(got, expected, name, max_rows)
    if msg:
        raise AssertionError(msg)


def _main() -> int:
    from tools.vecio import read_hex, unpack

    ap = argparse.ArgumentParser(description="Compare two hex vector files bit for bit.")
    ap.add_argument("expected")
    ap.add_argument("got")
    ap.add_argument("--width", type=int, required=True, help="word width in bits")
    ap.add_argument("--fields", help="comma-separated field widths to unpack, e.g. 16,16 for {re,im}")
    ap.add_argument("--unsigned", action="store_true")
    a = ap.parse_args()

    e = read_hex(a.expected, a.width, signed=not a.unsigned)
    g = read_hex(a.got, a.width, signed=not a.unsigned)
    if a.fields:
        widths = [int(w) for w in a.fields.split(",")]
        if sum(widths) != a.width:
            ap.error("--fields must sum to --width")
        pairs = zip(unpack(e, widths, not a.unsigned), unpack(g, widths, not a.unsigned), strict=True)
        msgs = [report(gf, ef, f"field {k}") for k, (ef, gf) in enumerate(pairs)]
    else:
        msgs = [report(g, e)]
    msgs = [m for m in msgs if m]
    if msgs:
        print("\n".join(msgs))
        return 1
    print(f"PASS: {len(e)} words bit-exact")
    return 0


if __name__ == "__main__":
    sys.exit(_main())

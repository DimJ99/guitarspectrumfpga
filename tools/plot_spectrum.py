"""Plot one or more spectra (e.g. Python model vs RTL) from .npy or hex files.

    python -m tools.plot_spectrum build/model.npy build/rtl.npy --fs 12000 --strings -o build/spec.png

Input per file:
  .npy complex   -> FFT bins, plotted as 20*log10(|X|)
  .npy real      -> treated as dB already (use --mag if it's linear magnitude)
  .hex           -> needs --width/--fields; packed {re, im} words become complex bins
Bins 0..N/2 are shown (N = file length) unless --full.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

# Standard-tuning open-string fundamentals, Hz (E2 A2 D3 G3 B3 E4)
STANDARD_TUNING = {"E2": 82.41, "A2": 110.00, "D3": 146.83, "G3": 196.00, "B3": 246.94, "E4": 329.63}


def load(path: str, width: int | None, fields: str | None, mag: bool) -> np.ndarray:
    p = Path(path)
    if p.suffix == ".npy":
        x = np.load(p)
    elif p.suffix in (".hex", ".mem", ".txt"):
        from tools.vecio import read_hex, unpack

        if width is None:
            raise SystemExit(f"{path}: hex input needs --width")
        w = read_hex(p, width, signed=fields is None)
        if fields:
            re, im = unpack(w, [int(f) for f in fields.split(",")])
            x = re.astype(float) + 1j * im.astype(float)
        else:
            x = w.astype(float)
    else:
        raise SystemExit(f"{path}: unsupported file type")
    if np.iscomplexobj(x) or mag:
        return 20 * np.log10(np.maximum(np.abs(x), 1e-12))
    return np.asarray(x, dtype=float)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--fs", type=float, help="sample rate in Hz (x axis in Hz instead of bins)")
    ap.add_argument("--width", type=int, help="hex word width")
    ap.add_argument("--fields", help="hex field widths, e.g. 18,18 for {re,im}")
    ap.add_argument("--mag", action="store_true", help="real input is linear magnitude, not dB")
    ap.add_argument("--norm", action="store_true", help="normalise each trace to 0 dB peak")
    ap.add_argument("--full", action="store_true", help="show all N bins, not just 0..N/2")
    ap.add_argument("--xmax", type=float, help="x-axis limit (Hz with --fs, else bins)")
    ap.add_argument("--ymin", type=float, help="y-axis floor in dB")
    ap.add_argument("--strings", action="store_true", help="mark standard-tuning string frequencies")
    ap.add_argument("--diff", action="store_true", help="also plot file2 - file1 in dB")
    ap.add_argument("-o", "--out", help="save to PNG instead of showing a window")
    a = ap.parse_args()

    import matplotlib

    if a.out:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    traces = [load(f, a.width, a.fields, a.mag) for f in a.files]
    nrows = 2 if (a.diff and len(traces) >= 2) else 1
    fig, axes = plt.subplots(nrows, 1, figsize=(11, 4 + 2.5 * (nrows - 1)), squeeze=False,
                             sharex=True)
    ax = axes[0, 0]

    def xaxis(n):
        k = np.arange(n if a.full else n // 2 + 1)
        return (k * a.fs / n if a.fs else k), len(k)

    for f, db in zip(a.files, traces, strict=True):
        x, m = xaxis(len(db))
        y = db[:m] - (db[:m].max() if a.norm else 0)
        ax.plot(x, y, lw=0.9, label=Path(f).name)
    if a.strings and a.fs:
        for name, hz in STANDARD_TUNING.items():
            ax.axvline(hz, color="0.6", ls=":", lw=0.8)
            ax.text(hz, 1.0, name, transform=ax.get_xaxis_transform(), ha="center", va="bottom",
                    fontsize=8)
    ax.set_ylabel("dB")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right")
    if a.ymin is not None:
        ax.set_ylim(bottom=a.ymin)
    if nrows == 2:
        x, m = xaxis(len(traces[0]))
        axes[1, 0].plot(x, traces[1][:m] - traces[0][:m], lw=0.8)
        axes[1, 0].set_ylabel("diff dB")
        axes[1, 0].grid(alpha=0.3)
    axes[-1, 0].set_xlabel("Hz" if a.fs else "bin")
    if a.xmax:
        ax.set_xlim(0, a.xmax)
    fig.tight_layout()
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(a.out, dpi=130)
        print(f"wrote {a.out}")
    else:
        plt.show()


if __name__ == "__main__":
    main()

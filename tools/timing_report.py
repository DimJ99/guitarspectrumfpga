"""Timing history: docs/timing.csv -> README table and docs/images/timing_history.png.

    python -m tools.timing_report        (or: make timing-report)

`make wns NOTE="what changed"` appends to the CSV and calls this. Notes can be edited in the CSV;
run `make timing-report` afterwards. The whole design is the module named `top`.
"""

from __future__ import annotations

import csv
import datetime
import re

from tools.runner import ROOT, RTL

PERIOD = 4.0  # ns, 250 MHz: every logged run uses this clock
MINIMUM = 10.0  # ns, 100 MHz: needed before moving on to the next module
CSV = ROOT / "docs" / "timing.csv"
PNG = ROOT / "docs" / "images" / "timing_history.png"
README = ROOT / "README.md"
FIELDS = ["date", "module", "params", "stage", "wns_ns", "levels", "lut", "ff", "dsp", "bram36",
          "bram18", "note"]
STAGES = {"synth": "synthesis", "impl": "place & route"}


def record(rows: list[dict], note: str) -> None:
    """Append one line per result from tools/wns.py."""
    new = not CSV.exists()
    with CSV.open("a", newline="") as fh:
        out = csv.DictWriter(fh, FIELDS, lineterminator="\n")
        if new:
            out.writeheader()
        for r in rows:
            module, _, params = r["spec"].partition(":")
            wns = r["WNS"].removesuffix(" ns")
            area = {k.lower(): v for k, v in re.findall(r"(\w+) (\d+)", r["area"])}
            out.writerow({"date": datetime.date.today().isoformat(), "module": module,
                          "params": params.replace(",", " "), "stage": r["stage"],
                          "wns_ns": "" if wns == "n/a" else wns,
                          "levels": "" if r["levels"] == "n/a" else r["levels"],
                          "note": " ".join(note.split()), **area})


def load() -> list[dict]:
    if not CSV.exists():
        return []
    with CSV.open(newline="") as fh:
        return list(csv.DictReader(fh))


def latest_by_module(rows: list[dict]) -> dict[str, dict]:
    """Newest result for each module; place & route wins over synthesis only if it is newer."""
    return {r["module"]: r for r in rows}


def table(rows: list[dict]) -> str:
    done = latest_by_module(rows)
    unwritten = [p.stem for p in sorted(RTL.rglob("*.sv")) if not p.read_text().strip()]
    names = [m for m in done if m != "top"] + [m for m in unwritten if m not in done and m != "top"]
    lines = ["| Module | WNS (ns) | fmax (MHz) | 100 MHz | 250 MHz | Logic levels "
             "| LUT | FF | DSP | BRAM | From |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for m in names + ["top"]:
        label = "**Whole design** (`top`)" if m == "top" else f"`{m}`"
        r = done.get(m)
        if r is None:
            lines.append(f"| {label} | not written yet | | | | | | | | | |")
            continue
        if r["params"]:
            label += f" ({r['params']})"
        wns = f"{float(r['wns_ns']):+.3f}".replace("-", "−") if r["wns_ns"] else "–"
        fmax = f"{1000 / (PERIOD - float(r['wns_ns'])):.0f}" if r["wns_ns"] else "–"
        meets = ["–" if not r["wns_ns"] else "yes" if PERIOD - float(r["wns_ns"]) <= t else "no"
                 for t in (MINIMUM, PERIOD)]
        bram = int(r["bram36"]) + int(r["bram18"]) / 2
        lines.append(f"| {label} | {wns} | {fmax} | {meets[0]} | {meets[1]} | {r['levels'] or '–'} | "
                     f"{r['lut']} | {r['ff']} | {r['dsp']} | {bram:g} | {STAGES[r['stage']]} |")
    return "\n".join(lines)


def plot(rows: list[dict]) -> bool:
    """One panel per module, one bar per logged change, oldest at the top."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = [r for r in rows if r["wns_ns"]]
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["module"], []).append(r)
    if not groups:
        return False
    order = [m for m in groups if m != "top"] + (["top"] if "top" in groups else [])
    sizes = [len(groups[m]) for m in order]
    wns = [float(r["wns_ns"]) for r in rows]
    lo, hi = min(*wns, PERIOD - MINIMUM), max(*wns, 0.0)
    span = max(hi - lo, 1.0)

    fig, axes = plt.subplots(len(order), 1, sharex=True, squeeze=False, layout="constrained",
                             figsize=(10, 1.3 + 0.55 * sum(sizes) + 0.45 * len(order)),
                             gridspec_kw={"height_ratios": [n + 0.4 for n in sizes]})
    for ax, m in zip(axes[:, 0], order, strict=True):
        vals = [float(r["wns_ns"]) for r in groups[m]]
        ax.barh(range(len(vals)), vals, height=0.6,
                color=["#2a9d6f" if v >= 0 else "#2b5c8f" if v >= PERIOD - MINIMUM else "#d95f02"
                       for v in vals])
        ax.axvline(PERIOD - MINIMUM, color="#333333", lw=1.2, ls="--")
        for i, (v, r) in enumerate(zip(vals, groups[m], strict=True)):
            text = f"{v:+.2f} ns, {1000 / (PERIOD - v):.0f} MHz\n{r['lut']} LUT, {r['ff']} FF"
            text = text.replace("-", "−")
            ax.annotate(text, (max(v, 0), i), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=8.5)
        ax.set_yticks(range(len(vals)),
                      [r["note"] + (" (P&R)" if r["stage"] == "impl" else "") for r in groups[m]])
        ax.set_ylim(len(vals) - 0.3, -0.7)
        ax.set_xlim(lo - 0.05 * span, hi + 0.28 * span)
        ax.axvline(0, color="#333333", lw=1.2)
        ax.set_title("Whole design" if m == "top" else m, loc="left", fontsize=10.5, fontweight="bold")
        ax.grid(True, axis="x", ls=":", alpha=0.6)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="y", length=0)
    axes[-1, 0].set_xlabel("WNS at a 4 ns clock (ns). Dashed line: 100 MHz. Solid line: 250 MHz.")
    fig.suptitle("Timing after each change", fontweight="bold")
    fig.savefig(PNG, dpi=110)
    plt.close(fig)
    return True


def refresh() -> None:
    rows = load()
    body = table(rows)
    if plot(rows):
        body += ("\n\nEach bar is one logged change, oldest at the top. Green meets 250 MHz, "
                 "blue meets\n100 MHz, orange meets neither.\n\n"
                 "![WNS of each module after each logged change](docs/images/timing_history.png)")
    text = README.read_text()
    new, n = re.subn(r"(<!-- timing:start.*?-->\n).*?(<!-- timing:end -->)",
                     lambda m: f"{m[1]}\n{body}\n\n{m[2]}", text, flags=re.S)
    if n != 1:
        raise SystemExit("README.md: timing:start / timing:end markers not found")
    README.write_text(new)


if __name__ == "__main__":
    refresh()

"""Synthesize each RTL module on its own and print a timing/area table.

    python -m tools.wns                                   every module in rtl/
    python -m tools.wns power narrow:TOTAL_i=34,FRAC_I=30   chosen modules, with parameters
    python -m tools.wns power --impl                      with place & route

Add --note "what changed" to log the results to docs/timing.csv and refresh the README table and
graph (tools/timing_report.py). Without a note nothing is saved.

Normally run through `make wns`. Each module goes through `make synth` / `make impl`, so full
reports are in build/vivado/<module>/.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

from tools import timing_report
from tools.runner import ROOT, rtl_sources


def all_modules() -> list[str]:
    names = []
    for f in rtl_sources():
        text = re.sub(r"//[^\n]*|/\*.*?\*/", "", f.read_text(), flags=re.S)
        names += re.findall(r"^\s*module\s+(?:automatic\s+)?(\w+)", text, flags=re.M)
    return names


def build(spec: str, args) -> dict:
    top, _, params = spec.partition(":")
    generics = params.replace(",", " ")
    tag = "_" + params.replace("=", "").replace(",", "_") if params else ""
    out = ROOT / "build" / "vivado" / (top + tag)
    summary = out / "summary.txt"
    summary.unlink(missing_ok=True)
    (out / "vivado.log").unlink(missing_ok=True)
    cmd = ["make", "--no-print-directory", "impl" if args.impl else "synth", f"TOP={top}",
           f"GENERICS={generics}", f"PART={args.part}", f"CLK={args.clk}", f"PERIOD={args.period}"]
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    row = {"spec": spec, "out": out}
    if summary.exists():
        row |= dict(re.findall(r"^(\w+):\s*(.*)$", summary.read_text(), flags=re.M))
    else:
        log = out / "vivado.log"
        errs = re.findall(r"^ERROR.*$", log.read_text() if log.exists() else "", flags=re.M)
        row["error"] = errs[0] if errs else (res.stderr.strip().splitlines() or ["no output"])[-1]
    print(f"  done: {spec}", flush=True)
    return row


def main() -> None:
    ap = argparse.ArgumentParser(description="WNS and area per module")
    ap.add_argument("modules", nargs="*", help="module or module:PARAM=VAL,PARAM=VAL")
    ap.add_argument("--impl", action="store_true", help="also place & route")
    ap.add_argument("-j", type=int, default=2, help="how many Vivado runs at once")
    ap.add_argument("--part", default="xc7a100tcsg324-1")
    ap.add_argument("--clk", default="clk")
    ap.add_argument("--period", default="4.000")
    ap.add_argument("--note", default=os.environ.get("NOTE", ""), help="log the results with this note")
    args = ap.parse_args()
    if args.note and float(args.period) != timing_report.PERIOD:
        raise SystemExit(f"logged runs must use PERIOD={timing_report.PERIOD:.3f} so they can be compared")

    specs = args.modules or all_modules()
    if not specs:
        raise SystemExit("no modules in rtl/ yet")
    print(f"{'place & route' if args.impl else 'synthesis'}: {', '.join(specs)}", flush=True)
    with ThreadPoolExecutor(max(1, args.j)) as pool:
        rows = list(pool.map(lambda s: build(s, args), specs))

    def slack(r):
        try:
            return float(r["WNS"].split()[0])
        except (KeyError, ValueError):
            return float("inf")

    w = max(len(r["spec"]) for r in rows + [{"spec": "module"}])
    print(f"\n{'module':<{w}}  {'WNS (ns)':>8}  {'fmax (MHz)':>10}  {'levels':>6}  {'result':<6}  area")
    for r in sorted(rows, key=slack):
        if "error" in r:
            print(f"{r['spec']:<{w}}  {'-':>8}  {'-':>10}  {'-':>6}  {'ERROR':<6}  {r['error'][:110]}")
            continue
        result = r["result"] if r["result"] in ("PASS", "FAIL") else "n/a"
        print(f"{r['spec']:<{w}}  {r['WNS'].removesuffix(' ns'):>8}  "
              f"{r['fmax'].removesuffix(' MHz').lstrip('~'):>10}  {r['levels']:>6}  {result:<6}  {r['area']}")
    print("\nslowest path in each:")
    for r in sorted(rows, key=slack):
        if "error" not in r:
            print(f"  {r['spec']}: {r['worst']}  ({r['paths']})")
    if args.note:
        timing_report.record([r for r in rows if "error" not in r], args.note)
        timing_report.refresh()
        print("\nlogged to docs/timing.csv; README table and graph updated")
    print("\nfull reports: build/vivado/<module>/timing_synth.rpt, util_synth.rpt, vivado.log")


if __name__ == "__main__":
    main()

"""Build and run a cocotb test from pytest.

Each tb/test_<block>.py ends with a pytest function like:

    def test_rounder():
        run("rounder", __name__)

    @pytest.mark.parametrize("n", [8, 16, 1024, 4096])
    def test_fft(n):
        run("fft", __name__, parameters={"N": n})

Environment knobs (the Makefile passes these through):
    SIM=verilator|icarus   simulator (default verilator)
    WAVES=1                dump waveforms (.fst in the build dir)
    SEED=<int>             cocotb random seed
    TESTCASE=<name>        run only one cocotb test in the module
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from cocotb_tools.check_results import get_results
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[1]
RTL = ROOT / "rtl"
TB = ROOT / "tb"
BUILD = ROOT / "build" / "sim"


def rtl_sources(directory: Path = RTL) -> list[Path]:
    """All .sv/.v files under rtl/, ordered packages (*_pkg), interfaces (*_if), then the rest."""
    files = sorted(p for ext in ("*.sv", "*.v") for p in directory.rglob(ext))

    def rank(p: Path) -> int:
        return 0 if p.stem.endswith("_pkg") else 1 if p.stem.endswith("_if") else 2

    return sorted(files, key=lambda p: (rank(p), str(p)))


def run(toplevel: str, test_module: str, *, sources=None, parameters: dict | None = None,
        includes=None, defines: dict | None = None, extra_build_args=()) -> Path:
    """Compile `toplevel` and run the cocotb tests in `test_module`. Returns the build dir."""
    sim = os.environ.get("SIM", "verilator")
    waves = os.environ.get("WAVES", "0") == "1"
    parameters = parameters or {}
    sources = list(sources) if sources is not None else rtl_sources()
    if not sources:
        raise FileNotFoundError(f"no RTL found under {RTL}")

    tag = ""
    if parameters:
        h = hashlib.sha1(json.dumps(parameters, sort_keys=True).encode()).hexdigest()[:8]
        tag = "_" + "_".join(f"{k}{v}" for k, v in sorted(parameters.items()))[:40] + "_" + h
    build_dir = BUILD / sim / f"{toplevel}{tag}"

    build_args = list(extra_build_args)
    if sim == "verilator":
        build_args += ["-Wno-fatal", "--assert", "-Wno-DECLFILENAME"]
        if waves:
            build_args += ["--trace-fst", "--trace-structs"]

    # ROM contents: $readmemh("x.mem") looks in the folder the simulator runs in
    build_dir.mkdir(parents=True, exist_ok=True)
    for f in (RTL / "rom").glob("*"):
        shutil.copy(f, build_dir)

    runner = get_runner(sim)
    runner.build(
        sources=sources,
        includes=[str(i) for i in (includes or [RTL])],
        defines=defines or {},
        hdl_toplevel=toplevel,
        parameters=parameters,
        build_args=build_args,
        build_dir=build_dir,
        timescale=("1ns", "1ps"),
        waves=waves,
        always=True,
    )
    results = runner.test(
        test_module=test_module.split(".")[-1],
        hdl_toplevel=toplevel,
        build_dir=build_dir,
        test_dir=build_dir,
        testcase=os.environ.get("TESTCASE") or None,
        seed=os.environ.get("SEED") or None,
        waves=waves,
        extra_env={"PYTHONPATH": os.pathsep.join(
            [str(ROOT), str(TB), os.environ.get("PYTHONPATH", "")])},
    )
    _, failed = get_results(results)
    if waves:
        print(f"\nwaves: {build_dir}  (open the .fst with gtkwave or surfer)")
    assert failed == 0, f"{failed} cocotb test(s) failed for {toplevel}; see {results}"
    return build_dir

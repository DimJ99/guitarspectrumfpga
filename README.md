# guitarspectrumfpga

Guitar audio → decimate 48 → 12 kHz → polyphase filter bank → 4096-point R2²SDF FFT → dB,
in SystemVerilog, verified bit for bit against a Python model, targeting 250 MHz in Vivado.

## Layout

```
model/      Python reference model (float, then fixed point) + model/test_*.py
rtl/        SystemVerilog. *_pkg.sv files are compiled first.
tb/         cocotb testbenches, one tb/test_<block>.py per block (copy tb/_template.py)
tools/      shared tooling (no design logic):
  runner.py        build + run a cocotb test from pytest (Verilator or Icarus)
  stream.py        valid/ready source/sink drivers with random bubbles/backpressure,
                   clock_reset() (250 MHz default)
  bitexact.py      assert_bit_exact() + CLI to diff two hex vector files
  vecio.py         two's-complement helpers, pack/unpack {re,im}, $readmemh-format hex I/O
  plot_spectrum.py plot/overlay spectra (model vs RTL), mark open-string frequencies
vivado/     build.tcl: out-of-context synth/impl + timing PASS/FAIL. Optional vivado/<top>.xdc
data/       WAV files and other inputs
build/      all generated output (git-ignored)
```

## Setup

```bash
make venv                  # .venv with numpy, scipy, matplotlib, cocotb 2.x, pytest, ruff
source .venv/bin/activate  # optional; the Makefile uses .venv/bin/python directly
```

System tools: Verilator ≥ 5.036 (default simulator), Icarus 12 (`SIM=icarus`), GTKWave.

## Daily use

```bash
make test-model                         # pytest model/
make test T=rounder                     # tb/test_rounder.py
make test T=fft PYTEST_ARGS='-k 4096'   # one parameter set
make test T=fft WAVES=1 TESTCASE=basic  # dump waves for one cocotb test -> build/sim/...
make waves T=fft                        # open the newest fft .fst in GTKWave
make test SIM=icarus SEED=42            # everything, on Icarus, fixed seed
make lint TOP=fft                       # verilator --lint-only -Wall
make check                              # lint + ruff + model tests + RTL tests
```

### Testbench conventions

- In `tb/test_<block>.py`, cocotb coroutines use `@cocotb.test()` and must **not** be named
  `test_*`. The pytest entry point is a plain `def test_<block>(): run("<module>", __name__)`.
  Parametrize it to cover several SV parameter sets. Each set gets its own build directory.
- The stream drivers assume a beat transfers on a rising edge when `valid && ready`.
  Use `idle_prob=0, stall_prob=0` for back-to-back frames and non-zero values for random
  bubbles and backpressure. Run both.
- The default `clock_reset()` expects ports named `clk` and `rst` (active-high). Pass other
  names as arguments if yours differ.

### Waves

`make waves T=<block>` opens the newest matching `.fst`. To keep a signal layout, use
File → Write Save File As → `tb/waves/<block>.gtkw`; it loads automatically after that.

### Comparing vectors outside cocotb

```bash
python -m tools.bitexact build/vec/model.hex build/vec/rtl.hex --width 36 --fields 18,18
python -m tools.plot_spectrum build/model.npy build/rtl.npy --fs 12000 --strings --diff -o build/spec.png
```

## Vivado

```bash
source /tools/Xilinx/Vivado/<ver>/settings64.sh      # or pass VIVADO=/path/to/vivado
make synth TOP=fft GENERICS="N=4096"                 # fast estimate
make impl  TOP=fft GENERICS="N=4096"                 # place & route: the number that counts
#   PART=xc7a100tcsg324-1 (default, change for your board)  CLK=clk  PERIOD=4.000
```

Output is in `build/vivado/<top>[_generics]/`: `summary.txt` (WNS, approximate fmax, PASS/FAIL),
timing and utilization reports, and checkpoints. The make target fails if timing fails.
The run is out-of-context, so it times register-to-register paths only. The final board
build will need a top level with real pin constraints.

If Vivado runs on Windows, run the Tcl script from the Vivado Tcl shell with the same
`-tclargs`, or install the Linux version inside WSL.

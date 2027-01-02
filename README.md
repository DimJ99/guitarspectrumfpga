# guitarspectrumfpga

Guitar audio → decimate 48 → 12 kHz → polyphase filter bank → 4096-point R2²SDF FFT → dB,
in SystemVerilog, verified bit for bit against a Python model. 100 MHz first, then 250 MHz as the stretch goal.

## Goal

Build a real-time guitar spectrum analyzer in SystemVerilog, designed from scratch and running on my
own FPGA board. A guitar signal is sampled at 48 kHz, decimated to 12 kHz, and sent through a 4-tap
polyphase filter bank and a 4096-point pipelined FFT (R2²SDF), giving 2.9 Hz bins, fine enough to tell
apart the lowest notes on the neck. Power, smoothing, peak hold and dB stages then drive a live
display, so I can strum a chord and see every string.

Each block starts as a Python model, first in floating point and then in fixed point, and the hardware
has to match the fixed-point model bit for bit.

The long-term goal is for the same box to stand in for a Focusrite Scarlett: guitar in, effects and
headphones out with under 2 ms of delay, and recording to a computer over USB.




https://github.com/user-attachments/assets/1a3606be-bf4c-404d-80be-af993ef09534


Fixed-Point Model Display My take on Ignominious and Pale by Necrophagist


## Status

The floating-point Python model is complete: decimator, 4-tap polyphase filter bank, 4096-point FFT,
power, and live/smoothed/peak-hold detectors, tested on sine waves and a simulated E major chord.

The bit-accurate fixed-point model that the SystemVerilog will be checked against now covers the whole
chain too: decimator (17-bit output), filter bank (18-bit), FFT (24-bit, 18-bit twiddles), power (36-bit),
detectors (36-bit, 45-bit for smoothing) and log (16-bit dB).
On the chord, the FFT matches the floating-point version to 65 dB SQNR on the quietest frame.

| Block | Floating point | Fixed point | RTL |
|---|---|---|---|
| Rounding and saturation (`narrow`, used by every block) | – | done | matches the model, meets 100 MHz |
| Decimator | done | done | matches the model, meets 100 MHz |
| Filter bank | done | done | |
| FFT | done | done | |
| Power | done | done | matches the model, meets 100 MHz |
| Detectors (live, smoothed, peak hold) | done | done | |
| Log (dB) | plots only | done | |

Full-scale overflow tests are done. Next up: the rest of the RTL.

## Plan

1. **Write all the RTL.** The minimum for a module before I move on to the next:
   - its output matches the fixed-point Python model bit for bit (the golden model test)
   - it meets 100 MHz on its own

   Modules can have more tests than that; these two are the ones that have to pass.
2. **Connect the whole chain.** Same minimum: matches the model, meets 100 MHz.
3. **Optimize for 250 MHz**, the stretch goal, one module at a time and then the whole design. Each fix is
   logged under [Timing and area](#timing-and-area).

## Layout

```
model/      Python reference model (float, then fixed point) + model/test_*.py
rtl/        SystemVerilog blocks. Compile order: *_pkg.sv, then *_if.sv, then the rest
  rom/             ROM contents for $readmemh, written by `make mem`
tb/         cocotb testbenches, one tb/test_<block>.py per block (copy tb/_template.py)
tools/      shared tooling (no design logic):
  live_viewing.py  run a WAV file through the fixed-point model -> build/clip.wav, build/frames.npy
  viewer.py        play that clip and watch the bins move with it (python -m tools.viewer)
  runner.py        build + run a cocotb test from pytest (Verilator or Icarus)
  stream.py        valid/ready source/sink drivers with random bubbles/backpressure,
                   clock_reset() (250 MHz default)
  bitexact.py      assert_bit_exact() + CLI to diff two hex vector files
  vecio.py         two's-complement helpers, pack/unpack {re,im}, $readmemh-format hex I/O
  plot_spectrum.py plot/overlay spectra (model vs RTL), mark open-string frequencies
vivado/     build.tcl: out-of-context synth/impl + timing PASS/FAIL. Optional vivado/<top>.xdc
data/       WAV files and other inputs
docs/images/ plots used in this README
build/      all generated output (git-ignored)
```

## Floating-point model

The whole signal chain runs in floating-point Python, in [model/mode.py](model/mode.py). It is the
reference for the [fixed-point model](#fixed-point-model).

| Stage | Function | What it does |
|---|---|---|
| Test signal | `generate_chord` | Synthetic open E major chord: six Karplus-Strong strings, strummed 30 ms apart, 48 kHz |
| Decimate | `downsample` | 129-tap Kaiser-windowed sinc (β = 8), 4.8 kHz cutoff, keeps every 4th sample: 48 → 12 kHz |
| Filter bank | `kaiserf`, `pfb_fold` | 4-tap polyphase filter bank: 16384-point Kaiser prototype (β = 8) folded into 4096 branches |
| FFT | `manual_fft_dif` | 4096-point radix-2 decimation-in-frequency FFT with bit-reversed reordering, 2.93 Hz per bin |
| Power | `power` | re² + im², converted to dB for plotting |
| Detector | `ram_det` | Per-bin live, smoothed and peak-hold values |

The filter bank uses P = 4, so each of the 4096 branches is a 4-tap FIR: every FFT input sample is the
sum of four coefficient × sample products, taken 4096 samples apart. Each output frame therefore spans
16384 input samples (1.37 s) and a new one starts every 1024 (0.085 s).

`generate_chord` is in [model/chord.py](model/chord.py). Run the FFT comparison with:

```bash
.venv/bin/python -m model.mode
```

### Overlapping frames

The first version started a frame every 4096 samples, so the display updated only 3 times a second and
felt sluggish. Frames now overlap by 75%: one every 1024 samples, about 12 updates a second. Each still
covers 16384 samples, so the filter and resolution are unchanged. The smoothing shift went from 2 to 4 to
settle in about the same time.

Overlap doesn't make notes sharper in time: a new note still takes a moment to build up. Fewer taps would
react faster but leak more between notes, so after comparing both I kept 4.

![Level of the 207.65 Hz string over time, with 9 points before the change and 33 after](docs/images/overlap_comparison.png)

### Test chord

One 4096-point frame of the chord, using SciPy's resampler, a Blackman window and NumPy's FFT as an
independent check of the input. The dashed lines mark the six open strings: 82.41, 123.47, 164.81,
207.65, 246.94 and 329.63 Hz. The other peaks are harmonics.

![Spectrum of one frame of the E major chord, with a peak at each of the six string frequencies](docs/images/chord_frame.png)

### FFT accuracy

`manual_fft_dif` is compared with `np.fft.rfft` on the same filter bank output. The error is
|X_numpy − X_manual|, so it covers both amplitude and phase. Statistics are for frame 0, over all
bins from 0 to 6 kHz.

| Input | Max error | Mean error | Max error / spectrum peak |
|---|---|---|---|
| E major chord | 4.58e-11 | 8.27e-13 | 4.9e-14 |
| 1 kHz sine | 2.03e-14 | 6.21e-17 | 4.1e-14 |

The absolute errors differ because the chord uses 16-bit integer scale and the sine has amplitude 1.
Relative to the peak they are about the same, and down at double-precision rounding level.

**E major chord**

![Chord spectrum from both FFTs overlaid, with the complex error per bin below](docs/images/fft_error_chord.png)

**1 kHz sine** (the flat −120 dB floor is the 1e-12 offset added before taking the log)

![1 kHz sine spectrum from both FFTs overlaid, with the complex error per bin below](docs/images/fft_error_tone.png)

### Anti-aliasing test

After decimation to 12 kHz, anything above 6 kHz folds back into the spectrum, so `downsample` has to
filter it out first. To check this, a 7 kHz sine at 48 kHz goes through the full chain. If it leaked
through, it would show up at 12 − 7 = 5 kHz.

| 7 kHz sine | Level at 5 kHz |
|---|---|
| Every 4th sample kept, no filter | −6.0 dB (full strength) |
| Through `downsample` | −97.4 dB |

The filter removes 91 dB of it. The spike at 5 kHz in the plot is that −97 dB residue; it only looks
tall because the axis runs from about −120 to −97 dB.

![Spectrum of a 7 kHz sine after decimation, with only a −97 dB residue at 5 kHz](docs/images/alias_7khz.png)

### Detector modes

The chord produces 33 frames, one every 0.085 s. Each is run through `manual_fft_dif` and `ram_det`,
which keeps three values per bin. The plots show every fourth frame. All six strings show a peak in every mode.

**Live:** the current frame only, so the peaks fall as the strings decay.

![Live detector output, every fourth frame](docs/images/detector_live.png)

**Smoothed:** exponential moving average, y += (x − y) / 16. The divide is a 4-bit shift in hardware.

![Smoothed detector output, every fourth frame](docs/images/detector_ema.png)

**Peak hold:** the largest value seen so far in each bin.

![Peak-hold detector output, every fourth frame](docs/images/detector_peak.png)

## Fixed-point model

The bit-accurate model the SystemVerilog will be checked against is in [model/fixed.py](model/fixed.py),
with the number formats and rounding in [model/fl_to_fx.py](model/fl_to_fx.py). It covers
the whole chain, from decimator to dB output.

Every block computes at full width, then rounds once (half to even) and saturates. In the FFT, that
happens at the output of each butterfly stage. The two exceptions are the smoothing filter, described
under [Detectors](#detectors), and the [log](#log), which both drop the low bits instead of rounding.

### Word sizes

Each number format is written as total bits / fraction bits. All are signed unless noted.

| Block | Input | Coefficients | Coefficient count | Full-width result | Output |
|---|---|---|---|---|---|
| Decimator | 16 / 15 | 18 / 17 | 129 | 34 / 32 | 17 / 15 |
| Filter bank | 17 / 15 | 18 / 15 (stores h × 4096) | 16384 | 34 / 30 | 18 / 15 |
| FFT | 18 / 15 | 18 / 16 twiddles | 2048 complex | 44 / 31 (28 by the last stage) | 24 / 11 (real and imaginary) |
| Power | 24 / 11 | – | – | 48 / 22 (unsigned) | 36 / 11 |
| Live, peak hold | 36 / 11 | – | – | 36 / 11 | 36 / 11 |
| Smoothed | 36 / 11 | none, shift by 4 | – | 46 / 20 | 45 / 20 |
| Log | 36 / 11 (smoothed 45 / 20) | 14 / 14 table (unsigned), 18 / 15 for × 3.0103 | 256 | 39 / 29 | 16 / 8 |

The full-width results for the decimator and filter bank are the smallest accumulators that hold the
worst-case input with these coefficients. The FFT's is a 25-bit difference times an 18-bit twiddle,
plus one bit for combining two products.

The FFT keeps a 24-bit word throughout. It holds 15 fraction bits through the first eight stages, then
drops one in each of the last four to make room for growth:

| FFT stage | 1–8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|
| Fraction bits | 15 | 14 | 13 | 12 | 11 |
| Range | ±256 | ±512 | ±1024 | ±2048 | ±4096 |

### Accuracy on the E major chord

SQNR is signal power over error power, against the floating-point model. The filter bank and FFT rows
include the error of the blocks before them, except that their floating-point reference starts from
decimator output rounded to 16 bits.

| Block output | SQNR, loudest frame (0) | SQNR, quietest frame (32) |
|---|---|---|
| Filter bank | 79.1 dB | 68.2 dB |
| FFT | 77.6 dB | 65.2 dB |

The decimator's output reaches 79.2 dB over the whole chord. Against a chain with no rounding anywhere,
the FFT's quietest frame is 63.3 dB.

SQNR falls as the strings decay because the rounding error stays about the same size while the signal
shrinks. Nothing saturates on this chord.

![SQNR of the filter bank and FFT outputs over the 33 chord frames](docs/images/fixed_sqnr.png)

**Decimator**

![Decimator output in floating and fixed point overlaid, with the error in LSBs below](docs/images/fixed_decimator.png)

**Filter bank**

![Filter bank output in floating and fixed point overlaid, with the error in LSBs below](docs/images/fixed_pfb.png)

**FFT** (where the fixed-point line drops off the bottom, that bin rounded to exactly zero)

Frame 0, the loudest:

![Frame 0 FFT spectrum in floating and fixed point overlaid, with the complex error per bin below](docs/images/fixed_fft_error_frame0.png)

Frame 32, the quietest:

![Frame 32 FFT spectrum in floating and fixed point overlaid, with the complex error per bin below](docs/images/fixed_fft_error.png)

Run the whole chain and show the plots with:

```bash
.venv/bin/python -m model.fixed
```

### Detectors

Power is re² + im², rounded to 36 bits. `ram_det_f` then keeps three values per bin, compared here with the
floating-point detectors on the chord. SQNR is over all 2048 bins of each frame.

| Detector | Stored as | SQNR over the 33 frames |
|---|---|---|
| Live | 36 / 11 | 80.9 to 89.5 dB |
| Smoothed | 45 / 20 | 84.7 to 86.0 dB |
| Peak hold | 36 / 11 | 84.7 to 84.8 dB |

**Why smoothing is wider:** the update is y += (x − y) >> 4, and the shift throws away the low bits of the
difference. With only 11 fraction bits, a rising value stops up to 15 steps short of its target. Nine extra
fraction bits shrink that to 15/512 of a step, so it rounds to the exact value. 45 bits also fits 7-series
block RAM with nothing wasted: at 2048 deep, that is two 18-bit columns and one 9-bit column.

The fixed-point lines drop out near −15 dB because that is the smallest power 11 fraction bits can hold.
Smoothing has more bits, but its input has the same limit.

**Live**

![Live detector, every fourth frame, floating and fixed point](docs/images/fixed_detector_live.png)

**Smoothed**

![Smoothed detector, every fourth frame, floating and fixed point](docs/images/fixed_detector_smoothed.png)

**Peak hold**

![Peak-hold detector, every fourth frame, floating and fixed point](docs/images/fixed_detector_peak.png)

### Log

`log_f` turns each detector value into dB, where 0 dB is a full-scale sine. It works in three steps:

1. The position of the highest set bit gives the whole part of log2.
2. The next 8 bits look up the fractional part in a 256-entry table.
3. Multiplying by 3.0103 (10 × log10 2) converts log2 to dB.

The output has 8 fraction bits, so one step is 0.004 dB. A power of zero has no log, so it outputs the
lowest value, −128 dB.

| Check | Result |
|---|---|
| Log stage alone, worst error | 0.012 dB |
| Whole chain against floating point, bins above −60 dB | within 0.017 dB |
| Whole chain against floating point, bins above −80 dB | within 0.085 dB |

The first row compares the output with the exact log of the same fixed-point input, over thousands of
values covering the full range of both input formats. The other two are on the chord, over all three
detectors and all 33 frames.

In the plots, the line drops to −128 dB wherever the power rounded to zero. The smallest
nonzero power is −99.3 dB. Smoothing reaches lower because it keeps more fraction bits.

**Live**

![Live log output in dB, every fourth frame](docs/images/fixed_log_live.png)

**Smoothed**

![Smoothed log output in dB, every fourth frame](docs/images/fixed_log_smoothed.png)

**Peak hold**

![Peak-hold log output in dB, every fourth frame](docs/images/fixed_log_peak.png)

**Error of the log stage alone**

![Log stage error in dB against input level, within 0.012 dB for all three detectors](docs/images/fixed_log_error.png)

Below about −72 dB, every live and peak-hold error is at or above zero. Those powers are under 512, so the 8 bits
after the leading 1 hold the whole number and nothing is cut off. The table stores the log at the middle
of each step, so an input exactly at the start of a step reads slightly high, by less than 0.01 dB.
Smoothed does the same below about −99 dB, because its 9 extra fraction bits move that point 27 dB lower.

### Full-scale inputs

Inputs at the 16-bit limit, to see what saturates. The decimator output was 16 bits at first and is now
17, with the extra bit on the left (range ±2 instead of ±1).

| Input | Decimator peak (full scale = 1) | Clipped at 16 bits | Clipped at 17 bits |
|---|---|---|---|
| 100 Hz square wave | 1.17 | yes | no |
| 1 kHz sine | 1.02 | yes | no |
| Constant (DC) | 1.08 | yes, at the edges only | no |

**Square wave:** the decimator removes the upper harmonics, and without them the flat top overshoots
(the Gibbs effect). A distorted guitar looks a lot like this, so it is the case the extra bit is for.

![Decimator output for a square wave, clipped at 16 bits and intact at 17 bits](docs/images/fullscale_square.png)

**Sine:** the rounded coefficients add up to slightly more than 1, so the peaks land one step past the
16-bit maximum. The 1.02 in the table is a brief overshoot where the tone starts or stops.

![Sine peaks one step above the 16-bit maximum](docs/images/fullscale_sine.png)

**DC:** the FFT still saturates here, just barely. By stage 8 it has added up 256 full-scale samples, and
that stage's range is ±256. Only a constant input at the limit does this, which isn't a sound, so it is
left as is. At half level nothing clips.

![Largest value in each FFT stage relative to its range, for full-level and half-level DC](docs/images/fullscale_dc.png)

## Timing and area

Each module synthesized on its own for an Artix-7 (xc7a100t, speed grade -1). Every run uses a 4 ns clock
(250 MHz, the stretch goal), so WNS (worst negative slack) of 0 or better meets 250 MHz, and −6 ns or
better meets the 100 MHz needed to move on. See the [plan](#plan).

<!-- timing:start (written by `make wns NOTE=...`, don't edit by hand) -->

| Module | WNS (ns) | fmax (MHz) | 100 MHz | 250 MHz | Logic levels | LUT | FF | DSP | BRAM | From |
|---|---|---|---|---|---|---|---|---|---|---|
| `decimator` | −2.435 | 155 | yes | no | 12 | 104 | 65 | 1 | 1 | synthesis |
| `narrow` (TOTAL_i=42 FRAC_I=32 TOTAL_f=17 FRAC_F=15) | −3.129 | 140 | yes | no | 12 | 44 | 0 | 0 | 0 | synthesis |
| `power` | −3.188 | 139 | yes | no | 13 | 94 | 122 | 4 | 0 | synthesis |
| `cmult` | not written yet | | | | | | | | | |
| `delay_line` | not written yet | | | | | | | | | |
| `detector` | not written yet | | | | | | | | | |
| `fft` | not written yet | | | | | | | | | |
| `fft_stage` | not written yet | | | | | | | | | |
| `logdisp` | not written yet | | | | | | | | | |
| `polyphase` | not written yet | | | | | | | | | |
| **Whole design** (`top`) | not written yet | | | | | | | | | |

Each bar is one logged change, oldest at the top. Green meets 250 MHz, blue meets
100 MHz, orange meets neither.

![WNS of each module after each logged change](docs/images/timing_history.png)

<!-- timing:end -->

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
- The default `clock_reset()` expects ports named `clk` and `nrst` (active-low). Pass other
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

To compare modules, `make wns` synthesizes each one on its own and prints a table with the worst slack,
fmax, logic levels, area and the endpoints of the slowest path:

```bash
make wns                                             # every module in rtl/
make wns MODS="power narrow:TOTAL_i=34,FRAC_I=30,TOTAL_f=18,FRAC_F=15"   # pick modules, set parameters
make wns MODS=power IMPL=1                           # with place & route
```

Add a note to log a result. That adds a line to [docs/timing.csv](docs/timing.csv) and updates the table
and graph under [Timing and area](#timing-and-area):

```bash
make wns MODS=decimator NOTE="Registered the narrow output"
```

A module with no clock port is timed from input to output, as if it sat between two registers. Clocked
modules are timed register to register, so logic between an input port and the first register isn't counted.

Output is in `build/vivado/<top>[_generics]/`: `summary.txt` (WNS, approximate fmax, PASS/FAIL),
timing and utilization reports, and checkpoints. The make target fails if timing fails.
The run is out-of-context, so it times register-to-register paths only. The final board
build will need a top level with real pin constraints.

If Vivado runs on Windows, run the Tcl script from the Vivado Tcl shell with the same
`-tclargs`, or install the Linux version inside WSL.

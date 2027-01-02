"""cocotb drivers for valid/ready streams.

A beat transfers on a rising clock edge where valid && ready are both high.
Use `idle_prob` / `stall_prob` to insert random bubbles and backpressure, and 0.0
for back-to-back streaming (the "frames back to back" case).

    src = StreamSource(dut.clk, dut.s_valid, {"re": dut.s_re, "im": dut.s_im}, ready=dut.s_ready)
    snk = StreamSink(dut.clk, dut.m_valid, {"re": dut.m_re, "im": dut.m_im}, ready=dut.m_ready,
                     stall_prob=0.2)
    snk.start()
    await src.send([{"re": 1, "im": -2}, ...])
    beats = await snk.wait_for(n=4096, timeout_cycles=20000)
    re = [b["re"] for b in beats]

A single data signal can be passed instead of a dict; beats are then plain ints.
If `ready` is None the stream has no backpressure (valid-only).
"""

from __future__ import annotations

import random

import cocotb
from cocotb.triggers import ReadOnly, RisingEdge, Timer


def _as_dict(data):
    return (data, False) if isinstance(data, dict) else ({"_": data}, True)


async def clock_reset(dut, clk="clk", rst="nrst", period_ns: float = 4.0, cycles: int = 5,
                      active_high: bool = False):
    """Start a clock (default 4 ns = 250 MHz) and hold an active-low reset for `cycles` clocks."""
    from cocotb.clock import Clock

    c, r = getattr(dut, clk), getattr(dut, rst)
    cocotb.start_soon(Clock(c, period_ns, unit="ns").start())
    r.value = 1 if active_high else 0
    for _ in range(cycles):
        await RisingEdge(c)
    r.value = 0 if active_high else 1
    await RisingEdge(c)


class StreamSource:
    def __init__(self, clk, valid, data, ready=None, idle_prob: float = 0.0, seed=None):
        self.clk, self.valid, self.ready = clk, valid, ready
        self.data, self._single = _as_dict(data)
        self.idle_prob = idle_prob
        self.rng = random.Random(seed)
        self.valid.value = 0

    async def send(self, beats) -> None:
        """Drive every beat; returns after the last one has transferred."""
        await RisingEdge(self.clk)
        for beat in beats:
            while self.idle_prob and self.rng.random() < self.idle_prob:
                self.valid.value = 0
                await RisingEdge(self.clk)
            vals = {"_": beat} if self._single else beat
            for k, h in self.data.items():
                h.value = int(vals[k])
            self.valid.value = 1
            while True:
                await ReadOnly()
                fire = self.ready is None or self.ready.value == 1
                await RisingEdge(self.clk)
                if fire:
                    break
        self.valid.value = 0


class StreamSink:
    def __init__(self, clk, valid, data, ready=None, stall_prob: float = 0.0, signed=True,
                 seed=None):
        self.clk, self.valid, self.ready = clk, valid, ready
        self.data, self._single = _as_dict(data)
        self.stall_prob = stall_prob
        self.signed = signed
        self.rng = random.Random(seed)
        self.beats: list = []
        self._task = None
        if ready is not None:
            ready.value = 0

    def _read(self, h):
        return h.value.to_signed() if self.signed else h.value.to_unsigned()

    async def _run(self):
        while True:
            if self.ready is not None:
                self.ready.value = 0 if (self.stall_prob and self.rng.random() < self.stall_prob) else 1
                await Timer(1, unit="step")  # let the ready write land before sampling
            await ReadOnly()
            rdy = self.ready is None or self.ready.value == 1
            if rdy and self.valid.value == 1:
                vals = {k: self._read(h) for k, h in self.data.items()}
                self.beats.append(vals["_"] if self._single else vals)
            await RisingEdge(self.clk)

    def start(self):
        if self._task is None:
            self._task = cocotb.start_soon(self._run())
        return self

    def stop(self):
        if self._task is not None:
            self._task.cancel()
            self._task = None

    async def wait_for(self, n: int, timeout_cycles: int = 100_000) -> list:
        """Wait until n beats have been captured; returns (and removes) them."""
        for _ in range(timeout_cycles):
            if len(self.beats) >= n:
                out, self.beats = self.beats[:n], self.beats[n:]
                return out
            await RisingEdge(self.clk)
        raise TimeoutError(f"got {len(self.beats)}/{n} beats after {timeout_cycles} cycles")

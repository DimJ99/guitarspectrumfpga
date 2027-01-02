"""Play a processed clip and watch the analyzer bins move in time with it.

    .venv/bin/python -m tools.live_viewing     process the clip -> build/clip.wav, build/frames.npy
    .venv/bin/python -m tools.viewer           play it

frames.npy is frames x 2048 x 3 in dB: live, smoothed, peak hold. It can come from the Python model or,
later, from the RTL. New frames arrive about 12 times a second; the screen glides between them.

Keys: Space = play from the start, G = glide on/off (off shows the raw frames), S = smoothed line,
      P = peak hold line, N = note names, Q = quit
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import wave

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "wayland;xcb")
import pyqtgraph as pg  # noqa: E402
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets  # noqa: E402

FS, N, HOP, SPAN = 12000, 4096, 1024, 16384   # after decimation
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
TICKS = [60, 82, 110, 147, 196, 247, 330, 440, 660, 880, 1320, 2000, 3000, 4500]


def note_name(freq: float) -> str:
    midi = round(69 + 12 * np.log2(freq / 440))
    return f"{NOTES[midi % 12]}{midi // 12 - 1}"


def find_notes(db: np.ndarray, first_bin: int, threshold: float, count: int = 8) -> list[tuple[float, float]]:
    """Lowest peaks that clearly stand out, as (frequency, level), refined between bins."""
    near = np.lib.stride_tricks.sliding_window_view(np.pad(db, 12, mode="reflect"), 25)   # +-35 Hz
    biggest = db == near[:, 9:16].max(axis=1)                 # top of its own little hill
    clear = db > np.median(near, axis=1) + 14                 # well above its surroundings
    idx = np.flatnonzero(biggest & clear & (db > max(threshold, db.max() - 20)))
    out = []
    for i in idx[(idx > 0) & (idx < len(db) - 1)][:count]:    # lowest first: strings, then harmonics
        a, b, c = db[i - 1], db[i], db[i + 1]
        curve = a - 2 * b + c
        out.append(((first_bin + i + (0.5 * (a - c) / curve if curve else 0.0)) * FS / N, b))
    return out


class Viewer(pg.PlotWidget):
    def __init__(self, frames: np.ndarray, clip: str, args) -> None:
        super().__init__(background="#101418")
        self.args, self.clip, self.player = args, clip, None
        with wave.open(clip) as w:
            self.length = w.getnframes() / w.getframerate()

        # Frame k is centred on first + k * HOP / FS seconds. If the clip was padded with half a
        # window of silence at each end there are more frames, and the first is centred on t = 0.
        unpadded = (int(self.length * FS) - SPAN) // HOP + 1
        self.first = 0.0 if len(frames) > unpadded + 1 else SPAN / 2 / FS

        self.lo = max(1, int(np.ceil(args.fmin * N / FS)))
        hi = min(frames.shape[1], int(args.fmax * N / FS) + 1)
        self.frames = np.maximum(frames[:, self.lo:hi], args.floor).astype(np.float32)
        self.x = np.log10((np.arange(self.lo, hi + 1) - 0.5) * FS / N)   # bin edges
        self.glide = True
        self.show_notes = True
        self.fps, self.last, self.shown = 0.0, time.perf_counter(), -1

        self.setMouseEnabled(False, False)
        self.hideButtons()
        self.setMenuEnabled(False)
        self.showGrid(x=True, y=True, alpha=0.15)
        self.setXRange(self.x[0], self.x[-1], padding=0.01)
        self.setYRange(args.floor, args.top, padding=0)
        self.setLabel("left", "Level (dBFS)")
        self.setLabel("bottom", "Frequency (Hz)")
        self.getAxis("bottom").setTicks([[(np.log10(f), str(f)) for f in TICKS
                                          if args.fmin <= f <= args.fmax]])

        grad = QtGui.QLinearGradient(0, args.floor, 0, args.top)
        grad.setColorAt(0.0, QtGui.QColor(217, 95, 2, 50))
        grad.setColorAt(0.6, QtGui.QColor(240, 130, 30, 200))
        grad.setColorAt(1.0, QtGui.QColor(255, 225, 120, 255))

        def curve(**kw):
            item = pg.PlotCurveItem(self.x, self.frames[0, :, 0], stepMode="center", **kw)
            self.addItem(item)
            return item

        self.live = curve(pen=pg.mkPen("#ffa040", width=1), fillLevel=args.floor, brush=QtGui.QBrush(grad))
        self.smooth = curve(pen=pg.mkPen("#5fb0ff", width=1.5))
        self.peak = curve(pen=pg.mkPen((255, 255, 255, 110), width=1))
        legend = self.addLegend(offset=(-10, 10), labelTextColor="#cccccc")
        for item, name in ((self.live, "Live"), (self.smooth, "Smoothed"), (self.peak, "Peak hold")):
            legend.addItem(pg.PlotDataItem(pen=pg.mkPen(item.opts["pen"].color(), width=3)), name)
        self.labels = [pg.TextItem(color="#ffffff", anchor=(0.5, 1.1)) for _ in range(8)]
        for t in self.labels:
            self.addItem(t, ignoreBounds=True)

        self.restart()
        self.timer = QtCore.QTimer(self)
        self.timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    def stop_audio(self) -> None:
        if self.player and self.player.poll() is None:
            self.player.terminate()
            self.player.wait()
        self.player = None

    def restart(self) -> None:
        self.stop_audio()
        if not self.args.mute:
            try:
                self.player = subprocess.Popen(["paplay", "--latency-msec=1000", self.clip])
            except FileNotFoundError:
                print("paplay not found (sudo apt install pulseaudio-utils): playing without sound")
                self.args.mute = True
        self.start = time.perf_counter()
        self.shown = -1

    def tick(self) -> None:
        now = time.perf_counter()
        self.fps += 0.05 * (1 / max(now - self.last, 1e-4) - self.fps)
        self.last = now
        t = now - self.start - self.args.delay
        if t > self.length + 0.5:
            if self.args.once:
                self.close()
                return
            self.restart()
            t = -self.args.delay

        pos = np.clip((t - self.first) * FS / HOP, 0, len(self.frames) - 1)
        k = int(pos)
        frame = self.frames[k]
        if self.glide and k + 1 < len(self.frames):
            frame = frame + (pos - k) * (self.frames[k + 1] - frame)
        for c, item in enumerate((self.live, self.smooth, self.peak)):
            if item.isVisible():
                item.setData(self.x, frame[:, c])

        if k != self.shown:
            self.shown = k
            self.names = find_notes(self.frames[k, :, 0], self.lo, self.args.top - 65)
        for i, label in enumerate(self.labels):
            on = self.show_notes and i < len(self.names)
            label.setVisible(on)
            if on:
                freq, _ = self.names[i]
                label.setText(note_name(freq))
                label.setPos(np.log10(freq), frame[round(freq * N / FS) - self.lo, 0])
        self.setTitle(f"{max(t, 0):4.1f} s   frame {k}/{len(self.frames) - 1}   {self.fps:.0f} fps",
                      color="#cccccc", size="10pt")

    def keyPressEvent(self, ev) -> None:
        key = ev.text().lower()
        if key == " ":
            self.restart()
        elif key == "g":
            self.glide = not self.glide
        elif key == "s":
            self.smooth.setVisible(not self.smooth.isVisible())
        elif key == "p":
            self.peak.setVisible(not self.peak.isVisible())
        elif key == "n":
            self.show_notes = not self.show_notes
        elif key == "q":
            self.close()

    def closeEvent(self, ev) -> None:
        self.timer.stop()
        self.stop_audio()
        super().closeEvent(ev)


def main() -> None:
    ap = argparse.ArgumentParser(description="Live view of processed analyzer frames")
    ap.add_argument("--frames", default="build/frames.npy")
    ap.add_argument("--clip", default="build/clip.wav")
    ap.add_argument("--fmin", type=float, default=60)
    ap.add_argument("--fmax", type=float, default=1500)
    ap.add_argument("--floor", type=float, default=-100, help="bottom of the plot, dB")
    ap.add_argument("--top", type=float, default=-10, help="top of the plot, dB")
    ap.add_argument("--delay", type=float, default=1, help="raise if the bins move before the sound (s)")
    ap.add_argument("--mute", action="store_true")
    ap.add_argument("--once", action="store_true", help="quit at the end instead of looping")
    args = ap.parse_args()
    for path in (args.frames, args.clip):
        if not os.path.exists(path):
            sys.exit(f"{path} not found: run  .venv/bin/python -m tools.live_viewing  first")

    app = QtWidgets.QApplication(sys.argv[:1])
    viewer = Viewer(np.load(args.frames), args.clip, args)
    viewer.setWindowTitle("Guitar spectrum")
    viewer.resize(1200, 650)
    viewer.show()
    app.exec()


if __name__ == "__main__":
    main()

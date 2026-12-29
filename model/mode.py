import matplotlib.pyplot as plt
import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly
import model.chord as cp

def kaiserf(L, beta, fc):
    w = np.kaiser(L, beta)
    hd = 2 * fc * np.sinc(2 * fc * (np.arange((-L + 1) / 2, (L + 1) / 2)))
    h = hd * w
    return h

def pfb_fold(x, h, N, FL):
    total = np.zeros((((len(x) - FL) // N) + 1, N))
    for i in range(((len(x) - FL) // N) + 1):
        bank = x[i*N : FL + i*N]
        bank = bank * h
        for k in range(FL // N):
            total[i] += bank[k*N : (k+1)*N]
            
    return total

def manual_fft_dif(folded):
    sets, N = folded.shape
    bits = int(np.log2(N))
    result = np.zeros((sets, N), dtype=complex)

    for f in range(sets):
        x = folded[f].astype(complex) 

        for stage in range(bits, 0, -1):
            m = 1 << stage
            half_m = m >> 1
            w_m = np.exp(-2j * np.pi / m)

            for k in range(0, N, m):
                w = 1 + 0j
                for j in range(half_m):
                    u = x[k + j]
                    t = x[k + j + half_m]
                    x[k + j] = u + t
                    x[k + j + half_m] = (u - t) * w  
                    w *= w_m

        for i in range(N):
            rev = 0
            temp = i
            for _ in range(bits):
                rev = (rev << 1) | (temp & 1)
                temp >>= 1
            result[f][rev] = x[i]

    return result

import matplotlib.pyplot as plt
import numpy as np


def compare_fft(folded, fs=12000, frame_idx=0):
  N = folded.shape[1]
  folded_fft = np.fft.rfft(folded, axis=-1)
  manual = manual_fft_dif(folded)[:, : N // 2 + 1]

  p_np_db = 10 * np.log10(power(folded_fft[frame_idx]) + 1e-12)
  p_man_db = 10 * np.log10(power(manual[frame_idx]) + 1e-12)
  freqs = np.fft.rfftfreq(N, d=1 / fs)

  # True complex magnitude difference |X_np[k] - X_manual[k]| (checks amplitude + phase)
  mask = freqs <= 600
  complex_err = np.abs(folded_fft[frame_idx] - manual[frame_idx])
  max_err = np.max(complex_err[mask])
  mean_err = np.mean(complex_err[mask])

  fig, (ax1, ax2) = plt.subplots(
      2, 1, figsize=(10, 6.5), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
  )

  # --- Top Plot: Overlapping Power Spectra ---
  ax1.plot(
      freqs,
      p_np_db,
      label="np.fft.rfft (Reference)",
      color="#2b5c8f",
      linewidth=2.8,
      alpha=0.45,
  )
  ax1.plot(
      freqs,
      p_man_db,
      label="manual_fft_dif",
      color="#d95f02",
      linewidth=1.5,
      linestyle="--",
  )

  ax1.set_ylabel("Power (dB)", fontsize=10, fontweight="medium")
  ax1.set_title(
      f"PFB Channelizer Output Comparison — Frame {frame_idx}",
      fontsize=12,
      fontweight="bold",
      loc="left",
      pad=10,
  )
  ax1.set_xlim(0, 1000)
  ax1.legend(frameon=True, facecolor="white", framealpha=0.9, loc="upper right")

  # --- Bottom Plot: True Complex Error (Log Scale) ---
  err_plot = np.maximum(complex_err, 1e-16)
  ax2.semilogy(freqs, err_plot, color="#c0392b", linewidth=1.3)
  ax2.fill_between(freqs, err_plot, 1e-16, color="#c0392b", alpha=0.15)

  stats_text = f"Max Complex Error: {max_err:.2e}\nMean Complex Error: {mean_err:.2e}"
  ax2.text(
      0.985,
      0.85,
      stats_text,
      transform=ax2.transAxes,
      fontsize=9,
      verticalalignment="top",
      horizontalalignment="right",
      bbox=dict(
          boxstyle="round,pad=0.4", facecolor="#fdf2f2", edgecolor="#e6b0aa"
      ),
  )

  ax2.set_xlabel("Frequency (Hz)", fontsize=10, fontweight="medium")
  ax2.set_ylabel("Complex Error |ΔX|", fontsize=10, fontweight="medium")
  ax2.set_title(
      "Complex Magnitude Error |np.fft.rfft − manual_fft_dif|",
      fontsize=10.5,
      fontweight="bold",
      loc="left",
      pad=6,
  )
  ax2.set_ylim(1e-16, max(1e-6, max_err * 100))

  # --- Clean Styling for Both Axes ---
  for ax in (ax1, ax2):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(True, which="major", linestyle=":", linewidth=0.7, alpha=0.6)
    ax.tick_params(labelsize=9)

  plt.tight_layout()
  plt.show()


def power (fft):
    return fft.real**2 + fft.imag**2


def main() -> None:
    e_major_freqs = [82.41, 123.47, 164.81, 207.65, 246.94, 329.63]
    sample_rate = 48000
    np.random.seed(0)
    P = 4 
    N = 4096
    audio = cp.generate_chord(e_major_freqs, sample_rate=sample_rate)
    audio = resample_poly(audio, up=1, down=4)
    L = 16384
    beta = 8
    fc = 1.025 * 1 / N
    h = kaiserf(L, beta, fc)
    folded_output = pfb_fold(audio, h, N, L)
    compare_fft(folded_output, fs=sample_rate // 4, frame_idx=0)
    

    t = np.linspace(0, 4, 48000, endpoint=False)
    
    x = np.sin(2 * np.pi * 880 * t)

    folded_output = pfb_fold(x, h, N, L)
    compare_fft(folded_output, fs=12000, frame_idx=0)
if __name__ == "__main__":
    main()
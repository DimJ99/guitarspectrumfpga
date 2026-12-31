import matplotlib.pyplot as plt
import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly
import model.chord as cp
import math as math
def kaiserf(L, beta, fc):
    w = np.kaiser(L, beta)
    hd = 2 * fc * np.sinc(2 * fc * (np.arange((-L + 1) / 2, (L + 1) / 2)))
    h = hd * w
    return h

def pfb_fold(x, h, N, FL):
    total = np.zeros((((len(x) - FL) // (N // 4)) + 1, N))
    for i in range(((len(x) - FL) // (N // 4)) + 1):
        bank = x[i*N // 4 : FL + i*N // 4]
        bank = bank * h
        for k in range(FL // N):
            total[i] += bank[k*N  : (k+1)*N         ]
            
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




def compare_fft(folded, fs=12000, frame_idx=0):
  N = folded.shape[1]
  folded_fft = np.fft.rfft(folded, axis=-1)
  manual = manual_fft_dif(folded)[:, : N // 2 + 1]

  p_np_db = 10 * np.log10(power(folded_fft[frame_idx]) + 1e-12)
  p_man_db = 10 * np.log10(power(manual[frame_idx]) + 1e-12)
  freqs = np.fft.rfftfreq(N, d=1 / fs)

  # True complex magnitude difference |X_np[k] - X_manual[k]| (checks amplitude + phase)
  complex_err = np.abs(folded_fft[frame_idx] - manual[frame_idx])
  max_err = np.max(complex_err)
  mean_err = np.mean(complex_err)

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

  ax1.set_ylabel("Power (dB)", fontsize=10, fontweight="normal")
  ax1.set_title(
      f"PFB Channelizer Output Comparison — Frame {frame_idx}",
      fontsize=12,
      fontweight="bold",
      loc="left",
      pad=10,
  )
  ax1.set_xlim(0, fs / 2)
  ax1.legend(frameon=False, loc="lower right", bbox_to_anchor=(1, 1), ncol=2, fontsize=9)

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

  ax2.set_xlabel("Frequency (Hz)", fontsize=10, fontweight="normal")
  ax2.set_ylabel("Complex Error |ΔX|", fontsize=10, fontweight="normal")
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

def plot_detector_grids(
    history: list[np.ndarray],
    fs_eff: float = 12000.0,
    max_freq: float = 500.0,
    target_freqs: list[float] | None = None
) -> None:
    hist_arr = np.array(history)  # Shape: (sets, N//2, 3)
    num_sets, num_bins, _ = hist_arr.shape
    freqs = np.linspace(0, fs_eff / 2, num_bins, endpoint=False)
    
    # Pick 9 evenly spaced frame indices from 0 to num_sets - 1
    num_plots = min(9, num_sets)
    frame_indices = np.linspace(0, num_sets - 1, num_plots, dtype=int)
    
    modes = ["Live (y = x)", "Smoothed (EMA)", "Peak Hold (max)"]
    colors = ["tab:blue", "tab:orange", "tab:green"]
    eps = 1e-12

    # Compute global Y-axis limits (in dB) across all frames for consistent comparison
    all_db = 10 * np.log10(np.maximum(hist_arr, eps))
    max_bin = int((max_freq / (fs_eff / 2)) * num_bins)
    y_max = np.max(all_db[:, :max_bin, :]) + 5
    y_min = max(np.min(all_db[:, :max_bin, :]), y_max - 100)  # Cap dynamic range at 100 dB

    # Loop over the 3 detector modes -> creates 3 separate figures/pages
    for mode_idx in range(3):
        fig, axes = plt.subplots(3, 3, figsize=(14, 9), sharex=True, sharey=True)
        fig.suptitle(f"Frame-by-Frame Evolution: {modes[mode_idx]}", fontsize=14, fontweight="bold")
        axes_flat = axes.flatten()

        for subplot_idx, ax in enumerate(axes_flat):
            if subplot_idx >= num_plots:
                ax.axis("off")  # Hide unused subplots if sets < 9
                continue

            frame_idx = frame_indices[subplot_idx]
            spec_db = all_db[frame_idx, :, mode_idx]

            ax.plot(freqs, spec_db, color=colors[mode_idx], linewidth=1.2)
            ax.set_title(f"Frame {frame_idx} (t ≈ {frame_idx * (1024 / fs_eff):.2f}s)", fontsize=10)
            ax.set_xlim(0, max_freq)
            ax.set_ylim(y_min, y_max)
            ax.grid(True, linestyle=":", alpha=0.6)

            # Optional: Overlay faint vertical lines at your E-major chord frequencies
            if target_freqs:
                for f in target_freqs:
                    ax.axvline(f, color="red", linestyle="--", alpha=0.3, linewidth=0.8)

        # Label outer edges only to keep the 3x3 grid clean
        for ax in axes[-1, :]:
            ax.set_xlabel("Frequency (Hz)")
        for ax in axes[:, 0]:
            ax.set_ylabel("Power (dB)")

        plt.tight_layout()

    plt.show()
def power (fft):
    return fft.real**2 + fft.imag**2
    

def ram_det(pwr, k, ram, reset=False):
    sets, N = pwr.shape
    half_N = N // 2
    x = pwr[0, :half_N]

    if reset:
        ram[:, :] = x[:, None]
        return

    ram[:, 0] = x
    ram[:, 1] += (x - ram[:, 1]) / (2**k)
    ram[:, 2] = np.maximum(x, ram[:, 2])
    return ram



def downsample (audio, down, sample_rate, L = 129):
        if L % 2 == 0:
            L += 1
        k = 0
        beta = 8
        half = L // 2
        w = np.kaiser(L, beta)
        n = np.arange(-half, half + 1)
        h = (2 * 0.4 * (sample_rate / down) / sample_rate) * np.sinc(2 * 0.4 * (sample_rate / down) * n / sample_rate)
        h = h * w
        h = h / np.sum(h)
        
        padded = np.pad(audio, half, mode='constant')
        out = np.zeros(math.ceil(len(audio) / down))
        
        for i in range(len(audio)):
            if ((i % down) == 0):
                out[k] = np.dot(padded[i : i + L], h)
                k += 1
            
        return out
    
def main() -> None:
    e_major_freqs = [82.41, 123.47, 164.81, 207.65, 246.94, 329.63]
    sample_rate = 48000
    np.random.seed(0)
    P = 4 
    N = 4096
    audio = cp.generate_chord(e_major_freqs, sample_rate=sample_rate)
    audio = downsample(audio,sample_rate = 48000,down=4)
    L = 16384
    beta = 8
    fc = 1.025 * 1 / N
    ram = np.zeros((N // 2, 3))
    h = kaiserf(L, beta, fc)
    folded_output = pfb_fold(audio, h, N, L)
    sets, _ = folded_output.shape
    history = []

    # for i in range(sets):
    #     frame = folded_output[i:i+1] 
    #     fft_out = manual_fft_dif(frame)
    #     pwr = power(fft_out) 
    #     ram_det(pwr, 2, ram, reset=(i == 0))
    #     history.append(ram.copy())     
    
#     plot_detector_grids(
#     history=history,
#     fs_eff=sample_rate / 4,   # 12000 Hz after down=4 decimation
#     max_freq=500.0,
#     target_freqs=e_major_freqs
# )

    compare_fft(folded_output, fs=sample_rate // 4, frame_idx=0)
    

    t = np.linspace(0, 4, 192000, endpoint=False)
    
    x = np.sin(2 * np.pi * 1000 * t)
    x = downsample(x,sample_rate = 48000,down=4)
    folded_output = pfb_fold(x, h, N, L)
    compare_fft(folded_output, fs=12000, frame_idx=0)
if __name__ == "__main__":
    main()
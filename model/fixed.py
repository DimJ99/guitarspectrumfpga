import matplotlib.pyplot as plt
import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly
import model.chord as cp
import math as math
import model.mode as fm
import model.fl_to_fx as cov
import bisect

# ----------------------------------------------------------------------
# Plotting
# ----------------------------------------------------------------------


def _extract_float_frame(float_fft: np.ndarray, frame_idx: int) -> np.ndarray:
    """Return a 1D complex128 FFT frame from (N,) or (frames, N) layouts."""
    flt = np.asarray(float_fft)
    if flt.ndim == 1:
        flt = flt[None, :]
    elif flt.ndim != 2:
        raise ValueError(f"Unsupported float_fft ndim={flt.ndim} with shape {flt.shape}.")
    return flt[frame_idx].astype(np.complex128)


def _prepare_one_sided_frame(
    frame: np.ndarray,
    fs: float,
    one_sided: bool,
    max_freq: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Slice a complex FFT frame and return (freqs, frame_slice)."""
    n_fft = frame.shape[0]
    if one_sided:
        bins = n_fft // 2 + 1
        frame_slice = frame[:bins]
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    else:
        frame_slice = frame
        freqs = np.fft.fftfreq(n_fft, d=1.0 / fs)

    if max_freq is not None:
        mask = (freqs >= 0) & (freqs <= max_freq)
        freqs = freqs[mask]
        frame_slice = frame_slice[mask]

    return freqs, frame_slice


def _extract_fixed_frame(fixed_fft: np.ndarray, frame_idx: int) -> np.ndarray:
    """Return a 1D complex128 FFT frame from complex or [real, imag] layouts."""
    fx = np.asarray(fixed_fft)

    # Already complex: (N,) or (frames, N)
    if np.iscomplexobj(fx):
        if fx.ndim == 1:
            fx = fx[None, :]
        return fx[frame_idx].astype(np.complex128)

    # Real/imag split layouts
    if fx.ndim == 2:
        if fx.shape[0] == 2:
            # (2, N) -> single frame
            real, imag = fx[0], fx[1]
        elif fx.shape[1] == 2:
            # (N, 2) -> single frame
            real, imag = fx[:, 0], fx[:, 1]
        else:
            raise ValueError(f"Ambiguous 2D fixed_fft shape {fx.shape}; expected (2, N) or (N, 2).")
        return real.astype(np.float64) + 1j * imag.astype(np.float64)

    if fx.ndim == 3:
        if fx.shape[1] == 2:
            # (frames, 2, N)
            frame = fx[frame_idx]
            real, imag = frame[0], frame[1]
        elif fx.shape[2] == 2:
            # (frames, N, 2)
            frame = fx[frame_idx]
            real, imag = frame[:, 0], frame[:, 1]
        else:
            raise ValueError(
                f"Ambiguous 3D fixed_fft shape {fx.shape}; expected (frames, 2, N) or (frames, N, 2)."
            )
        return real.astype(np.float64) + 1j * imag.astype(np.float64)

    raise ValueError(f"Unsupported fixed_fft ndim={fx.ndim} with shape {fx.shape}.")


def plot_block(x, flt, fx, q, title, xlabel):
    """Float vs fixed output of one block, with the error in LSBs. flt is in real units, fx is integers."""
    err = fx - flt * 2.0**q.frac
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(10, 6.5), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
    )
    ax1.plot(x, flt, color="#2b5c8f", linewidth=2.6, alpha=0.5, label="Float")
    ax1.plot(x, fx / 2.0**q.frac, color="#d95f02", linewidth=1.4, linestyle="--", label="Fixed")
    ax1.set_title(title, fontsize=12, fontweight="bold", loc="left", pad=10)
    ax1.set_ylabel("Value")
    ax1.set_xlim(x[0], x[-1])
    ax1.legend(frameon=False, loc="lower right", bbox_to_anchor=(1, 1), ncol=2, fontsize=9)
    ax2.plot(x, err, color="#c0392b", linewidth=0.9)
    ax2.set_ylabel("Error (LSB)")
    ax2.set_xlabel(xlabel)
    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(True, linestyle=":", linewidth=0.7, alpha=0.6)
    plt.tight_layout()
    plt.show()


def plot_fixed_fft_grid(
    fixed_fft: np.ndarray,
    float_fft: np.ndarray | None = None,
    q_out: cov.Q | None = None,
    fs: float = 12000.0,
    one_sided: bool = True,
    max_freq: float | None = None,
    target_freqs: list[float] | None = None,
    eps: float = 1e-12,
) -> None:
    """Fixed-point FFT power across up to 9 evenly spaced frames, over float if float_fft is given."""
    fx_arr = np.asarray(fixed_fft)
    if np.iscomplexobj(fx_arr):
        num_sets = 1 if fx_arr.ndim == 1 else fx_arr.shape[0]
    elif fx_arr.ndim == 2:
        num_sets = 1
    elif fx_arr.ndim == 3:
        num_sets = fx_arr.shape[0]
    else:
        raise ValueError(f"Unsupported fixed_fft ndim={fx_arr.ndim} with shape {fx_arr.shape}.")

    num_plots = min(9, num_sets)
    frame_indices = np.linspace(0, num_sets - 1, num_plots, dtype=int)

    scale = (2.0 ** q_out.frac) if q_out is not None else 1.0
    frames_fx = []
    frames_flt = []
    freqs = None

    for idx in frame_indices:
        fx_frame = _extract_fixed_frame(fixed_fft, idx) / scale
        freqs, fx_s = _prepare_one_sided_frame(fx_frame, fs, one_sided, max_freq)
        frames_fx.append(10.0 * np.log10(np.abs(fx_s) ** 2 + eps))
        if float_fft is not None:
            _, flt_s = _prepare_one_sided_frame(_extract_float_frame(float_fft, idx), fs, one_sided, max_freq)
            frames_flt.append(10.0 * np.log10(np.abs(flt_s) ** 2 + eps))

    n_fft = fx_frame.shape[0]
    all_db = np.asarray(frames_fx)
    y_max = float(np.max(all_db)) + 5.0
    y_min = max(float(np.min(all_db)), y_max - 100.0)

    fig, axes = plt.subplots(3, 3, figsize=(14, 9), sharex=True, sharey=True)
    fig.suptitle(f"Fixed-Point FFT — {num_plots} Frames", fontsize=14, fontweight="bold")
    axes_flat = axes.flatten()

    for i, ax in enumerate(axes_flat):
        if i >= num_plots:
            ax.axis("off")
            continue

        idx = frame_indices[i]
        if frames_flt:
            ax.plot(freqs, frames_flt[i], color="#2b5c8f", linewidth=2.6, alpha=0.5, label="Float")
        ax.plot(freqs, frames_fx[i], color="#d95f02", linewidth=1.2, label="Fixed")
        ax.set_title(f"Frame {idx} (t ≈ {idx * (n_fft / 4 / fs):.2f}s)", fontsize=10)
        ax.set_xlim(freqs[0], freqs[-1])
        ax.set_ylim(y_min, y_max)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(True, linestyle=":", linewidth=0.7, alpha=0.6)

        if target_freqs:
            for f in target_freqs:
                ax.axvline(f, color="red", linestyle="--", alpha=0.3, linewidth=0.8)

    for ax in axes[-1, :]:
        ax.set_xlabel("Frequency (Hz)")
    for ax in axes[:, 0]:
        ax.set_ylabel("Power (dB)")

    axes_flat[0].legend(fontsize=8)
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    plt.show()


def compare_fixed_float_fft(
    float_fft: np.ndarray,
    fixed_fft: np.ndarray,
    q_out: cov.Q | None = None,
    fs: float = 12000.0,
    frame_idx: int = 0,
    one_sided: bool = True,
) -> None:
    flt = np.asarray(float_fft)
    if flt.ndim == 1:
        flt = flt[None, :]

    flt_frame = flt[frame_idx].astype(np.complex128)
    fx_frame = _extract_fixed_frame(fixed_fft, frame_idx)

    if flt_frame.shape != fx_frame.shape:
        raise ValueError(
            f"FFT length mismatch: float={flt_frame.shape}, fixed={fx_frame.shape}."
        )

    if q_out is not None:
        fx_frame = fx_frame / (2.0 ** q_out.frac)

    n_fft = flt_frame.shape[0]
    if one_sided:
        bins = n_fft // 2 + 1
        flt_frame = flt_frame[:bins]
        fx_frame = fx_frame[:bins]
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    else:
        freqs = np.fft.fftfreq(n_fft, d=1.0 / fs)

    eps = 1e-12
    p_flt_db = 10.0 * np.log10(np.abs(flt_frame) ** 2 + eps)
    p_fx_db = 10.0 * np.log10(np.abs(fx_frame) ** 2 + eps)

    complex_err = np.abs(flt_frame - fx_frame)
    sig_pwr = np.sum(np.abs(flt_frame) ** 2)
    err_pwr = np.sum(complex_err**2)
    sqnr_db = 10.0 * np.log10(sig_pwr / max(err_pwr, 1e-30))

    max_err = float(np.max(complex_err))
    mean_err = float(np.mean(complex_err))

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(10, 6.5), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
    )

    ax1.plot(
        freqs,
        p_flt_db,
        label="Float FFT (Reference)",
        color="#2b5c8f",
        linewidth=2.6,
        alpha=0.5,
    )
    ax1.plot(
        freqs,
        p_fx_db,
        label="Fixed-Point FFT",
        color="#d95f02",
        linewidth=1.4,
        linestyle="--",
    )
    ax1.set_ylabel("Power (dB)")
    ax1.set_title(
        f"Fixed vs. Floating FFT — Frame {frame_idx}",
        fontsize=12,
        fontweight="bold",
        loc="left",
        pad=10,
    )
    ax1.set_xlim(freqs[0], freqs[-1])
    ax1.legend(frameon=False, loc="lower right", bbox_to_anchor=(1, 1), ncol=2, fontsize=9)

    err_plot = np.maximum(complex_err, 1e-16)
    ax2.semilogy(freqs, err_plot, color="#c0392b", linewidth=1.3)
    ax2.fill_between(freqs, err_plot, 1e-16, color="#c0392b", alpha=0.15)

    stats = (
        f"SQNR: {sqnr_db:.2f} dB\n"
        f"Max |ΔX|: {max_err:.2e}\n"
        f"Mean |ΔX|: {mean_err:.2e}"
    )
    ax2.text(
        0.985,
        0.88,
        stats,
        transform=ax2.transAxes,
        fontsize=9,
        va="top",
        ha="right",
        bbox=dict(boxstyle="round,pad=0.4", facecolor="#fdf2f2", edgecolor="#e6b0aa"),
    )
    ax2.set_xlabel("Frequency (Hz)")
    ax2.set_ylabel("Complex Error |ΔX|")
    ax2.set_ylim(1e-16, max(1e-4, max_err * 10.0))

    for ax in (ax1, ax2):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(True, which="major", linestyle=":", linewidth=0.7, alpha=0.6)
        ax.tick_params(labelsize=9)

    plt.tight_layout()
    plt.show()


def plot_detectors(history, history_f, q, col=0, fs=12000.0, N=4096, max_freq=500.0):
    """Float vs fixed detector output. col: 0 = live, 1 = smoothed, 2 = peak hold."""
    names = ["Live", "Smoothed", "Peak hold"]
    flt = np.asarray(history, dtype=float)[:, :, col]
    fx = np.asarray(history_f, dtype=float)[:, :, col] / 2.0**q.frac * 64   # 8**2, power is squared
    freqs = np.arange(N // 2) * fs / N
    fig, axes = plt.subplots(3, 3, figsize=(14, 9), sharex=True, sharey=True)
    for ax, i in zip(axes.flat, np.linspace(0, len(flt) - 1, 9, dtype=int)):
        sqnr = 10 * np.log10(np.sum(flt[i]**2) / max(np.sum((flt[i] - fx[i])**2), 1e-30))
        ax.plot(freqs, 10 * np.log10(flt[i] + 1e-12), color="#2b5c8f", lw=2, alpha=0.6, label="Float")
        ax.plot(freqs, 10 * np.log10(fx[i] + 1e-12), color="#d95f02", lw=1.2, ls="--", label="Fixed")
        ax.set_title(f"Frame {i}, t ≈ {i * N / 4 / fs:.2f}s (SQNR {sqnr:.1f} dB)", fontsize=10)
        ax.set_xlim(0, max_freq)
        ax.set_ylim(-40, 65)
        ax.grid(True, ls=":", alpha=0.6)
    axes[0, 0].legend(fontsize=8)
    fig.suptitle(f"Float vs fixed: {names[col]}", fontweight="bold")
    fig.supxlabel("Frequency (Hz)")
    fig.supylabel("Power (dB)")
    plt.tight_layout()
    plt.show()


def plot_log(history_log, col=0, fs=12000.0, N=4096, max_freq=500.0):
    """Final fixed-point dB output. 0 dB = full-scale sine. col as in plot_detectors."""
    names = ["Live", "Smoothed", "Peak hold"]
    fx_db = np.asarray(history_log)[:, :, col] / 2.0**8
    freqs = np.arange(N // 2) * fs / N
    fig, axes = plt.subplots(3, 3, figsize=(14, 9), sharex=True, sharey=True)
    for ax, i in zip(axes.flat, np.linspace(0, len(fx_db) - 1, 9, dtype=int)):
        ax.plot(freqs, fx_db[i], color="#d95f02", lw=1.2)
        ax.set_title(f"Frame {i} (t ≈ {i * N / 4 / fs:.2f}s)", fontsize=10)
        ax.set_xlim(0, max_freq)
        ax.set_ylim(-132, 0)
        ax.grid(True, ls=":", alpha=0.6)
    fig.suptitle(f"Log output: {names[col]}", fontweight="bold")
    fig.supxlabel("Frequency (Hz)")
    fig.supylabel("Level (dBFS)")
    plt.tight_layout()
    plt.show()


def plot_log_error(history_f, history_log):
    """Error of the log stage alone: its output minus the exact log of the same fixed-point input."""
    names = ["Live", "Smoothed", "Peak hold"]
    colors = ["#2b5c8f", "#d95f02", "#2a9d6f"]
    fig, axes = plt.subplots(3, 1, figsize=(10, 7.5), sharex=True, sharey=True)
    for col, ax in enumerate(axes):
        q = cov.SMOOTH if col == 1 else cov.POWER
        v = np.asarray(history_f)[:, :, col].ravel()
        out = np.asarray(history_log)[:, :, col].ravel()[v > 0] / 2.0**8
        exact = 10 * np.log10(v[v > 0] / 2.0**(q.frac + 22))
        err = out - exact
        ax.plot(exact, err, ".", color=colors[col], ms=2.5, alpha=0.5)
        ax.set_title(f"{names[col]} (max |error| {np.max(np.abs(err)):.4f} dB)", fontsize=10, loc="left")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(True, ls=":", alpha=0.6)
    fig.suptitle("Log stage error", fontweight="bold")
    fig.supxlabel("Input level (dBFS)")
    fig.supylabel("Error (dB)")
    plt.tight_layout()
    plt.show()


# ----------------------------------------------------------------------
# Fixed-point blocks
# ----------------------------------------------------------------------


def pfb_fold_f(x, h, N, FL):
    total = np.zeros((((len(x) - FL) // (N // 4)) + 1, N), dtype=np.int64)
    for i in range(((len(x) - FL) // (N // 4)) + 1):
        bank = x[i*(N // 4) : FL + i*(N // 4)]
        bank = np.int64(bank) * h
        for k in range(FL // N):
            total[i] += bank[k*N : (k+1)*N]
    total = cov.narrow(total, 30, cov.PFB_OUT)
    return total


def downsample_f (audio, down, sample_rate, L = 129):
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
        h = cov.to_fixed(h, cov.DEC_COEF)
        padded = np.pad(audio, half, mode='constant')
        out = np.zeros(math.ceil(len(audio) / down), dtype=np.int64)
        
        for i in range(len(audio)):
            if ((i % down) == 0):
                out[k] = np.dot(padded[i : i + L], h)
                k += 1
        out = cov.narrow(out, 32, cov.DEC_OUT)
        return out


def generate_fixed_twiddles(n_fft=4096, frac_bits=16, total_bits=18):
    scale = 1 << frac_bits
    max_val = (1 << (total_bits - 1)) - 1
    min_val = -(1 << (total_bits - 1))

    # k = 0 to (N/2 - 1)
    k = np.arange(n_fft // 2, dtype=np.float64)
    angles = -2.0 * np.pi * k / n_fft

    # Scale, round, and clamp to prevent signed overflow
    re_int = np.clip(np.round(np.cos(angles) * scale), min_val, max_val)
    im_int = np.clip(np.round(np.sin(angles) * scale), min_val, max_val)

    # Pack into a 1D structured array of 32-bit signed integers
    twiddles = np.zeros(len(k), dtype=[("re", np.int32), ("im", np.int32)])
    twiddles["re"] = re_int.astype(np.int32)
    twiddles["im"] = im_int.astype(np.int32)

    return np.column_stack((re_int, im_int)).astype(np.int32)


def manual_fft_dif_f(folded):
    sets, N = folded.shape
    bits = int(np.log2(N))
    result = np.zeros((sets, N, 2), np.int64)
    w = generate_fixed_twiddles() 
    working = np.zeros ((N,2), dtype= np.int64)
    u = np.array([0, 0], np.int64)
    t = np.array([0, 0], np.int64)
    a, b = np.array([0, 0], np.int64)
    temp = np.array([0, 0], np.int64)
    for f in range(sets):
            x = folded[f] 
            working [:,1] = 0
            working[:,0] = x
            frac = cov.PFB_OUT.frac
            for stage in range(bits, 0, -1):
                m = 1 << stage
                half_m = m >> 1
                q_stage = cov.Q(cov.FFT_OUT.bits, min(cov.PFB_OUT.frac, 22 - bits + stage))
                for k in range(0, N, m):
                    for j in range(half_m):
                        u = working[k + j, :].copy()
                        t = working[k + j + half_m, :].copy()
                        b =  u + t
                        b = cov.narrow(b, frac, q_stage)
                        a = u - t
                        ru = a[0] * w[j * N // m , 0]
                        rt = a[1] * w[j * N // m , 1]
                        iu = a[1] * w[j * N // m , 0]
                        it = a[0] * w[j * N // m , 1]
                        temp [0] = ru - rt
                        temp [1] = iu + it
                        working[k + j, :] = b
                        working[k + j + half_m] = cov.narrow(temp, frac + cov.TWIDDLE.frac, q_stage)
                frac = q_stage.frac 
                        
            for i in range(N):
                rev = 0
                temp1 = i
                for _ in range(bits):
                    rev = (rev << 1) | (temp1 & 1)
                    temp1 >>= 1
                result[f][rev] = working[i,:]

    return result


def power_f(fft):
    re = fft[:, :, 0].astype(np.int64, copy=False)
    im = fft[:, :, 1].astype(np.int64, copy=False)
    x = re * re + im * im
    return cov.narrow(x, 22, cov.POWER)


def ram_det_f(pwr, k, ram, reset=False):
    pwr = np.asarray(pwr)
    N = pwr.shape[-1]
    half_N = N // 2
    x = pwr[0, :half_N].astype(np.int64, copy=False)

    xs = x << (cov.SMOOTH.frac - cov.POWER.frac)

    if reset:
        ram[:, 0] = x
        ram[:, 1] = xs
        ram[:, 2] = x
        return ram
    ram[:, 0] = x
    delta = (xs - ram[:, 1]) >> k
    ram[:, 1] = ram[:, 1] + delta
    ram[:, 2] = np.maximum(x, ram[:, 2])
    return ram


def _shift_to_8_frac(low: int, top_bit: int) -> int:
    delta = top_bit - 8
    if delta > 0:
        return low >> delta
    if delta < 0:
        return low << (-delta)
    return low


def log_one(v: int, q) -> int:
    v = int(v)
    if v <= 0:
        return -32768

    top_bit = v.bit_length() - 1
    highest = 1 << top_bit
    low = v - highest

    frac8 = _shift_to_8_frac(low, top_bit)
    log2_q = ((top_bit - q.frac - 22) << 14) + int(LOG2_FRAC_TABLE[frac8])
    shift_total = (14 + 15) - 8
    return (log2_q * 98642) >> shift_total


def log_f(ram: np.ndarray) -> np.ndarray:
    N, num = ram.shape
    formats = [cov.POWER, cov.SMOOTH, cov.POWER]  # live, smoothed, peak hold
    log_disp = np.zeros((N, num), dtype=np.int64)

    for i in range(N):
        for c in range(num):
            log_disp[i, c] = log_one(int(ram[i, c]), formats[c])

    return log_disp

def build_log2_frac_table(addr_bits: int = 8, out_bits: int = 14) -> np.ndarray:
    size = 1 << addr_bits
    i = np.arange(size)
    return np.rint(np.log2(1.0 + (i + 0.5) / size) * (1 << out_bits)).astype(np.int64)


LOG2_FRAC_TABLE: np.ndarray = build_log2_frac_table()


def main() -> None:
    e_major_freqs = [82.41, 123.47, 164.81, 207.65, 246.94, 329.63]
    sample_rate = 48000
    np.random.seed(0)
    P = 4 
    N = 4096
    raw = cp.generate_chord(e_major_freqs, sample_rate=sample_rate)
    audio = fm.downsample(raw,sample_rate = 48000,down=4)
    audio_flt = audio                # before rounding, for the decimator plot
    audio = np.rint (audio)
    L = 16384
    beta = 8
    fc = 1.025 * 1 / N
    ram = np.zeros((N // 2, 3))
    ram_f = np.zeros((N // 2, 3), dtype=np.int64)
    h = fm.kaiserf(L, beta, fc)
    folded_output = fm.pfb_fold(audio, h, N, L)
    sets, _ = folded_output.shape
    history = []
    fft_flt = []
    for i in range(sets):
        frame = folded_output[i:i+1] 
        fft_out = fm.manual_fft_dif(frame)
        fft_flt.append(fft_out[0])
        pwr = fm.power(fft_out) 
        fm.ram_det(pwr, 4, ram, reset=(i == 0))
        history.append(ram.copy())     

    
    audio_f = downsample_f (raw, sample_rate = 48000,down=4)
    h = cov.to_fixed(h * N, cov.PFB_COEF)
    history_f = []
    history_log = []
    fft_fx = []
    folded_output_f = pfb_fold_f(audio_f, h, N, L)
    for i in range(sets):
        frame_f = folded_output_f[i:i+1] 
        fft_out_f = manual_fft_dif_f(frame_f)
        fft_fx.append(fft_out_f[0])
        pwr_f = power_f(fft_out_f) 
        ram_f = ram_det_f(pwr_f, 4, ram_f, reset=(i == 0))
        log_out = log_f(ram_f) 
        history_log.append(log_out)
        history_f.append(ram_f.copy())     

    fft_flt = np.array(fft_flt)
    fft_fx = np.array(fft_fx) * (2.0 ** cov.SAMPLE.frac) / N   # x8, to match the float scale

    s = slice(2400, 2880)
    plot_block(np.arange(2400, 2880) / 12, audio_flt[s] / 2.0**cov.SAMPLE.frac, audio_f[s],
               cov.DEC_OUT, "Decimator output", "Time (ms)")
    plot_block(np.arange(600), folded_output[0, :600] * N / 2.0**cov.SAMPLE.frac, folded_output_f[0, :600],
               cov.PFB_OUT, "Filter bank output, frame 0", "Branch")

    plot_fixed_fft_grid(fft_fx, fft_flt, q_out=cov.FFT_OUT, max_freq=500.0, target_freqs=e_major_freqs)

    compare_fixed_float_fft(fft_flt, fft_fx, q_out=cov.FFT_OUT, frame_idx=0)

    for col in range(3):
        plot_detectors(history, history_f, cov.SMOOTH if col == 1 else cov.POWER, col)

    for col in range(3):
        plot_log(history_log, col)
    plot_log_error(history_f, history_log)


if __name__ == "__main__":
    main()

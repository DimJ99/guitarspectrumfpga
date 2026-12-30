import matplotlib.pyplot as plt
import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly
import model.chord as cp
import math as math
import model.mode as fm
import model.fl_to_fx as cov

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


def pfb_fold_f(x, h, N, FL):
    total = np.zeros((((len(x) - FL) // N) + 1, N), dtype=np.int64)
    for i in range(((len(x) - FL) // N) + 1):
        bank = x[i*N : FL + i*N]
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



def main() -> None:
    e_major_freqs = [82.41, 123.47, 164.81, 207.65, 246.94, 329.63]
    sample_rate = 48000
    np.random.seed(0)
    P = 4 
    N = 4096
    raw = cp.generate_chord(e_major_freqs, sample_rate=sample_rate)
    audio = fm.downsample(raw,sample_rate = 48000,down=4)
    audio = np.rint (audio)
    L = 16384
    beta = 8
    fc = 1.025 * 1 / N
    ram = np.zeros((N // 2, 3))
    h = fm.kaiserf(L, beta, fc)
    folded_output = fm.pfb_fold(audio, h, N, L)
    sets, _ = folded_output.shape
    history = []
    for i in range(sets):
        frame = folded_output[i:i+1] 
        fft_out = fm.manual_fft_dif(frame)
        # pwr = fm.power(fft_out) 
        # fm.ram_det(pwr, 2, ram, reset=(i == 0))
        # history.append(ram.copy())     

    
    audio_f = downsample_f (raw, sample_rate = 48000,down=4)
    h = cov.to_fixed(h * N, cov.PFB_COEF)
    folded_output_f = pfb_fold_f(audio_f, h, N, L)
    for i in range(sets):
        frame_f = folded_output_f[i:i+1] 
        fft_out_f = manual_fft_dif_f(frame_f)
        # pwr = fm.power(fft_out) 
        # fm.ram_det(pwr, 2, ram, reset=(i == 0))
        # history.append(ram.copy())     
    fx = fft_out_f.astype(np.float64) * (2.0 ** cov.SAMPLE.frac) / N   # x8
    compare_fixed_float_fft(fft_out, fx, q_out=cov.FFT_OUT)



if __name__ == "__main__":
    main()
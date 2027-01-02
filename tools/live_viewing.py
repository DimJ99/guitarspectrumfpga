import numpy as np
import scipy.io.wavfile as sw
from scipy.signal import resample_poly
import math as math
import model.mode as fm
import model.fl_to_fx as cov
import bisect
import model.fixed as fx


def downsample_v (audio, down, sample_rate, L = 129):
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




def main() -> None:
    sample_rate, data = sw.read("e_major_chord.wav")
    mono = data.mean(axis=1) if data.ndim > 1 else data.astype(float)
    if sample_rate != 48000:
        g = math.gcd(48000, sample_rate)
        mono = resample_poly(mono, 48000 // g, sample_rate // g)
    x = np.clip(np.rint(mono), -32768, 32767).astype(np.int64)
    sw.write("build/clip.wav", 48000, x.astype(np.int16))
    sample_rate = 48000
    np.random.seed(0)
    N = 4096
    L = 16384
    beta = 8
    fc = 1.025 * 1 / N
    ram_f = np.zeros((N // 2, 3), dtype=np.int64)
    x = np.pad(x, 32768)
    x = fx.downsample_f (x, sample_rate = 48000,down=4)
    h = fm.kaiserf(L, beta, fc)
    h = cov.to_fixed(h * N, cov.PFB_COEF)
    history_log = []
    folded_output_f = fx.pfb_fold_f(x, h, N, L)
    sets, _ = folded_output_f.shape
    for i in range(sets):
        frame_f = folded_output_f[i:i+1] 
        fft_out_f = fx.manual_fft_dif_f(frame_f)
        pwr_f = fx.power_f(fft_out_f) 
        ram_f = fx.ram_det_f(pwr_f, 4, ram_f, reset=(i == 0))
        log_out = fx.log_f(ram_f) 
        history_log.append(log_out)  
    np.save("build/frames.npy", np.array(history_log) / 256)

    
if __name__ == "__main__":
    main()

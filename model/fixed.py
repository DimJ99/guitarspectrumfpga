import matplotlib.pyplot as plt
import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly
import model.chord as cp
import math as math




def kaiserf_fixed (L, beta, fc):
    w = np.kaiser(L, beta)
    hd = 2 * fc * np.sinc(2 * fc * (np.arange((-L + 1) / 2, (L + 1) / 2)))
    h = hd * w
    return h

def pfb_fold_fixed(x, h, N, FL):
    total = np.zeros((((len(x) - FL) // N) + 1, N))
    for i in range(((len(x) - FL) // N) + 1):
        bank = x[i*N : FL + i*N]
        bank = bank * h
        for k in range(FL // N):
            total[i] += bank[k*N : (k+1)*N]
            
    return total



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
    
if __name__ == "__main__":
    main()
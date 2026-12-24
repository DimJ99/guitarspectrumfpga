import matplotlib.pyplot as plt
import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly

def karplus_strong(freq, duration, sample_rate=48000, decay=0.996):
    """Simulates a single plucked string using the Karplus-Strong algorithm."""
    n_samples = int(sample_rate * duration)
    N = int(round(sample_rate / freq + 0.5))

    buf = np.random.uniform(-1, 1, N)
    buf -= buf.mean()
    samples = np.zeros(n_samples)

    for i in range(n_samples):
        samples[i] = buf[i % N]
        avg = decay * 0.5 * (buf[i % N] + buf[(i + 1) % N])
        buf[i % N] = avg

    return samples


def generate_chord(frequencies, duration=4.0, strum_delay=0.03, sample_rate=48000):
    """Combines multiple plucked strings with a slight strum offset."""
    total_samples = int(sample_rate * (duration + strum_delay * len(frequencies)))
    chord_audio = np.zeros(total_samples)

    for idx, freq in enumerate(frequencies):
        decay = 0.996 - (idx * 0.0003)
        string_wave = karplus_strong(freq, duration, sample_rate, decay)

        start_idx = int(idx * strum_delay * sample_rate)
        chord_audio[start_idx : start_idx + len(string_wave)] += string_wave

    chord_audio = chord_audio / np.max(np.abs(chord_audio))
    return np.int16(chord_audio * 32767)



def plot_frame(audio, target_freqs, n_fft=4096, start=6000, max_freq=1500):
    """One hardware-sized frame: decimate by 4, window, FFT, power, dB."""
    x = resample_poly(audio.astype(np.float64) / 32768.0, 1, 4)
    X = np.fft.rfft(x[start:start + n_fft] * np.blackman(n_fft))
    power = X.real**2 + X.imag**2
    db = 10 * np.log10(np.maximum(power / power.max(), 1e-12))
    freqs = np.fft.rfftfreq(n_fft, d=1 / 12000)

    plt.figure(figsize=(10, 4.5))
    plt.plot(freqs, db, linewidth=1.0)
    for f in target_freqs:
        plt.axvline(f, color="#d62728", linestyle="--", alpha=0.65)
    plt.xlim(50, max_freq)
    plt.ylim(-90, 5)
    plt.title("One 4096-point frame at 12 kHz")
    plt.xlabel("Frequency (Hz)")
    plt.ylabel("dB relative to peak")
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.show()

def main() -> None:
    e_major_freqs = [82.41, 123.47, 164.81, 207.65, 246.94, 329.63]
    sample_rate = 48000
    np.random.seed(0)

    audio = generate_chord(e_major_freqs, sample_rate=sample_rate)
    write("e_major_chord.wav", sample_rate, audio)
    plot_frame(audio, e_major_freqs)


if __name__ == "__main__":
    main()
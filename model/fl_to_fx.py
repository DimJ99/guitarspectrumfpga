from typing import NamedTuple
import matplotlib.pyplot as plt
import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly

class Q(NamedTuple):
    bits: int    # total width, sign included
    frac: int    # fraction bits

SAMPLE  = Q(16, 15)
DEC_OUT = Q(17, 15)   # extra integer bit: filtered output can overshoot full scale
DEC_COEF = Q(18, 17)
PFB_COEF = Q(18, 15)   # holds h * 4096
PFB_OUT = Q(18, 15)
TWIDDLE = Q(18, 16)
FFT_OUT = Q(24, 11)
POWER = Q(36,11)
SMOOTH = Q(45, 20)


def to_fixed(In, q:Q):
    scale = In * np.power(2, q.frac)
    scale = np.rint (scale)
    pos = np.power(2, q.bits-1)-1
    neg = -np.power(2, q.bits-1)
    scaled = np.clip (scale,neg,pos)
    clipped = np.count_nonzero(scale != scaled)
    if clipped > 0:
        print(f"WARNING: {clipped} of {np.size(scale)} values clipped to Q{q.bits - q.frac}.{q.frac}")
    return np.int64(scaled)


def narrow(x, frac_in, q):
    diff = frac_in - q.frac
    if (diff != 0 ):
        mask = (1 << diff) - 1
        half = 1 << (diff - 1)
        rem = x & mask

        shifted = x >> diff
        round_up = (rem > half) | ((rem == half) & ((shifted & 1) == 1))
        rounded = shifted + round_up
    else: 
        rounded = x
    max_val = (1 << (q.bits - 1)) - 1
    min_val = -(1 << (q.bits - 1))
    done = np.clip(rounded, min_val, max_val)
    clipped = np.count_nonzero(rounded != done)
    if clipped > 0:
        print(f"WARNING")
    return done

def main() -> None:

    Test = [.25, .75, 1.25, -.75, 3.75, -9]

if __name__ == "__main__":
    main()

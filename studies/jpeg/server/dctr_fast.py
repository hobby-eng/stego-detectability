"""DCTR and SCA-DCTR features of many 512 x 512 windows of one photo at once (judges D and E of
protocol 3.4, sections 8.1 and 8.3).

DCTR (Holub and Fridrich, IEEE TIFS 10(2), 2015): the decoded pixels minus 128 are convolved with each
of the 64 8 x 8 DCT basis patterns; the residuals are divided by the quality's step q, rounded (Matlab
rounding), their magnitudes truncated at T = 4, and histogrammed per mode over 25 groups of the 64
phases (merged by symmetry), each histogram normalised: 64 x 25 x 5 = 8,000 features. The same
merging and order as sealwatch 2026.6 (`sealwatch.dctr`), which screen.py uses per window.

SCA-DCTR (Denemark, Boroumand and Fridrich, IEEE TIFS 11(8), 2016; DDE Lab's SCA_DCTR.m): each
residual sample adds a weight instead of 1, the square root of the bound on how much the embedding can
change it: the map "sum over the DCT modes (k, l) of beta_kl * Q_kl * |f_kl|", laid out block by block
from the coefficients' change probabilities beta (|f_kl| the absolute pixel-domain basis), convolved
with the absolute DCTR kernel of the mode; each merged histogram is normalised by its total weight.
The probabilities beta are the steganalyst's: computed from the observed file with the finalist's
algorithm at a declared load (`pm1_ref pmap`).

Windows start on block boundaries, so a window's residuals are the photo's residuals inside the window
("valid" convolution, 505 x 505 samples) and the photo is convolved once for all its windows; the
results equal those of the window alone (checked against sealwatch in the rehearsal).
"""
import numpy as np
from scipy.ndimage import correlate1d

T = 4
SIDE_PX = 512
VALID = SIDE_PX - 7


def dct_mat():
    """sealwatch's 8 x 8 DCT matrix: row f is the basis vector of frequency f."""
    col, row = np.meshgrid(range(8), range(8))
    m = 0.5 * np.cos(np.pi * (2 * col + 1) * row / 16)
    m[0, :] /= np.sqrt(2)
    return m


def merged_phases():
    """The 25 groups of residual phases merged by symmetry (sealwatch's get_symmetric_histogram_coordinates)."""
    out = []
    for i in range(5):
        for j in range(5):
            coords = [(i, j), (i, 8 - j), (8 - i, j), (8 - i, 8 - j)]
            coords = [c for c in coords if c[0] < 8 and c[1] < 8]
            out.append(list(dict.fromkeys(coords)))
    return out


A = dct_mat()
GROUPS = merged_phases()


def valid_conv(x, kernel, axis):
    """scipy.signal.convolve2d(x, kernel along `axis`, mode='valid') for an 8-tap kernel."""
    full = correlate1d(x, kernel[::-1], axis=axis, mode="constant", cval=0.0)
    n = x.shape[axis] - 7
    index = [slice(None)] * x.ndim
    index[axis] = slice(4, 4 + n)
    return full[tuple(index)]


# np.isclose(frac, 0.5) with its default tolerances: |frac - 0.5| <= 1e-8 + 1e-5 * 0.5.
HALF = 0.5 - (1e-8 + 1e-5 * 0.5)


def matlab_round(x):
    """Matlab rounding as sealwatch does it: half away from zero, and a value within np.isclose of a
    half counts as a half (in exact arithmetic many DCTR residuals are exact halves, e.g. mode (0, 4),
    which floating point leaves a hair below). One comparison instead of isclose: the same result."""
    a = np.abs(x)
    lo = np.floor(a)
    return np.sign(x) * (lo + (a - lo >= HALF))


def quantized(r, q):
    """min(|matlab_round(r / q)|, T) as integers, in place and without the sign."""
    a = np.abs(r, out=r)
    a /= q
    lo = np.floor(a)
    a -= lo
    lo += a >= HALF
    np.minimum(lo, T, out=lo)
    return lo.astype(np.int64)


def spatial_bound(beta, qt):
    """The SCA map of a plane of change probabilities beta (R, C, 8, 8) with the luminance table qt
    (8, 8): block by block, sum over modes of beta * Q * |basis| (DDE Lab's `spatial`)."""
    ab = np.abs(A.T)  # ab[a, k]: |basis k at sample a|
    blocks = np.einsum("ak,rckl,bl->racb", ab, beta.astype(np.float64) * qt, ab)
    r, c = beta.shape[:2]
    return blocks.reshape(r * 8, c * 8)


def features(x, q, corners, spatial=None):
    """(len(corners), 8000) float32 features of the windows at `corners` (top-left blocks) of the pixel
    plane x (decoded pixels minus 128): DCTR, or SCA-DCTR with the map `spatial` (spatial_bound).
    For every mode and residual phase, one weighted bincount covers all the windows."""
    x = np.asarray(x, np.float64)
    k = len(corners)
    if not k:
        return np.empty((0, 64 * len(GROUPS) * (T + 1)), dtype=np.float32)
    out = np.zeros((k, 64, len(GROUPS), T + 1), np.float64)
    # Per phase, the sub-sampled rows and columns a window covers: rs, rs + 8, ... below 505.
    starts = np.array([(br, bc) for br, bc in corners], np.int64)
    window = np.arange(k)[:, None, None]
    for mr in range(8):
        xv = valid_conv(x, A[mr], 0)
        sv = valid_conv(spatial, np.abs(A[mr]), 0) if spatial is not None else None
        for mc in range(8):
            mode = mr * 8 + mc
            r = quantized(valid_conv(xv, A[mc], 1), q)
            w = np.sqrt(np.maximum(valid_conv(sv, np.abs(A[mc]), 1), 0)) if sv is not None else None
            counts = np.zeros((8, 8, k, T + 1))
            for rs in range(8):
                rows = starts[:, 0][:, None] + np.arange(len(range(rs, VALID, 8)))[None, :]
                for cs in range(8):
                    cols = starts[:, 1][:, None] + np.arange(len(range(cs, VALID, 8)))[None, :]
                    plane = r[rs::8, cs::8]
                    values = plane[rows[:, :, None], cols[:, None, :]]
                    index = (window * (T + 1) + values).ravel()
                    weights = None if w is None else w[rs::8, cs::8][rows[:, :, None], cols[:, None, :]].ravel()
                    counts[rs, cs] = np.bincount(index, weights=weights, minlength=k * (T + 1)).reshape(k, T + 1)
            for g, phases in enumerate(GROUPS):
                acc = sum(counts[rs, cs] for rs, cs in phases)
                total = acc.sum(axis=1, keepdims=True)
                out[:, mode, g] = np.divide(acc, total, out=np.zeros_like(acc), where=total > 0)
    return out.reshape(k, -1).astype(np.float32)

"""Blind listener. This module never imports MuJoCo, actions or the string model."""

import numpy as np
from scipy.signal import find_peaks

TARGET = 440.0
WINDOW_MS = 60
HOP_MS = 20
GATES = dict(
    stable_min=0.95,
    pitch_p95_max=15.0,
    level_std_max=1.2,
    level_min=-30.0,
    level_max=-19.0,
    fundamental_min=0.38,
    coherence_min=0.9,
    peak_max=0.99,
)


def listen(audio, sr=24000, target=TARGET, *, eighth=False):
    """Estimate pitch from the first strong autocorrelation peak (not nearest target).
    Score complete sustain, including dropouts, with absolute, shared gain.
    """
    if len(audio) < (sr // 2 if eighth else sr) or not np.isfinite(audio).all():
        raise ValueError("invalid microphone buffer")
    n = WINDOW_MS * sr // 1000
    h = HOP_MS * sr // 1000
    blocks = np.lib.stride_tricks.sliding_window_view(audio, n)[::h]
    times = (np.arange(len(blocks)) * h + n / 2) / sr
    start, tail = (0.22, 0.12) if eighth else (0.30, 0.20)
    sustain = (times >= start) & (times <= len(audio) / sr - tail)
    freq, db, coherence, fraction = features(blocks, sr, target)
    cents = np.where(freq > 0, 1200 * np.log2(np.maximum(freq, 1) / target), -12000.0)
    g = GATES
    mask = (
        (abs(cents) <= g["pitch_p95_max"])
        & (db >= g["level_min"])
        & (db <= g["level_max"])
        & (fraction >= g["fundamental_min"])
        & (coherence >= g["coherence_min"])
    )
    stable = mask[sustain].mean()
    std = db[sustain].std()
    level = db[sustain].mean()
    pitch95 = np.percentile(abs(cents[sustain]), 95)
    peak = abs(audio).max()
    good = (
        stable >= g["stable_min"]
        and pitch95 <= g["pitch_p95_max"]
        and std <= g["level_std_max"]
        and g["level_min"] <= level <= g["level_max"]
        and peak <= g["peak_max"]
    )
    # Shaping distinguishes two failures; binary success is evaluated separately.
    tone = coherence * np.exp(-0.5 * (cents / 19) ** 2)
    strength = np.exp(-0.5 * ((db + 24) / 6) ** 2)
    fitness = (
        0.34 * mask
        + 0.21 * tone
        + 0.20 * fraction
        + 0.17 * strength
        + 0.08 * coherence * np.exp(-std / 2)
    )[sustain].mean()
    fitness *= max(0.0, 1.0 - max(0.0, peak - 0.92))
    track = np.stack([times, freq, db, coherence, fraction, mask], axis=1)
    observed = freq[sustain & (freq > 0)]
    return dict(
        score=round(float(100 * fitness), 4),
        passed=bool(good),
        stable=float(stable),
        level=float(level),
        sigma=float(std),
        p95=float(pitch95) if observed.size else None,
        pitch=float(np.median(observed)) if observed.size else None,
        fundamental=float(fraction[sustain].mean()),
        coherence=float(coherence[sustain].mean()),
        peak=float(peak),
        frames=int(sustain.sum()),
        hits=int(mask[sustain].sum()),
    ), track


def features(blocks, sr, target):
    """Single or batched microphone windows. No padding with future sound."""
    n = blocks.shape[1]
    blocks = blocks - blocks.mean(axis=1, keepdims=True)
    db = 10 * np.log10(np.mean(blocks**2, axis=1) + 1.0e-12)
    high = sr // 95
    nf = 1 << (2 * n - 1).bit_length()
    x = np.fft.rfft(blocks, n=nf, axis=1)
    ac = np.fft.irfft(abs(x) ** 2, n=nf, axis=1)[:, : high + 1]
    e = np.pad(np.cumsum(blocks**2, axis=1), ((0, 0), (1, 0)))
    k = np.arange(high + 1)
    rho = 2 * ac / (e[:, n - k] + e[:, n, None] - e[:, k] + 1e-14)
    freq = np.zeros(len(blocks))
    coherence = np.zeros_like(freq)
    for i, r in enumerate(rho):
        if db[i] < -53:
            continue
        peaks = find_peaks(r, height=0.42)[0]
        peaks = peaks[peaks >= sr / 4200]
        if not len(peaks):
            continue
        j = (
            peaks[np.argmax(r[peaks] >= max(0.6, 0.92 * r[peaks].max()))]
            if r[peaks].max() >= 0.6
            else peaks[np.argmax(r[peaks])]
        )
        prev, center, post = r[j - 1 : j + 2]
        dx = 0.5 * (prev - post) / (prev - 2 * center + post - 1e-14)
        freq[i] = sr / (j + dx)
        coherence[i] = min(1, center - 0.25 * (prev - post) * dx)
    p = abs(np.fft.rfft(blocks * np.hanning(n), n=nf, axis=1)) ** 2
    bins = np.fft.rfftfreq(nf, 1 / sr)
    fraction = p[:, abs(bins - target) < 36].sum(1) / (p.sum(1) + 1e-14)
    return freq, db, coherence, fraction

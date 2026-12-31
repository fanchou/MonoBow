"""Procedural studio effects. No samples, tuning data or learner dependencies."""

import numpy as np
from scipy.signal import butter, sosfilt


def _band(rng, samples, sr, low, high):
    filt = butter(2, [low, high], btype="bandpass", fs=sr, output="sos")
    noise = sosfilt(filt, rng.standard_normal(samples))
    return noise / np.std(noise)


def _peak(x, level):
    return level * x / np.max(np.abs(x))


def _whip(rng, sr, lead, speed):
    """Air rush followed by the leather tip snapping just before contact."""
    t = np.arange(lead) / sr
    x = t / (lead / sr)
    # The thick end leads. Higher bands follow the accelerating taper.
    rush = np.zeros(lead)
    for lo, hi, centre, width, weight in (
        (130, 620, 0.46, 0.17, 0.85),
        (450, 1600, 0.66, 0.13, 1.0),
        (1350, 4200, 0.79, 0.089, 0.65),
        (3700, 8800, 0.85, 0.051, 0.30),
    ):
        rush += (
            weight
            * _band(rng, lead, sr, lo, hi)
            * np.exp(-0.5 * ((x - centre) / width) ** 2)
        )
    rush *= np.minimum(1, x * 15) * np.minimum(1, (1 - x) * 18)
    # Bipolar pressure pulse, followed by a short, broadband leather rasp.
    start = lead - round(sr * 0.039 / speed)
    u = np.arange(lead - start) / sr
    z = (u - 0.00024) * 14500 * speed
    snap = -z * np.exp(-0.5 * z**2)
    snap += 0.29 * _band(rng, len(u), sr, 1600, 9900) * np.exp(-u / 0.006)
    snap += 0.13 * _band(rng, len(u), sr, 490, 2800) * np.exp(-u / 0.009)
    result = _peak(rush, 0.205)
    result[start:] += _peak(snap, 0.46)
    return result


def _shoulder(rng, sr, speed):
    """A short surface slap, hollow shell, then the metal mounting hardware."""
    t = np.arange(round(sr * 0.39)) / sr
    shell = np.zeros_like(t)
    # Frequency, amplitude decay time, relative coupling. These are designed
    # resonances of the prop, not measurements or frequencies fed to the bow.
    for hz, decay, amp in (
        (156, 0.034, 0.94),
        (286, 0.048, 0.73),
        (514, 0.023, 0.59),
        (827, 0.018, 0.46),
        (1457, 0.072, 0.16),
        (2536, 0.041, 0.12),
        (3901, 0.026, 0.066),
    ):
        strength = amp * rng.uniform(0.85, 1.15)
        shell += strength * np.sin(2 * np.pi * hz * t) * np.exp(-t / decay)
    slap = _band(rng, len(t), sr, 680, 8200) * np.exp(-t / 0.0045)
    body = _band(rng, len(t), sr, 95, 980) * np.exp(-t / 0.016)
    impact = _peak(slap, 0.41) + _peak(shell, 0.45) + _peak(body, 0.18)
    # The bracket settles after the shell is struck. Dampen the second tick.
    for delay, level in ((0.028, 0.083), (0.053, 0.035)):
        k = round(sr * delay / speed)
        u = t[:-k]
        tick = _band(rng, len(u), sr, 1800, 7350) * np.exp(-u / 0.003)
        tick += np.sin(2 * np.pi * 2536 * u) * np.exp(-u / 0.012) * 0.5
        impact[k:] += _peak(tick, level)
    return _peak(impact, 0.61)


def foley(audio, event, sr, rng, fps=60):
    """Add one deterministic swing and strike, gated by the failed verdict."""
    if "impact" not in event:
        return
    hit = round(event["impact"] * sr / fps)
    # Match the final acceleration of the animation, not the earlier backswing.
    speed = 0.6 * fps / (event["impact"] - event["wind"])
    start = round((event["impact"] - 17 / speed) * sr / fps)
    lead = hit - start
    dry = np.concatenate((_whip(rng, sr, lead, speed), _shoulder(rng, sr, speed)))
    # Short wall and table reflections. Keep the body onset exactly on the
    # contact sample and allow the room to decay before the next bow.
    wet = dry.copy()
    for delay, gain in ((0.008, 0.13), (0.021, -0.087), (0.046, 0.049), (0.078, 0.029)):
        k = round(delay * sr)
        wet[k:] += gain * dry[:-k]
    wet[-round(0.02 * sr) :] *= np.linspace(1, 0, round(0.02 * sr))
    audio[start : start + len(wet)] += _peak(wet, 0.62) * speed**0.5

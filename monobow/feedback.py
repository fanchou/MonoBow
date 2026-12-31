"""Single recording and response clock for the dashboard and the movie."""

import hashlib

import numpy as np
from scipy.io import wavfile

from .listener import GATES, TARGET, listen

FPS = 60


def reaction(passed, stop, urgency=0.0):
    """One full listening report, one reaction. The verdict always comes first."""
    verdict = round(stop * FPS)
    if passed:
        return dict(
            verdict=verdict, look=verdict + 6, confirm=verdict + 30, ready=verdict + 105
        )
    # A near miss earns a longer glance. Use 50 ms increments so both
    # 20 fps exports and 60 fps replay can show the exact contact frame.
    steps = round(6 * min(1.0, max(0.0, urgency)))
    impact = verdict + 66 - 3 * steps
    return dict(
        verdict=verdict,
        look=verdict + 6,
        wind=impact - (33 if steps >= 4 else 36),
        impact=impact,
        ready=impact + 60,
    )


def response(a, stop):
    urgency = max(
        0,
        (GATES["stable_min"] - a["stable"]) / GATES["stable_min"],
        a["sigma"] / GATES["level_std_max"] - 1,
        (a["p95"] or 0) / GATES["pitch_p95_max"] - 1,
    )
    return reaction(a["passed"], stop, urgency)


def recording(folder, row, sr, duration, target=TARGET):
    key = row["key"]
    rate, x = wavfile.read(folder / (key + ".wav"))
    if (
        rate != sr
        or x.dtype != np.int16
        or x.shape != (round(duration * sr),)
        or hashlib.sha256(x.tobytes()).hexdigest() != row["pcm_hash"]
    ):
        raise ValueError(f"Incorrect audio {key}")
    with np.load(folder / (key + ".npz"), allow_pickle=False) as f:
        tr = f["trace"][::10]
        # Preserve float precision at gate boundaries in new runs. Older runs
        # have just the 16-bit microphone recording.
        if "waveform" in f:
            raw = f["waveform"]
            if not np.array_equal(np.clip(np.rint(raw * 32767), -32767, 32767), x):
                raise ValueError(f"Mismatched waveform {key}")
        else:
            raw = x / 32767.0
    metrics, ear = listen(raw, sr, target)
    return x, tr, metrics, ear

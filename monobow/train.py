"""Train, freeze, then test on untouched perturbations. No prerecorded motion or tones."""

import argparse
import hashlib
import json
import platform
from dataclasses import asdict
from pathlib import Path

import mujoco
import numpy as np
from scipy.io import wavfile

from .learner import OPERATORS, Player
from .listener import GATES, TARGET, listen
from .physics import ARM, HZ, TENSION, Rig, Stroke, play
from .string import SR

TRAIN = [
    Rig(),
    Rig(-0.000021, 0.745, TENSION * 0.999, 0.015),
    Rig(0.000021, 0.795, TENSION * 1.001, -0.015),
]


def held_out():
    return [
        Rig(h * 1e-6, m, TENSION * (1 + t), 0.026 if (i + j + k) % 2 else -0.026)
        for i, h in enumerate((-32, 0, 32))
        for j, m in enumerate((0.715, 0.825))
        for k, t in enumerate((-0.004, 0.004))
    ]


def write(path, d):
    path.write_text(
        json.dumps(d, ensure_ascii=False, allow_nan=False, indent=1) + "\n",
        encoding="utf-8",
    )


def blind_set():
    # Frozen stress-test design, sampled separately from the search seed.
    rng = np.random.default_rng(6071)
    return [
        Rig(
            rng.uniform(-0.00006, 0.00006),
            rng.uniform(0.69, 0.85),
            TENSION * rng.uniform(0.994, 1.006),
            rng.uniform(-0.04, 0.04),
        )
        for _ in range(24)
    ]


def record(out, key, stroke, rig, regulate=True):
    audio, tr = play(stroke, rig, regulate=regulate)
    metrics, track = listen(audio, SR)
    pcm = np.clip(np.rint(audio * 32767), -32767, 32767).astype("<i2")
    wavfile.write(out / (key + ".wav"), SR, pcm)
    np.savez_compressed(out / (key + ".npz"), trace=tr, listener=track, waveform=audio)
    mid = tr[300:-200]
    return dict(
        key=key,
        rig=asdict(rig),
        audio=metrics,
        observed=dict(
            load=float(mid[:, 4].mean()),
            speed=float(mid[:, 5].mean()),
            distance=float(mid[:, 6].mean()),
            peak_force=float(tr[:, 4].max()),
        ),
        pcm_hash=hashlib.sha256(pcm.tobytes()).hexdigest(),
    )


def train(out, seed=17, attempts=40, open_loop=False, progress=None):
    if not 2 <= attempts <= 500:
        raise ValueError("2 to 500 attempts")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    learner = Player(seed)
    log = dict(
        force_regulation=not open_loop,
        seed=seed,
        task="one open A string",
        target=TARGET,
        duration=2.5,
        gate=GATES,
        operators=OPERATORS,
        physics_hz=HZ,
        audio_hz=SR,
        version=dict(
            mujoco=mujoco.__version__,
            python=platform.python_version(),
            model_sha256=hashlib.sha256(ARM.read_bytes()).hexdigest(),
        ),
        trials=[],
        test=[],
    )
    for i in range(attempts):
        stroke, rule = learner.ask()
        rows = [
            record(out, f"t{i + 1:03d}_{j}", stroke, rig, not open_loop)
            for j, rig in enumerate(TRAIN)
        ]
        outcome = learner.tell([r["audio"] for r in rows])
        log["trials"].append(
            dict(id=i + 1, stroke=asdict(stroke), rule=rule, rows=rows, **outcome)
        )
        write(out / "training.json", log)
        if progress is not None:
            progress(log)
        print(
            i + 1,
            rule,
            round(stroke.load, 3),
            round(stroke.speed, 3),
            outcome["score"],
            outcome["best"],
            outcome["passed"],
            flush=True,
        )
    champion = log["trials"][learner.best["id"] - 1]
    log["champion"] = champion["id"]
    write(
        out / "frozen.json",
        dict(
            id=champion["id"],
            force_regulation=not open_loop,
            stroke=champion["stroke"],
            weights=champion["weights"],
            final_weights=log["trials"][-1]["weights"],
            gate=GATES,
        ),
    )
    for i, rig in enumerate(held_out()):
        row = record(
            out, f"v{i + 1:02d}", Stroke(**champion["stroke"]), rig, not open_loop
        )
        log["test"].append(row)
    log["blind"] = [
        record(out, f"b{i + 1:02d}", Stroke(**champion["stroke"]), rig, not open_loop)
        for i, rig in enumerate(blind_set())
    ]
    log["blind_passes"] = sum(int(r["audio"]["passed"]) for r in log["blind"])
    log["test_passes"] = sum(int(r["audio"]["passed"]) for r in log["test"])
    write(out / "training.json", log)
    print(
        "Frozen",
        log["champion"],
        "held out",
        log["test_passes"],
        "/",
        len(log["test"]),
        "blind",
        log["blind_passes"],
    )
    return log


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="run")
    ap.add_argument("--seed", type=int, default=17)
    ap.add_argument("--attempts", type=int, default=40)
    ap.add_argument("--open-loop", action="store_true")
    train(**vars(ap.parse_args()))

"""Compare bow controllers on the exact same actions before relearning.

Run from the repository root with python -m tools.landing_audit. Neither
simulation is allowed to tune gestures using the measurements below.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.arms import DualViolin, SoftViolin
from monobow.hand import SUBSTEPS
from monobow.melody import pcm
from monobow.ode import grade, verify_contacts
from monobow.physics import HZ, Stroke
from monobow.solo import read_score
from monobow.string import SR
from monobow.train import write
from monobow.violin import PhraseGesture


class InstrumentedOriginal(DualViolin):
    """Use the original height servo, adding passive substep measurements."""

    bow_samples = DualViolin.columns
    columns = bow_samples + SUBSTEPS


def compare(data, factory, reference=None):
    notes = read_score(data["score"])
    rig = factory()
    rows = [r for r in data["rows"] if r["run"]]
    plan, trace, results = [], [], []
    for note, row in zip(notes, rows, strict=True):
        fields = row["bow"]
        gesture = PhraseGesture(**{**fields, "stroke": Stroke(**fields["stroke"])})
        wave, tr = rig.play(gesture)
        samples = pcm(wave)
        if reference is not None:
            if not np.array_equal(samples, reference[: len(samples)]):
                raise ValueError(f"Old recording diverges at note {len(plan) + 1}")
            reference = reference[len(samples) :]
        audio, _ = grade(samples, note)
        forces = tr[:, rig.bow_samples :]
        if not np.array_equal(forces[:, -1], tr[:, 4]):
            raise ValueError("Substep and control clocks diverged")
        results.append(
            dict(
                note=len(plan) + 1,
                peak_N=float(forces.max()),
                peak_step=int(forces.argmax()),
                above_1N=int((forces > 1).sum()),
                passed=audio["passed"],
            )
        )
        plan.append(gesture)
        trace.append(tr)
    if reference is not None and len(reference):
        raise ValueError("Old recording has a trailing segment")
    tr = np.vstack(trace)
    verify_contacts(tr, plan)
    rig.audit_hand(tr, plan)
    forces = tr[:, rig.bow_samples :]
    return dict(
        substeps=forces.size,
        peak_N=float(forces.max()),
        peak_step=int(forces.argmax()),
        above_1N=int((forces > 1).sum()),
        loaded_median_N=float(np.median(forces[forces > 0.001])),
        passed=sum(r["passed"] for r in results),
        notes=results,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source = Path("evidence/dual.json")
    data = json.loads(source.read_text(encoding="utf8"))
    sr, samples = wavfile.read("docs/media/dual.wav")
    if sr != SR or not data["passed"]:
        raise ValueError("Expected certified dual-arm baseline")
    result = dict(source=str(source), hz=HZ * SUBSTEPS)
    for name, factory, ref in [
        ("original", InstrumentedOriginal, samples),
        ("soft", SoftViolin, None),
    ]:
        stats = compare(data, factory, ref)
        print(name, stats["peak_N"], stats["passed"], flush=True)
        result[name] = stats
    write(args.out, result)

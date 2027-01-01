"""Re-measure fingertip loads from a frozen score, checking every audio sample."""

import argparse
import json
from pathlib import Path

import mujoco as mj
import numpy as np
from scipy.io import wavfile

from monobow.dexterous import DIGITS, KNUCKLES, LIMIT, ROOTS
from monobow.freebow import FreeBow
from monobow.grip import FINGERS
from monobow.hand import SUBSTEPS
from monobow.melody import pcm
from monobow.physics import HZ
from monobow.pickup import PickupBow
from monobow.steady import SteadyBow
from monobow.string import SR
from monobow.train import write
from monobow.transfer import gesture


def joint_audit(rig, poses):
    """Check measured joint limits and signed flexion, including the open hand."""
    m = rig.m
    if poses.ndim != 2 or poses.shape[1] != m.nq or not np.isfinite(poses).all():
        raise ValueError("Invalid mechanism samples")
    motors = m.actuator_trnid[:, 0]
    columns = m.jnt_qposadr[motors]
    expected = np.r_[rig.angles, rig.arm_q, np.arange(m.nq)[rig.grip_q]]
    if len(motors) != 44 or not np.array_equal(np.sort(columns), np.sort(expected)):
        raise ValueError("Expected 14 arm and 30 hand hinges")
    low, high = poses.min(axis=0)[columns], poses.max(axis=0)[columns]
    lower, upper = m.jnt_range[motors].T
    margin = np.minimum(low - lower, upper - high)
    if (margin < 0).any():
        raise ValueError(f"Joint limit at {m.joint(int(motors[margin.argmin()])).name}")

    elbows = poses[:, rig.arm_q[[3, 10]]]
    if (elbows <= 0).any():
        raise ValueError("Reversed elbow")
    left = poses[:, rig.angles].reshape(-1, 5, 4)
    for j, (knuckle, root) in enumerate(zip(KNUCKLES, ROOTS, strict=True)):
        x, y, z = knuckle
        u, w, t = root
        yaw, base, middle, tip = left[:, j].T
        straight = np.arctan2(z - t, (u - x) * np.cos(yaw) + (w - y) * np.sin(yaw))
        if np.any((base > straight) | (middle > 0) | (tip > 0)):
            raise ValueError(f"Reversed left digit {j + 1}")
    if (left[:, 4, 2:] <= 0).any():
        raise ValueError("Reversed left thumb")

    # A negative motor angle can still close a pre-curved finger. Use the
    # axes of the actual links in the frog frame, with opposing thumb curl.
    right = poses[:, rig.grip_q]
    bends = {}
    for j, digit in enumerate(FINGERS):
        links = np.diff(np.array(digit)[:, 1:], axis=0)
        axes = np.arctan2(links[:, 1], links[:, 0])
        rest = np.diff(np.unwrap(axes))
        sign = -1 if j == 4 else 1
        curl = sign * (rest[0] + right[:, 2 * j + 1])
        if (
            curl.min() <= 0
            or curl.max() >= np.pi / 2
            or sign * rest[1] <= 0
            or (np.cos(axes[0] + right[:, 2 * j]) >= 0).any()
        ):
            raise ValueError(f"Reversed right digit {j + 1}")
        bends[DIGITS[j]] = np.rad2deg([curl.min(), curl.max()]).tolist()
    return dict(
        steps=len(poses),
        hinges=len(motors),
        range_deg={
            m.joint(int(j)).name: np.rad2deg([lo, hi]).tolist()
            for j, lo, hi in zip(motors, low, high, strict=True)
        },
        min_limit_margin_deg=float(np.rad2deg(margin.min())),
        right_curl_deg=bends,
    )


def check(path, recording, *, mechanics=False):
    lesson = json.loads(path.read_text(encoding="utf8"))
    rate, samples = wavfile.read(recording)
    if not (lesson["passed"] and "free_safety" in lesson and rate == SR):
        raise ValueError("Expected a certified free bow and its WAV")
    factory = (
        PickupBow
        if "pickup" in lesson
        else SteadyBow
        if "pad_safety" in lesson
        else FreeBow
    )

    if "search" in lesson.get("pickup", {}):
        from monobow.seek import seeking_factory

        pickup = lesson["pickup"]
        factory = seeking_factory(
            pickup, pickup["scene_offset"], rack_yaw=pickup.get("rack_yaw")
        )

    if mechanics:
        if "pickup" not in lesson:
            raise ValueError("Expected a pickup and performance")
        pickup = lesson["pickup"]
        if "rack_seed" in pickup:
            from monobow.acquire import random_rack

            offset, yaw = random_rack(pickup["rack_seed"])
            if (
                not np.array_equal(offset, pickup["scene_offset"])
                or yaw != pickup["rack_yaw"]
            ):
                raise ValueError("Scene differs from the recorded random seed")
        if lesson["safety"]["limit_m"] != LIMIT or pickup["hz"] != HZ * SUBSTEPS:
            raise ValueError("Unexpected penetration tolerance or sensor clock")
        total = pickup["steps"] + lesson["safety"]["substeps"]
        peak_bow = 0.0

    class Measured(factory):
        def setup(self):
            if mechanics:
                self.poses = np.empty((total, self.m.nq))
                self.cursor = 0
                self.reaction = np.zeros(self.m.nv)
            super().setup()

        def move_arms(self, k):
            super().move_arms(k)
            if mechanics:
                # Only the string reaction may act on the free joint.
                # Compute its moment before mj_step changes the transforms.
                self.reaction.fill(0)
                if self.friction:
                    mj.mj_applyFT(
                        self.m,
                        self.d,
                        -self.R[::3] * self.friction,
                        np.zeros(3),
                        self.touch,
                        self.bid,
                        self.reaction,
                    )

        def inspect(self, row, wrench):
            support = super().inspect(row, wrench)
            if mechanics:
                if (
                    self.cursor >= total
                    or not np.array_equal(self.d.qfrc_applied[:6], self.reaction[:6])
                    or self.d.xfrc_applied.any()
                ):
                    raise ValueError("Unexpected step or external bow drive")
                self.poses[self.cursor] = self.d.qpos
                self.cursor += 1
            if not self.preparing:
                self.loads.append(self.pressures.copy())
            return support

    rig = Measured()
    if mechanics:
        fresh = json.loads(json.dumps(rig.preparation()))
        for key in ("steps", "poses", "rest_N", "search", "events", "posture"):
            if fresh.get(key) != pickup.get(key):
                raise ValueError(f"Pickup mismatch in {key}")
        if rig.cursor != pickup["steps"] or rig.m.neq:
            raise ValueError("Incomplete or constrained pickup")
    events, offset = [], 0
    minimum = np.full(5, np.inf)
    rows = [r for r in lesson["rows"] if r["run"]]
    if [r["index"] for r in rows] != list(range(len(lesson["notes"]))):
        raise ValueError("Incomplete or reordered performance")
    for r in rows:
        rig.loads = []
        signal, trace = rig.play(gesture(r["bow"]))
        if mechanics:
            peak_bow = max(peak_bow, rig.stroke_peak)
            if not rig.valid_grip() or rig.stroke_peak > rig.peak_limit:
                raise ValueError(f"Unsafe frozen gesture at note {r['index'] + 1}")
        if not np.array_equal(pcm(signal), samples[offset : offset + len(signal)]):
            raise ValueError(f"Recording mismatch at note {r['index'] + 1}")
        offset += len(signal)
        loads = np.asarray(rig.loads)
        if loads.shape != (len(trace) * SUBSTEPS, 5) or not np.isfinite(loads).all():
            raise ValueError("Missing grip samples")
        minimum = np.minimum(minimum, loads.min(axis=0))
        for index in np.flatnonzero(np.any(loads <= 0, axis=1)):
            events.append(
                dict(
                    note=r["index"] + 1,
                    step_in_note=int(index),
                    unloaded_digits=(np.flatnonzero(loads[index] <= 0) + 1).tolist(),
                )
            )
    if offset != len(samples) or rig.count != lesson["safety"]["substeps"]:
        raise ValueError("Incomplete replay")
    report = dict(
        hz=HZ * SUBSTEPS,
        steps=rig.count,
        matched_pcm=offset,
        min_digit_N=minimum.tolist(),
        unloaded_steps=len(events),
        events=events,
    )
    if mechanics:
        if (
            rig.cursor != total
            or events
            or rig.peak != lesson["safety"]["peak_overlap_m"]
            or peak_bow != lesson["arm_safety"]["peak_bow_N"]
            or rig.worst_drift != lesson["pad_safety"]["max_drift_m"]
            or not np.array_equal(minimum, lesson["pad_safety"]["min_digit_N"])
        ):
            raise ValueError(
                "Unexpected contact, unloaded digit or incomplete mechanism trace"
            )
        report["mechanics"] = dict(
            **joint_audit(rig, rig.poses),
            pickup_steps=pickup["steps"],
            max_drift_m=rig.worst_drift,
            peak_bow_N=peak_bow,
            peak_overlap_m=rig.peak,
            overlap_limit_m=lesson["safety"]["limit_m"],
        )
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("lesson", type=Path)
    cli.add_argument("wav", type=Path)
    cli.add_argument("--out", type=Path)
    cli.add_argument(
        "--mechanics",
        action="store_true",
        help="Verify pickup, joint limits and curl at every physics step",
    )
    args = cli.parse_args()
    data = check(args.lesson, args.wav, mechanics=args.mechanics)
    if args.out:
        write(args.out, data)
    print(json.dumps(data, indent=2))

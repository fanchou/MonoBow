"""Small online heuristic learner. Its interface is just parameters and audio reports."""

from dataclasses import astuple

import numpy as np

from .physics import Stroke

RANGES = np.array(
    [[0.012, 3.0], [0.035, 0.208], [0.025, 0.084], [0.035, 0.30], [0.35, 1.65]]
)
OPERATORS = ["探索边界", "听觉纠偏", "延续有效方向", "重组优胜参数", "局部微调"]
FIRST = Stroke(1.85, 0.068, 0.062, 0.22, 1.35)


def encode(s):
    p = np.array(astuple(s), float)
    p[0] = np.log(p[0] / RANGES[0, 0]) / np.log(RANGES[0, 1] / RANGES[0, 0])
    p[1:] = (p[1:] - RANGES[1:, 0]) / np.ptp(RANGES[1:], axis=1)
    return p


def decode(x):
    x = np.clip(x, 0, 1)
    p = RANGES[:, 0] + x * np.ptp(RANGES, axis=1)
    p[0] = RANGES[0, 0] * (RANGES[0, 1] / RANGES[0, 0]) ** x[0]
    return Stroke(*map(float, p))


def aggregate(reports):
    """Rank for repeatability. A high mean cannot erase an unstable bow."""
    scores = [r["score"] for r in reports]
    return round(0.60 * min(scores) + 0.40 * np.mean(scores).item(), 4)


class Player:
    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.values = np.zeros(len(OPERATORS))
        self.counts = np.zeros(len(OPERATORS), int)
        self.history = []
        self.pending = None

    @property
    def best(self):
        return max(self.history, key=lambda item: item["rank"])

    def ask(self):
        if self.pending is not None:
            raise RuntimeError("must hear previous observation")
        if not self.history:
            self.pending = (-1, encode(FIRST))
            return FIRST, "初次试弓"
        rng = self.rng
        n = len(self.history)
        top = sorted(self.history, key=lambda r: r["rank"], reverse=True)
        leader = top[0]
        x = leader["x"].copy()
        # Optimism under uncertainty. Only prior audio reports earn credit.
        bonus = 0.31 * np.sqrt(np.log(n + 1) / (self.counts + 1))
        arm = int(np.argmax(self.values + bonus + rng.normal(0, 0.038, len(bonus))))
        if n <= len(OPERATORS):
            arm = n % len(OPERATORS)
        if n % 11 == 0:
            arm = 0
        if arm == 0:
            proposal = rng.uniform(size=5)
        elif arm == 1:
            # Preferentially correct the dominant failure across the worst training condition.
            bad = leader["worst"]
            move = np.zeros(5)
            if bad["pitch"] is None or bad["level"] < -30:
                move[:2] = [0.12, 0.17]
            elif bad["fundamental"] < 0.38 or (bad["p95"] or 0) > 15:
                move[:2] = [-0.19, 0.14]
            elif bad["sigma"] > 1.2:
                move[3:] = [0.12, -0.09]
            else:
                move[1] = np.clip((-24 - bad["level"]) / 24, -0.12, 0.12)
            proposal = x + move + rng.normal(0, 0.064, 5)
        elif arm == 2:
            # Step in the direction of successful parent-child changes, learned from observations.
            good = [r for r in self.history if r["improved"] and r["op"] >= 0]
            delta = (
                np.mean([r["delta"] for r in good[-3:]], axis=0)
                if good
                else rng.normal(0, 0.13, 5)
            )
            proposal = x + 0.65 * delta + rng.normal(0, 0.05, 5)
        elif arm == 3:
            elite = top[: min(6, len(top))]
            y = elite[int(rng.integers(len(elite)))]["x"]
            proposal = np.where(rng.random(5) < 0.45, y, x) + rng.normal(0, 0.055, 5)
        else:
            scale = max(0.018, 0.15 / np.sqrt(1 + n / 6))
            proposal = x + rng.normal(0, scale, 5) * (rng.random(5) < 0.68)
        proposal = np.clip(proposal, 0.0, 1.0)
        if min(np.linalg.norm(proposal - row["x"]) for row in self.history) < 1e-6:
            proposal = np.clip(proposal + rng.normal(0, 0.035, 5), 0, 1)
        self.pending = arm, proposal
        return decode(proposal), OPERATORS[arm]

    def tell(self, reports):
        if self.pending is None or not reports:
            raise ValueError("missing observation")
        op, x = self.pending
        self.pending = None
        score = aggregate(reports)
        passed = all(r["passed"] for r in reports)
        rank = (passed, score)
        before = self.best if self.history else None
        improved = before is None or rank > before["rank"]
        if before:
            # Give credit for competitive children, especially those setting a new robust record.
            credit = 0.30 * score / 100 + 0.35 * passed + 0.35 * improved
            self.counts[op] += 1
            self.values[op] += (credit - self.values[op]) / self.counts[op]
        self.history.append(
            dict(
                id=len(self.history) + 1,
                x=x,
                rank=rank,
                op=op,
                worst=min(reports, key=lambda r: r["score"]),
                improved=improved,
                delta=x - before["x"] if before else x * 0,
            )
        )
        return dict(
            score=score,
            passed=passed,
            improved=improved,
            best=self.best["id"],
            weights=self.values.round(4).tolist(),
            counts=self.counts.tolist(),
        )

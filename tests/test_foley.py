"""Verify acoustic timing independently of the bow recordings."""

import unittest

import numpy as np

from monobow.foley import foley
from monobow.string import SR
from monobow.studio import FPS, reaction


class StudioEffects(unittest.TestCase):
    @staticmethod
    def render(passed=False, quick=False, seed=117):
        event = reaction(passed, 1, quick)
        track = np.zeros(4 * SR)
        foley(track, event, SR, np.random.default_rng(seed), FPS)
        return track, event

    def test_success_stays_silent(self):
        track, _ = self.render(passed=True)
        self.assertFalse(track.any())

    def test_rush_snap_shell_and_decay(self):
        for quick in (True, False):
            with self.subTest(quick=quick):
                track, event = self.render(quick=quick)
                hit = round(event["impact"] * SR / FPS)

                def section(start_ms, stop_ms, track=track, hit=hit):
                    return track[
                        hit + round(start_ms * SR / 1000) : hit
                        + round(stop_ms * SR / 1000)
                    ]

                self.assertFalse(track[: hit - round(17 * SR / FPS)].any())
                self.assertGreater(np.std(section(-165, -65)), 0.018)
                self.assertGreater(np.max(abs(section(-45, -28))), 0.27)
                # The hardest surface transient must land on the contact frame.
                self.assertEqual(np.argmax(abs(track)) // (SR // FPS), event["impact"])
                self.assertGreater(np.max(abs(section(0, 3))), 0.48)
                self.assertLess(np.max(abs(track)) * 1.32, 0.98)
                self.assertGreater(np.std(section(35, 105)), 0.010)
                self.assertGreater(
                    np.std(section(35, 105)), np.std(section(130, 230)) * 3
                )
                self.assertFalse(track[hit + round(0.40 * SR) :].any())

    def test_reproducible_variations(self):
        first, _ = self.render()
        np.testing.assert_array_equal(first, self.render()[0])
        self.assertFalse(np.array_equal(first, self.render(seed=118)[0]))
        self.assertFalse(np.array_equal(first, self.render(quick=True)[0]))

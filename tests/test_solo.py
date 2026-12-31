"""A score, motor commands and microphone reports must suffice to repeat every choice."""

import json
import unittest
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from monobow.explore import Player, Station, calibrate, playable, reward, routes, timing
from monobow.melody import pcm
from monobow.ode import audit, score, verify_contacts
from monobow.physics import Stroke
from monobow.solo import listen_trial, read_score
from monobow.violin import PhraseGesture, Violin

ROOT = Path(__file__).resolve().parents[1]


class Solo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "evidence/solo.json").read_text())
        cls.notes = read_score(cls.data["score"])
        cls.stations = [Station(**s) for s in cls.data["stations"]]
        cls.practice = [r for r in cls.data["rows"] if not r["run"]]
        cls.final = [r for r in cls.data["rows"] if r["run"]]

    def test_no_fingering_or_technique_annotations(self):
        sheet, baseline = score()
        self.assertEqual(sheet, self.data["score"])
        self.assertEqual(
            [(n.hz, n.duration) for n in self.notes],
            [(n.hz, n.duration) for n in baseline],
        )
        for altered in (
            dict(sheet, finger=1),
            dict(sheet, bars=[[["E4", 2, 2], ["D4", 2]]]),
            dict(sheet, bars=[[["D4", 2]]]),
        ):
            with self.assertRaises(ValueError):
                read_score(altered)
        with self.assertRaises(ValueError):
            calibrate(lambda _: None)
        with self.assertRaises(ValueError):
            calibrate(lambda _: 440.0)

    def test_score_and_audio_alone_recover_decisions(self):
        probes = iter(self.data["probes"])

        def hear(b):
            sample = next(probes)
            self.assertEqual(asdict(b), sample["bow"])
            return sample["pitch"]

        stations = calibrate(hear)
        self.assertIsNone(next(probes, None))
        self.assertEqual(stations, self.stations)
        player = Player(stations, self.data["seed"], self.data["expression"])
        it = iter(self.practice)
        for i, (note, frozen) in enumerate(zip(self.notes, self.final, strict=True)):
            heard = []

            def audition(b, label, heard=heard, i=i):
                r = next(it)
                self.assertEqual(i, r["index"])
                self.assertEqual(label, r["rule"])
                self.assertEqual(asdict(b), r["bow"])
                self.assertTrue(playable(b, player.x))
                self.assertAlmostEqual(
                    player.value(b, r["audio"]), r["utility"], places=4
                )
                self.assertEqual("impact" in r["event"], not r["audio"]["passed"])
                heard.append(r)
                return r["audio"]

            pick = player.choose(note.hz, note.duration, audition, self.data["limit"])
            self.assertIsNotNone(pick)
            self.assertEqual([j for j, r in enumerate(heard) if r["selected"]], [pick])
            self.assertEqual(frozen["index"], i)
            self.assertEqual(frozen["bow"], heard[pick]["bow"])
            self.assertTrue(heard[pick]["audio"]["passed"])
            self.assertAlmostEqual(
                heard[pick]["audio"]["pitch"], frozen["audio"]["pitch"]
            )
        self.assertIsNone(next(it, None))

    def test_feedback_changes_string_finger_and_shift(self):
        n = self.notes[0]
        choices = list(routes(self.stations, n.hz))
        actions = set()
        for best in (choices[0], choices[-1]):
            player = Player(self.stations)

            def hear(b, _, best=best):
                preferred = b.angle == best.station.angle and b.finger == best.finger
                return dict(self.practice[1]["audio"], score=99 if preferred else 30)

            player.choose(n.hz, n.duration, hear)
            b = player.last
            self.assertEqual(b.finger, best.finger)
            self.assertEqual(b.angle, best.station.angle)
            actions.add((b.angle, b.finger, b.shift))
        self.assertTrue(all(len(set(v)) == 2 for v in zip(*actions, strict=True)))

    def test_rhythm_and_colour_follow_measured_sound(self):
        b = PhraseGesture(Stroke(0.13, 0.19, 0.04, 0.09, 1), 1)
        late = timing(b, dict(attack_ms=20, release_ms=20))
        self.assertLess(late.onset, b.onset)
        self.assertGreater(late.cutoff, b.cutoff)
        group = [r for r in self.practice if r["index"] == 29 and r["audio"]["passed"]]
        selected = next(r for r in group if r["selected"])
        straight = next(r for r in group if not r["bow"]["depth"])
        self.assertGreater(reward(selected["audio"]), reward(straight["audio"]))
        self.assertLess(reward(selected["audio"], 0), reward(straight["audio"], 0))
        self.assertTrue(
            any(r["bow"]["depth"] and r["bow"]["duration"] != 2 for r in self.final)
        )

    def test_control_retains_failed_audit(self):
        control = json.loads((ROOT / "evidence/solo-control.json").read_text())
        for key in ("score", "probes", "seed", "limit", "gate"):
            self.assertEqual(control[key], self.data[key])
        self.assertEqual(control["expression"], 0)
        self.assertFalse(control["passed"])
        self.assertIn("coverage_error", control)
        take = [r for r in control["rows"] if r["run"]]
        self.assertEqual(len(take), len(self.notes))
        self.assertTrue(all(r["audio"]["tone_passed"] for r in take))
        self.assertEqual({r["hand"]["wire"] for r in take}, set("GDA"))
        self.assertEqual(
            [r["index"] + 1 for r in take if not r["audio"]["passed"]],
            [30, 47, 62, 79, 94],
        )
        self.assertTrue(any(r["bow"]["depth"] for r in take))

    def test_failure_does_not_advance_bow_or_memory(self):
        player = Player(self.stations)
        failed = self.practice[0]["audio"]
        n = self.notes[0]
        self.assertFalse(failed["passed"])
        self.assertIsNone(player.choose(n.hz, n.duration, lambda *_: failed, limit=1))
        self.assertEqual(player.x, 0)
        self.assertIsNone(player.last)
        self.assertFalse(player.cache)

    def test_frozen_actions_reproduce_the_recording(self):
        rig = Violin()
        plan = []
        waves = []
        traces = []
        for r in self.final:
            fields = r["bow"].copy()
            action = PhraseGesture(**{**fields, "stroke": Stroke(**fields["stroke"])})
            wave, trace = rig.play(action)
            plan.append(action)
            waves.append(wave)
            traces.append(trace)
        verify_contacts(np.vstack(traces), plan)
        sr, reference = wavfile.read(ROOT / "docs/media/solo.wav")
        self.assertAlmostEqual(rig.d.time, len(reference) / sr, places=5)
        # Quantisation may differ by one LSB across math libraries.
        np.testing.assert_allclose(
            pcm(np.concatenate(waves)), reference, rtol=0, atol=1
        )

    def test_continuous_take_reaudited_from_pcm(self):
        path = ROOT / "docs/media/solo.wav"
        reports = audit(path, self.notes)
        self.assertTrue(all(r["passed"] for r in reports))
        self.assertEqual(sum(r["hits"] for r in reports), 2546)
        self.assertEqual(sum(r.get("vibrato", False) for r in reports), 6)
        self.assertEqual({r["hand"]["wire"] for r in self.final}, set("GDAE"))
        self.assertEqual({r["bow"]["finger"] for r in self.final}, {1, 2, 3, 4})
        sr, w = wavfile.read(path)
        pos = 0
        for n, a, r in zip(self.notes, reports, self.final, strict=True):
            end = pos + round(n.duration * sr)
            self.assertAlmostEqual(a["p95"], r["audio"]["p95"], places=5)
            self.assertNotIn("impact", r["event"])
            if "modulation" in r:
                heard, _ = listen_trial(w[pos:end], n)
                for k, v in r["modulation"].items():
                    self.assertAlmostEqual(heard[k], v, places=5)
            pos = end
        self.assertEqual(pos, sr * 96)

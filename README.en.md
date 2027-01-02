<div align="center">

# MonoBow

**How would a robot play a score with no fingering marks?**

MonoBow is a violin robot that learns by ear in MuJoCo. It starts with one open string, plays Twinkle, Twinkle, Little Star and then tackles Ode to Joy across all four strings. After each attempt, a heuristic learner uses the recording to refine the next movement. The final performance must pass in one continuous take.

[简体中文](README.md) · English

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)](pyproject.toml)
[![MuJoCo 4.2.0](https://img.shields.io/badge/MuJoCo-4.2.0-087F73?style=flat-square)](monobow/arm.xml)
[![MIT License](https://img.shields.io/badge/License-MIT-253441?style=flat-square)](LICENSE)

[Earlier Ode to Joy demo · 02:19.90](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex.mp4) · [Compare two bowings · 01:45.80](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/concert.mp4) · [Score-only performance · 01:37.80](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.mp4) · [Ode to Joy on four strings · 01:58.55](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/ode.mp4) · [Twinkle, Twinkle, Little Star · 01:22.95](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.mp4) · [Learning a melody · 01:03.05](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/melody.mp4) · [40 open-string rounds · 02:58.5](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4) · [Audio only](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/studio.mp3) · [Quick start](#quick-start) · [Results](#results-and-limits) · [Inspiration](#inspiration)

[![The robot reaches for a rotated bow with measured heading and posture selection](docs/media/recital-scan.jpg)](docs/media/recital-scan.jpg)

</div>

### Stage XVIII · Listening for recovery after a change in bow pressure

[Original 96-second take](docs/media/catch.wav) · [Continuous trace](evidence/catch-example.json) · [Matched trials](evidence/catch-training.json) · [Frozen policy](evidence/catch-policy.json) · [Development replay](evidence/catch-development.json) · [Held-out comparisons](evidence/catch-evaluation.json)

**94/94 without rehearsal. Whole passes rose from 19/64 to 23/64.** In 81013, the first new pass, both recordings match through the first 1732800 samples, 200 ms into note 72. Pitch had settled but fundamental energy fell from 16.20% to 13.01% while peak grip displacement reached 1.121 mm. The robot briefly eased and restored pressure while preserving contact position and bow travel. The note improved from 0/25 to 24/25 stable windows. The take improved from 93 to 94 accepted notes with 2545/2546 stable windows, 93/93 continuous transitions and zero unloaded finger-pad steps. A fresh simulation from pickup reproduced both files byte for byte.

| Matched scenes | XVII Stroke selection | XVIII Early correction |
|---|---:|---:|
| Whole passes / scheduled | 19/64 | 23/64 |
| Mechanical passes / completed | 64/64 | 64/64 |
| Accepted notes | 5946/6016 | 5954/6016 |
| Stable windows | 161671/162944 | 161843/162944 |
| Isolated misses / cascade starts | 68 / 1 | 60 / 1 |
| Weak early windows overall | 501/58624 | 437/58624 |
| Misses after pressure changes | 55/3606 | 48/3606 |
| Weak early windows after pressure changes | 410/34908 | 348/34908 |
| Weak first scored windows after pressure changes | 49 | 44 |
| Brief / other drops after pressure changes | 0 / 1 | 0 / 1 |

**Protecting accepted notes.** The controller kept 5944 of 5946 previous passes. It rescued 10 notes and lost 2, both new isolated misses. In 81017 note 72 would have recovered on its own. In 81047 note 93 failed 21 notes after the intervention. Grouping by the current note, the next two and later notes gives 8 / 1 / 1 gains and 1 / 0 / 1 losses. These distances describe timing only. Previously accepted notes gained 18 weak early windows. Five new whole passes came with one lost pass. Accepted counts improved in 10 scenes, tied in 52 and fell in 2.

**When to intervene.** Development used 79000–79031 and 80000–80031 including two rejected pickups. The robot tested 12 bounded pulses at each of 83 matched starts, 996 trials in total, choosing both following actions in the closed loop. The screen vetoed unsafe contact, lost passes and increases in early weak windows or drops on previously accepted notes or either successor. It grouped starts by contact conditions. The controller receives no scene ID or score index. Leaving out one entire scene at a time, the trend check allowed 10 interventions with 7 direct recoveries and 1 safety or quality veto. Without the trend check the only intervention failed screening. All four affected XVII development replays improved in aggregate from 370 to 373 accepted notes with no lost pass.

Existing commands take priority. The robot uses stability, fundamental share, pitch error, grip displacement, finger-pad force and bow load from the last three notes, current grip and the 180 and 200 ms sound frames. It keeps the original motion when the trend predicts 38% by scoring onset. Of 91 observations, 51 predicted recovery and 16 led to a pulse, all after pressure changes. Only one pulse survived screening. It eases pressure for 26 ms and ramps to 95 mN over 12 ms. Keeping the safety and trend checks, removing audio or touch from similarity, or comparing only the last note changed none of these 16 pulses. The same checks changed 24, 37 and 35 underlying stroke choices respectively.

**Scope.** Both arms ran the predeclared MuJoCo scenes 81000–81063 from pickup, calibrating on four open strings for half a second each. Each take ran once without retries. The original 24 kHz recordings face the existing 95% stability, 38% fundamental share and all other acoustic and mechanical gates. A change of at least 20 mN between nominal loads marks a pressure transition. Fixed XVII positions and each arm’s own positions yield identical counts. Early windows cover the first 200 ms of scoring, clipped to the note's scored interval. A drop crosses below 38% and counts as brief if it recovers within 120 ms by the end of scoring. Fewer notes began scoring below threshold. Brief drops did not decrease.

**Regression and reproduction.** All 35 new tests passed. The full suite of 440 retains the same 16 failures as XVII, comprising 10 exact floating-point comparisons on archived recordings and 6 earlier physical scenarios. Use the full checkout, Python 3.12, locked dependencies, LF endings and Bash. The player export also requires FFmpeg.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
root=run_xviii
for mode in continuation response; do
  python -m tools.catch_train --root "$root/pulse-training/$mode" --mode "$mode"
done
python -m tools.catch_fit --root "$root/pulse-training"
python -m tools.catch_check --root "$root/study/rows"
for mode in response catch; do
  python -m tools.catch_trial --root "$root/trial" --mode "$mode"
done
python -m tools.catch_report --root "$root/trial"
python -m tools.catch_view --root "$root/trial" --html "$root/listen.html"
python -m tools.catch_example
python -m tools.catch_example --repeat "$root/repeated"
python -m unittest discover -s tests -p test_catch.py -v
python -m unittest discover -s tests -v
```

### Stage XVII · Choosing the next stroke from three notes of sound and touch

[Original 96-second take](docs/media/response.wav) · [Continuous trace](evidence/response-example.json) · [Three-stroke branches](evidence/response-training.json) · [Frozen policy](evidence/response-policy.json) · [Development replay](evidence/response-development.json) · [Held-out comparisons](evidence/response-evaluation.json)

**94/94 on the first take in 8/32 scenes.** Scene 80002 was the first new whole pass relative to XVI with a recorded response. The three policies accepted 86 → 93 → 94 notes in that scene. The last take used 6 response changes, with 2546/2546 stable windows, 93/93 continuous transitions and 0 unloaded steps. An independent repeat from pickup reproduced both the recording and the command log byte for byte.

| Metric | XIV Confirmation | XVI Two protected successors | XVII Sensor feedback |
|---|---:|---:|---:|
| Whole passes / scheduled | 1/32 | 6/32 | 8/32 |
| Mechanical passes / completed | 28/30 | 28/30 | 28/30 |
| Accepted notes | 2703/2820 | 2767/2820 | 2782/2820 |
| Stable windows | 74418/76380 | 75602/76380 | 75767/76380 |
| All-pass three-note windows | 2451/2760 | 2615/2760 | 2654/2760 |
| Isolated misses / cascade starts | 72 / 25 | 44 / 5 | 33 / 3 |
| Weak early windows | 713/27480 | 344/27480 | 263/27480 |
| Misses after pressure changes | 86/1977 | 32/1977 | 28/1977 |
| Weak early windows after pressure changes | 599/19230 | 214/19230 | 217/19230 |
| Notes with an early fall after pressure changes | 11 | 5 | 3 |

**Preserving prior successes.** Relative to XVI, 2742/2767 previously accepted notes passed again. There were 40 recoveries and 25 regressions, including 23 new isolated misses. Accepted counts improved in 12 scenes, tied in 11 and fell in 7. Whole passes were gained in 5 scenes and lost in 3. Pass counts at notes 22, 48 and 72 changed from 29 / 30 / 24 to 29 / 30 / 22. Counting from the most recent response, recoveries at the intervention, on its next two notes and farther away numbered 7 / 5 / 28. Regressions numbered 1 / 2 / 22. Of those, 1 / 2 / 20 were new isolated misses. These distances describe where changes occurred without assigning cause.

**After pressure changes.** The table fixes the comparison at XIV transitions. Holding XVI transitions fixed instead, the weak-window count worsened from XVI to XVII, 204 → 213 out of 16590. There were 24 → 22 notes weak on entry, 0 → 0 falls below 38% recovering within 120 ms before scoring ended and 3 → 2 other falls. Each policy’s own transitions yielded 204/16590 → 203/16400 weak windows. Across the score, 124 → 98 notes dipped below a 45% fundamental energy share in sustain. The 45% margin and 120 ms interval serve only as diagnostics.

**Choosing the next movement.** 4832 alternatives started at 512 matched states from 79000–79031. Each branch changes the first action, then listens and replans twice. Losing a pass, adding weak frames or drops to either successor, poor grip or a blocked path vetoes the candidate. At least 30 distinct scenes are required. Earlier changes are preserved. Leave-one-scene-out selection gave 8 neighbours plus ties. The distance uses levels and changes in stability, fundamental share, pitch error, slip, pad force and bow pressure over the preceding three notes. Of 180 new actions taken, 9, 17 and 17 choices respectively changed on removing sound similarity, removing touch similarity or retaining just the last note. These are decision checks along observed histories. They cannot establish a whole-song gain from either channel.

**Full development replay.** The complete set of screened motions and a subset requiring direct recoveries in two distinct scenes retained 1 and 5 prior full passes and lost 20 and 21 prior accepted notes, respectively. Selection prioritised preserving whole passes, previously accepted notes and avoiding new isolated misses, in that order. The selected policy was the replicated subset. Development replays yielded 9 → 15 whole passes and 92 → 94 notes at 79019. Note 73 at 79019 had 8/8 stable windows in both variants. Using every option gave a level standard deviation of 1.244 dB, above the 1.2 dB limit. Requiring replication reduced it to 0.267 dB. All development replays are excluded from qualification.

**Qualification.** Scenes 80000–80031 used the same score, pickup conditions and four half-second open-string probes across the three policies. The performance runs straight through without rehearsal or rewind. Carry collisions stopped 80011 and 80013. Two completed takes, 80005 and 80025, failed the grip check. All four remain in the whole-pass denominator. The original gates require at least 95% stable windows and 38% fundamental share, with pitch, level, periodicity, timing, vibrato and mechanical checks intact. Pressure changes are at least 20 mN between nominal loads. Early windows cover the first 200 ms of scoring, truncated at the end of short notes. Isolated misses have no other miss within two notes on either side.

**Regression.** All 42 new tests passed. Of 405 tests, the same 16 as at XIV still fail. Ten compare historical audio metrics with exact floating-point equality and six cover earlier physical scenarios.

**Reproduction.** Use the complete repository with Python 3.12, locked dependencies, LF line endings and Bash. The listening page also requires FFmpeg.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
root=run_xvii
python -m tools.response_train --root "$root/train"
python -m tools.response_select --train "$root/train" --root "$root/study"
python -m tools.response_fit
for mode in control continuation response; do
  python -m tools.response_trial --root "$root/trial" --mode "$mode"
done
python -m tools.response_report --root "$root/trial"
python -m tools.response_view --root "$root/trial" --html "$root/listen.html"
python -m tools.response_example
python -m tools.response_example --repeat "$root/repeated"
python -m unittest discover -s tests -p test_response.py -v
python -m unittest discover -s tests -v
```

### Stage XVI · Protecting the next two notes

[Hear the original WAV](docs/media/continuation.wav) · [Commands and sensor readings](evidence/continuation-example.json) · [Three-note training](evidence/continuation-training.json) · [Frozen policy](evidence/continuation-policy.json) · [All 32 three-way comparisons](evidence/continuation-evaluation.json)

**94/94 without rehearsal in 9/32 scheduled scenes.** Scene 79002 is the earliest new pass relative to XIV with an executed continuation. The three controllers passed 89, 91 and 94 notes there. The continuous 96 seconds contain 8 interventions, 2546/2546 stable windows and 93/93 matched state transitions. Independent replay verified every command and identical PCM samples.

| Metric | XIV · Delayed | XV · Launch | XVI · Three notes |
|---|---:|---:|---:|
| Whole passes / scheduled | 2/32 | 0/32 | 9/32 |
| Mechanical passes / completed | 31/32 | 32/32 | 32/32 |
| Accepted notes | 2894/3008 | 2911/3008 | 2969/3008 |
| Stable windows | 79384/81472 | 79986/81472 | 80758/81472 |
| All-pass three-note windows | 2629/2944 | 2659/2944 | 2827/2944 |
| Isolated misses / cascade starts | 78 / 19 | 91 / 3 | 39 / 0 |
| Weak early windows | 705/29312 | 678/29312 | 245/29312 |
| Misses after pressure changes | 90/2115 | 75/2115 | 25/2115 |
| Weak early windows after pressure changes | 598/20574 | 603/20574 | 174/20574 |
| Notes crossing below threshold after pressure changes | 11 | 2 | 4 |

**Preservation.** Relative to XIV, 2859/2894 previously accepted notes stayed accepted. There were 110 recoveries and 35 regressions, including 35 new isolated misses. Across originally accepted positions, early weak windows fell by 3 at some positions and rose by 219 at others. Accepted counts rose in 25 scenes, tied in 6 and fell in 1 (two-sided paired sign test p = 8.047e-07). There were 8 new full passes and 1 lost passes. The previous full pass at 79019 missed notes 22 and 48 with this policy.

**Revisiting note 41.** Pass counts at notes 40, 41 and 42 in these fresh scenes were 32 / 0 / 32 under XV and 32 / 32 / 32 under XVI. Early weak windows at note 41 went from 256 to 0. Across the score, 91 notes recovered and 33 regressed relative to XV, including 33 new isolated misses. Individual differences can reflect earlier actions through the continuous hand and string state.

**Transient decay.** On the same positions, the number of already weak first windows went from 64 to 18. Early downward crossings that recovered within 120 ms before the scored region ended went from 2 to 1. Other crossings went from 9 to 3. Under each arm's own pressure commands, early weak windows were 598/20574 for XIV and 143/17690 for XVI. The 120 ms definition is diagnostic only.

**Three-note protection.** Offline training used 31 completed XV takes. From 930 starts, 3717 alternatives gave 3213 complete three-note branches without a lost pass or unsafe contact. Only the first command is replaced. The next two decisions use the branch's own sound and hand feedback. Leave-one-scene-out selection chose at least 30 nearby scenes. Any incomplete, unsafe or regressing neighbour vetoes a candidate. The player checks rack clearance and bow travel, acts for one note and updates from three notes of stability, fundamental energy, pitch, drift and contact force. It intervened 256 times. Removing sound similarity, removing hand similarity or keeping only one preceding note changed 0, 0 and 0 decisions on recorded histories. The same eight positions were selected in every scene. Across the full launch controller these checks changed 76, 11 and 2 decisions respectively. Decision checks cannot isolate causal effects on whole takes.

**Fixed qualification.** Offline learning uses the same score. Scenes 79000–79031 were held out. Four half-second open-string probes precede a single uninterrupted performance. All three arms completed all pickups and performances. The table uses positions with a pressure step of at least 20 mN under XIV. Minimum fundamental energy remains 38% and minimum stability 95%, with unchanged pitch, level, timing, vibrato, grip and joint criteria. Early windows cover the first 200 ms of scored sustain, clipped on short notes. Isolation uses a radius of two notes.

**Reproduction.** Use the full repository, locked dependencies, Python 3.12, LF and Bash with a fresh run directory. The listening page also requires FFmpeg. Windows discovery ran 363 tests. All 36 additions passed, with the same 16 earlier failure records. All 32 prior comparisons were independently verified again.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
root=run_xvi
python -m tools.continuation_train --root "$root/train"
python -m tools.continuation_fit --root "$root/train"
for mode in control launch continuation; do
    python -m tools.continuation_trial --root "$root/trial" --mode "$mode"
done
python -m tools.continuation_report --root "$root/trial"
python -m tools.continuation_example --export "$root/trial"
python -m tools.continuation_example --repeat "$root/repeat"
python -m tools.continuation_view --root "$root/trial" --html continuation.html
python -m unittest discover -s tests -v
```

### Stage XV · Stabilizing the attack after a pressure change

[Matched training](evidence/launch-training.json) · [Frozen policy](evidence/launch-policy.json) · [All 32 pairs](evidence/launch-evaluation.json)

**Neither controller reached 94/94.** Both peaked at 93/94. Fewer cascades came with more isolated misses and more weak windows after pressure changes. Adaptive launch remains an optional experiment.

[Matched post-hoc replay](evidence/launch-followup.json) selected the intervention with the most new successor misses, at note 40. With only this launch withdrawn, the controller continued to use fresh feedback for the next two notes in each of 31 scenes. Pass counts at notes 40–42 went from 31, 0, 31 to 29, 31, 31. A blanket rollback would harm two stable notes. These offline branches never count as qualifying takes.

| Metric | Delayed confirmation | Adaptive launch |
|---|---:|---:|
| Whole passes / scheduled | 0/32 | 0/32 |
| Mechanical passes / completed | 29/31 | 28/31 |
| Accepted notes | 2799/2914 | 2809/2914 |
| Stable windows | 77289/78926 | 77549/78926 |
| Weak early windows | 645/28396 | 656/28396 |
| Misses after pressure changes | 96/2043 | 89/2043 |
| Weak early windows after pressure changes | 580/19872 | 596/19872 |
| Notes crossing below threshold after pressure changes | 10 | 1 |
| Isolated misses / cascade starts | 84 / 16 | 101 / 2 |

Accepted notes increased in 10 scenes, tied in 10 and fell in 11 (two-sided paired sign test p = 1). At matching score positions 96 notes recovered and 86 regressed, including 85 new isolated misses. There were 0 new whole passes and 0 lost passes. The denominator retains 1 pickup rejection per arm. Earlier actions change the hand and string state, so individual differences can reflect upstream choices.

**Choosing the stroke.** In 24 previous performances each of 648 shared starting states had 10 candidate contact points, pressures, onsets, acceleration times and finger supports. Of those, 6,449 ran and 31 were unavailable. A candidate needs support from at least 16 scenes, no lost passes, safe grip and no increase in early weak windows or drops. The last three notes contribute stability, fundamental energy, pitch error, slip, finger load and peak bow force. The player checks rack clearance on the incoming path and conserves bow travel on the 1 ms control clock. It made 648 changes. Removing audio similarity, removing hand similarity or keeping just the last note changed 65, 15 and 6 launch choices on recorded histories. These are decision checks, without rolling out altered trajectories.

**Qualification.** Isolation requires no other miss within two notes on either side. A miss followed by another within two notes starts a cascade. The frozen comparison covers 78000–78031. Four half-second open-string calibration probes precede a single uninterrupted take. All recording, pitch, timing, grasp and joint gates are unchanged. Both arms use the positions where adjacent control pressures differ by at least 20 mN. We count windows below 38% fundamental energy in the first 200 ms of scored sustain, clipped to the scored region on short notes. A separate count identifies notes crossing from above to below the threshold.

**Reproduction.** Use the full checkout, locked dependencies, Python 3.12, LF and Bash, plus FFmpeg for the listening page. Full Windows discovery ran 327 tests. All 32 additions passed. The same 16 failure records remain. Regrading 10 older recordings reproduced all 784 verdicts and stable-window counts. Floating-point fields differed on 414 notes.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
root=run_xv
python -m tools.launch_train --root "$root/train"
python -m tools.launch_fit --root "$root/train"
for mode in control launch; do
    python -m tools.launch_trial --root "$root/trial" --mode "$mode"
done
python -m tools.launch_report --root "$root/trial"
python -m tools.launch_followup --root "$root/trial"
python -m tools.launch_view --root "$root/trial" --html launch.html
python -m unittest discover -s tests -v
```

### Stage XIV · Does a fading fundamental need immediate pressure correction?

[Matched trials](evidence/decay-training.json) · [Initial policy](evidence/decay-policy.json) · [64 pairs](evidence/decay-evaluation.json) · [Delayed confirmation](evidence/decay-confirm.json) · [24 new pairs](evidence/decay-confirmation.json)

**94/94 on a first take.** The initial policy passed 2/64 full performances versus 3/64 for the stage XIII revision. Successful scenes were 74001, 75020. In 2 of them the PCM was identical to the control. Delayed confirmation passed 1/24 in a separate study versus 1/24 for its controls. Each independent pickup was followed by four 0.5 s open-string probes and one continuous 96 s performance without practice, branching or rollback. Rejected pickups count as failed performances. Note comparisons require both takes to finish.

Rows compare the stage XIII revision to the initial policy in the first two blocks and to delayed confirmation in the last block. The latter was designed after the regression on 74008. The early interval covers the first 200 ms of scored sustain, capped at its end. Low frames fall below 38% fundamental energy. Drops count notes with a downward crossing. The stable-frame requirement remains 95%. Isolated errors and cascade starts retain their stage XIII definitions. New isolated errors were passing positions in the control.

| Scenes | Finished | Full passes | Accepted notes | Early low frames | Early drops | Isolated | Cascades | Mechanical passes | New isolated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 74000–74031 | 32 | 2 → 1 | 2879 → 2896 | 789 → 673 | 25 → 18 | 102 → 93 | 14 → 10 | 31 → 31 | 7 |
| 75000–75031 | 31 | 1 → 1 | 2797 → 2804 | 634 → 600 | 19 → 13 | 103 → 90 | 8 → 11 | 29 → 29 | 13 |
| 76000–76023 | 24 | 1 → 1 | 2176 → 2182 | 488 → 466 | 8 → 7 | 62 → 56 | 10 → 10 | 22 → 22 | 2 |

**Effects.** The initial policy intervened 23 times in 21 scenes. It recovered 50 positions and lost 26. In 74008 the control passed 94/94. After changing pressure on note 27, the experimental arm missed note 30. Delayed confirmation intervened 5 times in 5 scenes, canceling 4 of 7 pending corrections. It recovered 8 positions and lost 2. Continuous grip and string state mean that differences later in the score may be carryover effects. Both policies remain opt-in.

**Delayed confirmation limits.** Scene 76009 passed with identical PCM to the control. Of 24 scenes, 4 improved in accepted notes and 20 tied. Of the 5 notes with new interventions, 3 recovered and 2 stayed good. Newly isolated misses occurred on note 36 of 76000 and note 43 of 76023. Removing sound similarity, removing hand similarity or limiting history to one preceding note each changed 1 candidate selection on the observed histories. This diagnostic measures decision sensitivity only.

**Controller.** On 40 development scenes from stage XIII the original player reproduced 37 PCM recordings exactly and the same 3 pickup rejections. Each of 471 matched prefixes had 12 pressure and contact alternatives. History and grip checks retained 465 examples. Threshold selection left out whole scenes. Live comparison uses the last three notes of fundamental strength, stability, pitch, grip drift, pad force and bow pressure alongside the current microphone prefix. An intervention needs at least two matched recoveries with no losses of stable notes or unsafe contacts among local examples. Short notes are checked at 180 ms, weak long attacks at 200 ms and sustained decay at 300 ms. Delayed confirmation waits another 100 ms when a 300 ms candidate still has at least 43% fundamental energy. Continued decline, coherence and safe grip are required to proceed. The 43% threshold affects control only.

**Reproduction.** The Windows suite ran 295 tests. All 23 additions passed. The same 16 historical failures as in stage XIII remain. Use a fresh copy of the full repository including historical media, pinned dependencies, Python 3.12, Bash and LF files. FFmpeg is needed for the viewer. Floating point replays may differ across platforms.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
root=run_xiv
python -m tools.decay_train --root "$root/train"
python -m tools.decay_fit --root "$root/train"
for mode in control decay; do
    python -m tools.decay_trial --root "$root/trial" --mode "$mode"
    python -m tools.decay_trial --root "$root/confirmed" --mode "$mode" --confirm
done
python -m tools.decay_report --root "$root/trial"
python -m tools.decay_report --root "$root/confirmed" --confirm
python -m tools.decay_view --root "$root/trial" --confirm "$root/confirmed" --html decay.html
python -m unittest discover -s tests -v
```

### Stage XIII · Does the fundamental hold after a pressure change?

[Training](evidence/fundamental-training.json) · [Initial policy](evidence/fundamental-policy.json) · [First trial](evidence/fundamental.json) · [Grip replays](evidence/fundamental-support.json) · [Sustain replays](evidence/fundamental-recovery.json) · [Revision](evidence/fundamental-revised.json) · [Test](evidence/fundamental-second.json) · [Replication](evidence/fundamental-validation.json) · [Extension](evidence/fundamental-extended.json) · [Single-arm qualification](evidence/fundamental-qualification.json)

**The best take passed 93/94 notes. The revision passed 0/40 complete performances.** Across 24 paired scenes, the revision passed 2,169/2,256 notes against 2,054 for the reference. Weak fundamental as the primary cause fell from 114 to 52 notes. Each take starts with pickup and four half-second open-string probes, followed by 96 seconds of continuous playing. The original 24 kHz PCM must meet the 38% fundamental floor and all other acoustic conditions in at least 95% of each note’s sustain windows. Articulation, vibrato and mechanical checks still apply. No rehearsal, forks or rollback during first takes.

Each row compares the Stage XI revision with the candidate in eight paired scenes. The first block informed revision B. The next two were specified at freeze. The fourth was added after seeing the second block, with the same frozen revision.

| Version and scenes | Passed / 752 | Weak fundamental | Cascade starts | Isolated misses | Intact triples / 736 | Mechanical passes / 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A · 69000–69007 | 663 → 714 | 65 → 18 | 17 → 3 | 57 → 32 | 502 → 626 | 8 → 2 |
| B · 70000–70007 | 683 → 722 | 43 → 20 | 11 → 4 | 50 → 22 | 548 → 653 | 6 → 8 |
| B · 71000–71007 | 678 → 729 | 41 → 14 | 23 → 4 | 36 → 16 | 554 → 673 | 7 → 8 |
| B · 72000–72007 | 693 → 718 | 30 → 18 | 9 → 3 | 43 → 28 | 573 → 638 | 7 → 7 |

**Counting errors.** A miss followed by another within two notes starts a cascade. An isolated miss has no other miss within two notes on either side. These counts cannot be added to obtain total misses. Triples overlap by two notes. B improved 20 scenes, tied two and worsened two. It recovered 185 positions and lost 70. Notes 53 and 89 passed in all paired B trials. Misses at note 14 rose from four to five, while note 86 still failed six times. One unloaded pad step at note 40 in 72000 failed the mechanical audit.

**Adaptive attacks.** Scenes 68000–68015 rotated acceleration and bridge contact, then two groups of four techniques. The last 3,008 of 6,016 development notes supplied the fit. The controller matches three-note score contexts by fingering, string and direction. It uses the last three notes’ microphone readings, pitch, stable windows, slip, finger pressure and peak bow force to rank techniques by current and downstream failures and fundamental margin. It changes load, acceleration and contact point. Compensation on the millisecond clock kept the difference in commanded end travel under 10⁻⁹ m at every position. Only the score and intended gestures are available ahead of time.

**Crossings and sustain.** Six A takes lost pad contact at note 71 or 80. Exact replays of eight initial performances compared six grip options at five gestures, for 240 branches. On 135 development states we compared six sustain corrections, for 810 branches. B listens again at 240 ms on long strokes and abstains if the fundamental is rising quickly or grip reserve is low. It intervened 59 times in the paired B trials. Holding the observed history fixed, removing acoustic or hand similarity changed 42 and 12 decisions respectively. Using only the most recent observation in the new ranking changed 11. These differences do not establish each input’s causal contribution to a whole performance.

**Single-arm qualification.** Of 16 B trials in 73000–73015, 13 completed all notes, 11 passed mechanics and three hit the rack during pickup. All count towards full-performance success. They are excluded from paired comparisons. Scenes 70005, 71003, 71007 and 73012 each passed 93/94. The sole misses were notes 25, 3, 14 and 30 respectively. The first, second and fourth missed the fundamental criterion. The third missed pitch. The controller remains opt-in. The audit checks collision bodies and joints, with no per-frame web mesh verification.

**Regression and reproduction.** Windows ran 272 tests. All 22 additions passed and the same 16 failure records remained from Stage XII, covering historical floating-point audio, pickup, grip and posture. Use a copy of the full repository, Python 3.12, pinned dependencies, LF, Bash and fresh output folders. Audio previews require FFmpeg.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
root=run_xiii
python -m tools.landing_train --out "$root/train"
python -m tools.landing_train --line --out "$root/contacts"
python -m tools.landing_train --shortlist 1 --out "$root/short"
python -m tools.landing_train --shortlist 2 --out "$root/extra"
python -m tools.fundamental_fit --root "$root"
python -m tools.fundamental_trial --root "$root/first" --first 69000
python -m tools.fundamental_report --root "$root/first" --first 69000
python -m tools.sustain_train --root "$root/sustain"
python -m tools.reserve_probe --root "$root/first" --out evidence/fundamental-support.json
python -m tools.recovery_fit --root "$root/sustain"
model=evidence/fundamental-revised.json
for trial in "70000 second" "71000 validation" "72000 extended"; do
    read -r first name <<< "$trial"
    python -m tools.fundamental_trial --root "$root/$name" --first "$first" --model "$model"
    python -m tools.fundamental_report --root "$root/$name" --first "$first" --model "$model" --report "evidence/fundamental-$name.json"
done
python -m tools.field_audit --mode debut --clear-rack --profile evidence/adaptation-profile.json --policy evidence/selection-policy.json --tone evidence/resonance-policy.json --debut evidence/debut-revised.json --phrase evidence/phrase-policy.json --traction evidence/traction-policy.json --settle --coordination "$model" --first 73000 --count 16 --jobs 16 --out "$root/qualification"
python -m tools.qualification --root "$root/qualification"
python -m tools.fundamental_report --root "$root/extended" --first 72000 --model "$model" --report evidence/fundamental-extended.json --prior evidence/fundamental.json --prior-root "$root/first" --second evidence/fundamental-second.json --second-root "$root/second" --validation evidence/fundamental-validation.json --validation-root "$root/validation" --solo "$root/qualification" --html MonoBow-Fundamental.html
python -m unittest discover -s tests -v
```

### Stage XII · Can a pressure change push a miss into the next stroke?

[Training](evidence/coordination-training.json) · [Initial policy](evidence/coordination-policy.json) · [First trial](evidence/coordination.json) · [Confirmation](evidence/coordination-confirm.json) · [Grip protection](evidence/coordination-guard.json) · [Screened policy](evidence/coordination-screen.json) · [Final trial](evidence/coordination-final.json)

**The best of 24 candidate first takes reached 91/94 notes. No take passed the full score.** Each performance started with an independent randomized bow pickup, four 0.5-second open-string probes and 96 seconds of continuous playing. No rehearsal, branching or rollback during evaluation. All notes and the mechanical audit must still pass. The new controller remains optional. Arrows compare the revised Stage XI baseline with the candidate on identical scenes.

| Scenes and version | Notes / 564 | Intact triples / 552 | Cascades | Unloaded pad steps | Best candidate / 94 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 64000–64005 · A | 521 → 514 | 436 → 419 | 6 → 8 | 0 → 1 | 89 |
| 65000–65005 · A | 508 → 520 | 395 → 431 | 7 → 7 | 0 → 0 | 90 |
| 66000–66005 · B | 513 → 508 | 413 → 405 | 10 → 12 | 0 → 0 | 91 |
| 67000–67005 · C | 513 → 503 | 422 → 386 | 14 → 11 | 2 → 0 | 86 |

Triples start one note apart and overlap. A cascade is a failed note with at least one further failure within two notes. Scattered misses also interrupt successful runs. C had 3 fewer cascades but lost 36 intact triples. Notes 11–13 all passed in 4 scenes, up from 3, while weak fundamentals rose from 25 to 39 across the score. The cascade count alone can overstate the benefit.

**Decisions.** The two Stage XI trials identified 16 recurring trouble spots. In 63000–63013, four attack and sustain profiles were compared at 224 matched starting states for 896 development branches. Each branch continued through two notes after the last modification. Grip checks left 211 groups. Parameter selection held out entire scenes. The online controller matches up to four completed notes of recorded sound, slip, minimum pad load and peak pressure to the upcoming score and planned gestures. It estimates gains, new misses and intact spans over 3–5 notes. It updates the adjustment on each attack and cancels pending actions if grip reserve drops.

**Revisions.** Both A batches used one frozen policy. B tightened the limit on predicted downstream losses and sustained little-finger support into long reversals with low pad reserve. A separate 64001 retest improved from 82 to 89 accepted notes and restored minimum pad load on note 79 to 0.364 N. The original control had 90 notes. The table excludes the retest. C keeps the grip guard and relaxes the per-successor prediction limit for actions that helped with no new losses in at least four replays in each A batch. Two action types survived. Matching uses score and gesture features. Only 67000–67005 are fresh for C. The other three batches informed development or diagnosis.

**Post-hoc replays.** [First trial](evidence/coordination-probe.json) · [Confirmation](evidence/coordination-probe-confirm.json) · [Grip protection](evidence/coordination-probe-guard.json) · [Final trial](evidence/coordination-probe-final.json). The replay checks boundary states, commands and raw PCM against the original. It suppresses one decision at a time while leaving subsequent feedback active. Of 70 local comparisons across the first two batches, 4 recovered the initial note at the expense of a later note. Overlapping windows cannot be summed into a full-score gain. All 558 boundaries in the final candidate batch were continuous. Across 2,354,200 steps including pickup, slip peaked at 1.875 mm and minimum pad load was 0.100 N. The mechanical audit covers simulation collision shapes and joints. It does not inspect every frame of the web mesh.

**Final checks.** In 16 local replays C recovered 1 note and lost 7. On fixed histories, disabling only sound matching changed 4 choices and disabling only hand matching changed none. Hand measurements still control the strength of adjustments and safety vetoes. These results do not establish a benefit from matching hand histories. The full suite ran 250 tests. All 17 new tests passed and the same 16 failure records remained as in Stage XI, covering historical floating-point data, pickup, grasp and posture reproduction.

**Reproduction.** Use Python 3.12, pinned dependencies, LF line endings, Bash and fresh output directories. Run these commands in a copy as they regenerate training and evaluation files. Audio export requires FFmpeg. Numerical differences across machines can affect exact replay.

```bash
python -m tools.coordination_train --out run_xii/train --jobs 14
python -m tools.coordination_fit --from-runs run_xii/train
shared="--mode debut --clear-rack --profile evidence/adaptation-profile.json --policy evidence/selection-policy.json --tone evidence/resonance-policy.json --debut evidence/debut-revised.json --phrase evidence/phrase-policy.json --traction evidence/traction-policy.json --settle --count 6 --jobs 6"
for item in "64000 run_xii" "65000 run_confirm" "66000 run_guard" "67000 run_screen"; do
    read -r first root <<< "$item"
    policy=evidence/coordination-policy.json
    flag=""
    audit=""
    suffix=""
    if [ "$first" = 65000 ]; then suffix=-confirm; fi
    if [ "$first" = 66000 ]; then suffix=-guard; flag=--protect; fi
    if [ "$first" = 67000 ]; then
        python -m tools.coordination_screen
        suffix=-final
        policy=evidence/coordination-screen.json
        flag=--protect
        audit=--screened
    fi
    python -m tools.field_audit $shared --first "$first" --out "$root/control"
    python -m tools.field_audit $shared --first "$first" --coordination "$policy" $flag --out "$root/coordination"
    python -m tools.coordination_report --root "$root" --first "$first" $flag $audit --report "evidence/coordination$suffix.json"
    python -m tools.coordination_probe --root "$root" --first "$first" --out "evidence/coordination-probe$suffix.json"
done
python -m tools.coordination_report --sound run_xii --confirm-root run_confirm --guard-root run_guard --screen-root run_screen --html MonoBow-Coordination.html
```

### Stage XI · Can the robot recover a weak note mid-stroke?

[Paired training](evidence/traction-training.json) · [Frozen policy](evidence/traction-policy.json) · [Initial comparison](evidence/traction.json) · [Independent confirmation](evidence/traction-confirm.json) · [Note 11 replay](evidence/traction-probe.json)

**The revision gained 4 notes and 109 stable windows in six fresh scenes. No performance passed in full.** Each experiment used its own matched Stage X control. Each arm picked up the bow independently, sounded four open strings for 0.5 seconds each and played continuously for 96 seconds. No branching, rollback or rehearsal during the take. Acceptance still requires all 94 notes and the full mechanical audit. Each arrow runs from the paired control to the candidate.

| Scenes and version | Accepted notes (of 564) | Stable windows (of 15,276) | Best candidate take | Unloaded pad steps | Full passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 61000–61005 initial | 512 → 513 | 14,538 → 14,449 | 91/94 | 0 → 1 | 0/6 → 0/6 |
| 62000–62005 revised | 509 → 513 | 14,310 → 14,419 | 88/94 | 0 → 0 | 0/6 → 0/6 |

**From sound to pressure.** On scenes 60000–60007 the learner compared 8 actions at each of 109 attacks. All 872 development branches had to match the first 200 ms of audio and the final bow travel. The three-note planner remains active during play. At 200 ms, the robot uses the fundamental energy fraction heard so far, string, planned contact point and grip reserve to decide whether to briefly unload and adjust speed and contact point. Opposing speed changes preserve travel. From 280 to 440 ms it checks the sound every 20 ms. Each pressure change is limited to 0.012 N and trimming stops at 1.5 mm of slip.

**Preparing a crossing.** In scene 61005 a pad unloaded for one step just as note 31 began. The revision narrows the set of eligible attacks and, for loaded reversals with support on the next stroke, eases the grip toward the next hold over the last 74 ms. A separate retest of 61005 went from 80 to 87 accepted notes with a minimum pad load of 0.419 N on note 31. Both experiments exclude this retest.

**Independent confirmation.** Four scenes improved. Scene 62005 rose from 81 to 88 notes. Scenes 62000 and 62002 each lost 4. At matched score positions, 33 notes recovered and 29 regressed. The revision made 31 interventions and 90 pressure trims. Failures comprised 26 weak fundamentals, 22 unstable tones, 2 pitch errors and 1 timing error. The audit checked raw recordings, controller commands and both motion and acoustic state across all 558 transitions. Across 2,359,800 steps including pickup, peak slip reached 1.949 mm and minimum pad load was 0.119 N. Mechanical checks covered simulation collision shapes and joints. The web mesh was not checked frame by frame. Enable the experimental revision with both `--traction` and `--settle`.

**Why did note 11 regress?** After evaluation, the first 13 notes of all six scenes reproduced exactly in waveform and boundary state. Starting at either note 10 or 11, a replay disabled the phrase pressure change, mid-stroke correction or both on that note alone, then played two more with normal feedback. Disabling mid-stroke correction on note 11 alone rescued none of the four regressions. Cancelling its initial pressure reduction recovered note 11 in 62002 and 62003, but note 13 then lost its fundamental in 62002. These diagnostic branches illustrate the cost of looking only at the immediate result.

**Reproduction.** Use Python 3.12, pinned dependencies, Bash, LF line endings and fresh output directories. Skip the first two lines to keep the frozen training data and policy. Audio export requires FFmpeg. The Windows suite ran 233 tests. The 10 new tests passed. The 16 remaining failure records were also present before these changes and include historical floating-point audio comparisons, pickup, grip and posture reproduction.

```bash
python -m tools.traction_fit --out run_xi/training --jobs 8
python -m tools.traction_fit --from-runs run_xi/training
shared="--mode debut --clear-rack --profile evidence/adaptation-profile.json --policy evidence/selection-policy.json --tone evidence/resonance-policy.json --debut evidence/debut-revised.json --phrase evidence/phrase-policy.json --count 6 --jobs 6"
python -m tools.field_audit $shared --first 61000 --out run_xi/control
python -m tools.field_audit $shared --first 61000 --traction evidence/traction-policy.json --out run_xi/traction
python -m tools.traction_report --root run_xi
python -m tools.field_audit $shared --first 62000 --out run_confirm/control
python -m tools.field_audit $shared --first 62000 --traction evidence/traction-policy.json --settle --out run_confirm/traction
python -m tools.traction_report --root run_confirm --first 62000 --settle --prior-root run_xi --html MonoBow-Traction.html
python -m tools.traction_probe --root run_confirm --out run_confirm/diagnosis.json --jobs 6
```

### Stage X · What does the next stroke inherit?

[Three-note trials](evidence/phrase-training.json) · [Frozen policy](evidence/phrase-policy.json) · [Full performances](evidence/phrase.json)

**The best first take passed 89/94 notes. 0/6 takes met the full standard.** Both policies picked up a randomly placed bow in each of six new scenes (59000–59005), used the same clearance planner and received four independent 0.5-second open-string probes. Each take lasted 96 seconds without rehearsal. All 94 notes must meet the pitch, tone, rhythm, vibrato and grip requirements, and the complete performance must pass the mechanical checks.

| Policy | Notes passed | Finished | Certified | Steps with unloaded pads |
| --- | ---: | ---: | ---: | ---: |
| Revised pressure with rack clearance | 504/564 | 6/6 | 0/6 | 0 |
| Cross-note feedback | 509/564 | 6/6 | 0/6 | 0 |

**Five more notes passed, while the sustained sound lost stability.** Five scenes improved and scene 59003 dropped from 90 to 80 notes. Stable windows fell from 14,418/15,276 to 14,261/15,276. The new runs had 38 weak fundamentals, 16 unstable tones and one pitch error. Note 57 failed in four scenes. The cross-note policy remains opt-in with `--phrase`.

**Training.** In six development scenes (58000–58005), we selected 18 difficult transitions. Starting from the same state, the robot played three consecutive notes with normal, lower or higher pressure on the first stroke only. Two of the 108 windows had unsafe preceding grips. We retained those records and estimated action values from the other 106. Calibration held out one scene at a time. Scores from overlapping windows were used only for training.

**Playing.** The controller remembers up to three previous notes, including stable window share, fundamental energy, pitch error, slip at the frog, minimum finger load and peak bow force. It matches the current and next two planned gestures against training examples, compares the total estimated gain, then executes one stroke and reevaluates. Sparse evidence or inadequate grip reserve keeps the original action. There are no simulation branches, retries or future recordings during performance. The existing 20 ms listening loop stays active.

**How far did changes carry?** Among 33 pressure changes, 11 notes recovered and 4 regressed. Grouping by the most recent change, 4 recovered and 7 regressed within the next two notes. Farther away, 28 recovered and 27 regressed. These paired outcomes cannot identify which earlier stroke caused a change. Recomputing decisions with the same recorded history changed 16 choices without acoustic matching, 5 without hand matching and 18 with a one-note horizon. These counts describe choices only.

**Continuity.** The new runs checked movement and hand state, four string delay lines and body filters at 558 note boundaries. Across 2,355,600 physics steps including pickup, the minimum margin for 44 hinges was 0.512°, maximum slip was 1.889 mm and minimum pad force was 0.0965 N. Checks cover MuJoCo collision shapes, joint limits and flexion directions. Web meshes were not inspected frame by frame.

Run `python -m tools.phrase_report --html run_x.html` for a silent comparison. To reproduce the runs, use fresh directories and FFmpeg. The first two commands regenerate the training evidence and policy. Skip them to use the frozen files. The final command checks microphone feedback, scores, pressure decisions and travel against the recordings and sensor logs, then builds the audio comparison.

```bash
python -m tools.phrase_fit --out run_x/training --jobs 4
python -m tools.phrase_fit --from-runs run_x/training
shared="--mode debut --clear-rack --profile evidence/adaptation-profile.json --policy evidence/selection-policy.json --tone evidence/resonance-policy.json --debut evidence/debut-revised.json --first 59000 --count 6 --jobs 4"
python -m tools.field_audit $shared --out run_x/control
python -m tools.field_audit $shared --phrase evidence/phrase-policy.json --out run_x/debut
python -m tools.phrase_report --root run_x --report run_x/results.json --sound --html run_x/comparison.html
```

### Stage IX · Can the robot perform with an unfamiliar bow on the first try?

[First comparison](evidence/debut.json) · [Attack screening](evidence/debut-training.json) · [Revised policy](evidence/debut-revised.json) · [Independent confirmation](evidence/debut-confirm.json) · [Rack clearance retest](evidence/debut-clearance.json)

**It still struggles to finish without mistakes.** In each scene the robot scans for a randomly placed bow and picks it up. Each open string gets a single 0.5-second probe, independently starting from the same post-pickup state. The two policies receive identical measurements. The performance has no retries, previews of future notes, scene ID or knowledge of the disturbance time. Certification still requires all 94 notes to pass in one continuous 96-second take.

| Scenes | Policy | Notes passed | Finished | Certified | Steps with unloaded pads |
| --- | --- | ---: | ---: | ---: | ---: |
| 57000–57005 | Stage VIII with slip guard | 506/564 | 6/6 | 0/6 | 3 |
| 57000–57005 | First revision | 494/564 | 6/6 | 0/6 | 6 |
| 58000–58005 | Stage VIII with slip guard | 418/564 | 5/6 | 0/6 | 1 |
| 58000–58005 | Second revision | 416/564 | 5/6 | 0/6 | 0 |

**Why did the first revision lose ground?** Failures in 56000–56005 identified 25 attack patterns. A reduced string model tested each pressure and contact point under 16 perturbations, ranking fundamental energy, pitch, level and coherence around 300 ms. The 24 candidates that advanced to full simulation passed only 476/564 notes together. All six runs had grip problems. Screening the measured outcomes retained four attack rules. The controller also prepared its grip during release and tracked pitch through vibrato. On fresh instruments, 28 notes recovered and 40 regressed. A short acoustic forecast cannot guarantee a steady sustain, and each stroke changes the starting state of the hand and string for the next one.

**Independent confirmation.** We moved the first comparison into development. The revision keeps the original attack position and transfers pressure only for recurring failures, using pressures demonstrated in at least two certified scenes. It extends wrist rotation time for a crossing with repeated contact loss. In fresh scenes 25 notes recovered and 27 regressed. Across five uninterrupted revised performances we checked 1,958,800 physics steps. The smallest joint margin across 44 hinges was 0.512° and maximum slip at the frog was 1.794 mm. There were 31 weak fundamentals, 22 unstable tones, two pitch errors and one timing error. The earlier policy remains the reference. These results do not establish better first-take accuracy.

**Collision and separate retest.** Both first takes in 58003 stopped at 2.7615 seconds when the right forearm hit the saddle. Independent replay verified the first two note verdicts and collision record. The remaining 92 notes stay in the denominator. Using the scanned rack, the planner estimates forearm clearance across the score and searches elbow postures and contact positions. All four swivel budgets avoided the collision and finished 94 notes, with 82, 79, 77 and 75 notes passing respectively. All four had brief losses of fingertip contact. The preview prioritises a secure grip, then the number of passing notes. The selected take passed 77/94 notes with 2 steps of pad unloading and 5.96 mm of minimum predicted clearance. These same-scene retests leave the first-take verdict unchanged. Mechanical checks cover MuJoCo collision geometry, joint limits and flexion directions. The web meshes were not verified frame by frame.

For a silent comparison run `python -m tools.debut_report --revised --html run_ix.html`. Full reproduction requires FFmpeg and fresh output directories. The commands verify policies against frozen repository records and report the retest separately.

```bash
python -m tools.debut_fit --out run_ix_search.json
shared="--profile evidence/adaptation-profile.json --policy evidence/selection-policy.json --tone evidence/resonance-policy.json"
python -m tools.field_audit $shared --mode debut-train --debut run_ix_search.json --first 56000 --count 6 --out run_ix/pilot
python -m tools.debut_fit --candidate run_ix_search.json --pilot run_ix/pilot --training run_ix/training.json --out run_ix/policy.json
python -m tools.field_audit $shared --mode resonant --guard-tone --first 57000 --count 6 --out run_ix/control
python -m tools.field_audit $shared --mode debut --debut run_ix/policy.json --first 57000 --count 6 --out run_ix/debut
python -m tools.debut_report --root run_ix --report run_ix/first.json
python -m tools.debut_revision --out run_ix/revised.json
python -m tools.field_audit $shared --mode resonant --guard-tone --first 58000 --count 6 --out run_ix/confirm/control
python -m tools.field_audit $shared --mode debut --debut run_ix/revised.json --first 58000 --count 6 --out run_ix/confirm/debut
python -m tools.debut_report --root run_ix/confirm --revised --report run_ix/confirm.json --sound --html run_ix/comparison.html
for angle in 0.24 0 0.04 0.08; do
  python -m tools.field_audit $shared --mode debut --debut run_ix/revised.json --first 58003 --count 1 --clear-rack --swivel-limit "$angle" --out "run_ix/arm$angle"
done
python -m tools.stand_report run_ix/arm{0.24,0,0.04,0.08}/58003.json --out run_ix/clearance.json --recordings run_ix/confirm --html run_ix/retest.html
```

### Stage VIII · Can the robot rescue a note mid-stroke?

[Paired results](evidence/resonance.json) · [Branch trials](evidence/resonance-training.json) · [Frozen policy](evidence/resonance-policy.json) · [Tone controller](monobow/resonance.py) · [Vibrato tracking](monobow/intonation.py)

**Of 40 interventions, 13 rescued a note and one spoiled a passing note.** After each trigger, we replayed the note from its exact initial simulation state with just that intervention disabled. Audio and motion had to agree for the first 200 ms. Pitch and level feedback remained active. Four notes passed both ways and 22 failed both ways. The controller never saw the comparison.

The robot found 33 weak fundamentals in the first 35 notes of scenes 55000–55005 and tested nine motions per observation in MuJoCo. A candidate had to help at least two scenes, preserve passing notes and avoid mechanical failures. Only G and D qualified. For notes lasting at least one second, the controller looks at the most recent 40 ms at 200 ms. If pitch, level and coherence are reliable and the fundamental accounts for less than 33% on G or 35% on D, it briefly unloads the bow, shifts the contact point and applies opposite speed pulses to preserve stroke travel. The acceptance threshold remains 38%.

**Frozen evaluation on 56000–56005.** Each pair shared its randomized rack pose, material conditions and four probe readings. All 6 × 94 scheduled notes count, including scenes where rehearsal stopped before certification.

| Policy | First-take notes | Entire first takes | Rehearsed notes | Entire rehearsed takes |
| --- | ---: | ---: | ---: | ---: |
| Stage VII | 504/564 | 0/6 | 376/564 | 4/6 |
| Within-stroke feedback | 510/564 | 0/6 | 376/564 | 4/6 |

Across uninterrupted first takes, 37 score positions recovered and 31 regressed, a net gain of six. Earlier strokes change the hand and string state inherited by later notes. This explains why paired performances and isolated trials give different numbers. In the 4 scenes certified under both policies, rehearsal attempts went from 468 to 446, counting the first attempt on each note. The cap stayed at 32 per note. Certification requires a fresh pickup and 96 seconds of continuous playing.

**Separate follow-ups informed by these failures**

- The grip check vetoed 6 first-take interventions when slip in the first 200 ms reached 1.5 mm. The robot passed 513/564 notes. Grip failures went from 4 to 2 notes. Slip reaching 2 mm or any unloaded pad still disqualifies a note.
- The rehearsal controller subtracts expected vibrato from the measured pitch deviation. In scene 56005, note 30 went from 19.67 cents P95 on the first take to 10.51 cents after follow-up practice, retaining 5.75 Hz vibrato. In scene 56003 a pad unloaded 2.5 ms into note 54. The robot began adjusting grip 74 ms before the end of note 53, verified the pair together and passed the entire piece.
- Combined phase tracking and release preparation passed 6/6 scenes in 658 rehearsal attempts. Across certified performances we checked 2,355,800 steps and 44 hinges. Minimum joint-limit margin was 0.512°, maximum slip was 1.8868 mm and maximum allowed-contact overlap was 0.0264 mm. The audit covers MuJoCo collision geometry. Rendered meshes were not verified frame by frame.

Generate the silent viewer from archived data. Choose “救回” or “误干预” to compare fundamental energy curves and “复练中断” to inspect rejected attempts.

```bash
python -m tools.resonance_report evidence/resonance.json --html MonoBow-Resonance.html
```

<details>
<summary>Refit the policy, rerun the comparison and build an audible viewer</summary>

Run in Bash with fresh output directories. The first command reads 297 archived candidate trials. To simulate the development split again, replace `--training evidence/resonance-training.json` with `--simulate run_training --jobs 4`. Full-track previews require FFmpeg with libmp3lame. Isolated examples use the original WAV samples.

```bash
python -m tools.resonance_fit --training evidence/resonance-training.json --out chosen.json
base=(--profile evidence/adaptation-profile.json --policy evidence/selection-policy.json)
batch=(--first 56000 --count 6 --jobs 4)
for mode in selective selective-refine; do
  python -m tools.field_audit --mode "$mode" "${base[@]}" "${batch[@]}" --out "run_tone/$mode"
done
for mode in resonant resonant-refine; do
  python -m tools.field_audit --mode "$mode" "${base[@]}" "${batch[@]}" --tone chosen.json --out "run_tone/$mode"
done
python -m tools.field_audit --mode resonant "${base[@]}" "${batch[@]}" --tone chosen.json --guard-tone --out run_tone/guard
for seed in 56003 56005; do
  python -m tools.field_audit --mode resonant-refine "${base[@]}" --tone chosen.json --track-vibrato --first "$seed" --count 1 --out "run_tone/phase-$seed"
done
mkdir run_tone/supplement
cp run_tone/phase-*/* run_tone/supplement/
python -m tools.field_audit --mode resonant-refine "${base[@]}" "${batch[@]}" --tone chosen.json --track-vibrato --prepare-release --out run_tone/release
python -m tools.resonance_report run_tone --tone chosen.json --followup --supplement run_tone/supplement --out run_tone/report.json --html MonoBow-Resonance.html --sound run_tone
```

</details>

### Stage VII · Which movements carry over to a new bow?

[Paired notes](evidence/selection.json) · [Frozen policy](evidence/selection-policy.json) · [Action selection](monobow/selective.py) · [Independent reloads](evidence/selection-reloaded.json)

**The clearest gain was recovery at string crossings.** In scene 55003, note 48 passed all 25 sound windows, yet a fingertip unloaded 2 ms into the note. The robot changed grip force and finger balance on note 47 and checked both notes in sequence. Each took two trials. The previous policy exhausted its 32 trials on note 48.

| Policy | First take | After rehearsal | Full passes after rehearsal | Extra trials on the 4 common passes |
| --- | ---: | ---: | ---: | ---: |
| Stage VI | 491/564 | 376/564 | 4/6 | 147 |
| Selective transfer and cross-note recovery | 492/564 | 564/564 | 6/6 | 102 |

**First takes remain difficult.** We fitted the selector on the six paired Stage VI recordings, then froze it. Each pair in scenes 55000–55005 shared the same randomized pickup conditions and four open-string readings. The robot accepted 20 of 24 readings. The selector uses planned gestures, nominal incoming posture and those readings to adjust finger placement, bow pressure or crossing support. It cannot see the scene ID or future outcomes. Both first-take policies passed 0/6 full performances. Two scenes improved and four declined. Across all scenes 42 notes recovered and 41 regressed. Of 88 notes with changed commands, 18 recovered and 13 regressed. Earlier gestures can affect later notes through the continuous physical state.

**Rehearsal is a regression test on this batch.** We developed the cross-note repair after seeing the baseline stop in 55000 and 55003. Each attempt counts against the same 32-trial limit for its note. On scenes both methods passed, trials including the first attempt per note changed from 523 to 478. Excluding those first attempts, extra trials fell by 30.6%. Scene 55002 alone accounted for 33 fewer trials. Interrupted rehearsals never reached a formal take. Their scheduled notes remain in the denominator. Across all six scenes the new policy used 734 trials, at most 13 per note. Each certification started with a successful first pickup attempt and a continuous 96-second performance. Generalization of the rehearsal changes requires another batch.

**Mechanics and reloads.** The six certifications covered 2,358,400 simulation steps including pickup, with a minimum limit margin of 0.512° across 44 hinges, peak frog slip of 1.8698 mm and zero unloaded steps. Peak soft overlap at allowed contacts was 0.0271 mm. The audit covers MuJoCo collision geometry and excludes browser meshes. Reloading each saved skill set and picking up the bow again without calibration or rehearsal reproduced every per-note record and audio sample.

Build a silent viewer from the repository. Click the interrupted rehearsal shortcut to inspect note 48 and compare grip, slip and sound across candidate actions.

```bash
python -m tools.selection_report evidence/selection.json --html MonoBow-Selection.html
```

<details>
<summary>Refit, verify raw recordings, build the audio viewer and reload the skills</summary>

Use a new output directory. Audio previews require FFmpeg with libmp3lame. The last two steps require saved skills from six successful certifications.

```bash
python -m tools.selection_fit --out chosen.json
for mode in adapt refine; do
  python -m tools.field_audit --mode "$mode" --profile evidence/adaptation-profile.json --first 55000 --count 6 --jobs 4 --out "run_select/$mode"
done
for mode in selective selective-refine; do
  python -m tools.field_audit --mode "$mode" --profile evidence/adaptation-profile.json --policy chosen.json --first 55000 --count 6 --jobs 4 --out "run_select/$mode"
done
python -m tools.selection_report run_select --policy chosen.json --out run_select/report.json --html MonoBow-Selection.html --sound run_select
python -m tools.field_audit --mode retained --memory run_select/selective-refine --first 55000 --count 6 --jobs 4 --out run_select/retained
python -m tools.reload_audit run_select --reference selective-refine --first 55000 --count 6 --out run_select/reloaded.json
```

</details>

### Stage VI · How far do four open-string probes get us?

[Paired notes](evidence/adaptation.json) · [Frozen library](evidence/adaptation-profile.json) · [Gesture selection](evidence/adaptation-training.json) · [Probe selection](evidence/adaptation-calibration.json) · [Transfer policy](monobow/adapt.py)

Using the same Ode to Joy score, the robot identified recurring failures in the 30 earlier trials and selected gestures and probes across 3 of those environments. After freezing the policy, we ran paired tests on six unseen simulated scenes, 54000–54005. Each varies rack position and heading, bow mass and balance, rosin friction, hair contact stiffness, string tensions and range noise. Each take also includes one brief tension disturbance.

| Policy | Accepted notes | Rate | Median per-note P95 pitch error (cents) | Full passes |
| --- | ---: | ---: | ---: | ---: |
| Original gestures | 437/564 | 77.5% | 3.48 | 0/6 |
| Shared library with online feedback | 481/564 | 85.3% | 2.99 | 0/6 |
| First take with added calibration | 492/564 | 87.2% | 1.46 | 0/6 |
| Fresh pickup after calibration and rehearsal | 564/564 | 100.0% | 1.40 | 6/6 |

**The middle rows isolate calibration.** Four independent simulations start from the same post-pickup state and play one open string each for 0.5 seconds. The robot used 21 of 24 readings to adjust stopped notes and kept its original finger positions for the other strings. Calibration recovered 43 notes and introduced 32 new misses, a net change of +11 notes. The pitch statistic includes only notes with pitch estimates. Acceptance uses all scheduled notes.

**First takes and rehearsed takes have separate verdicts.** On calibrated first takes, pads lost load for 4 physics steps. A grip failure still disqualifies the entire take. Rehearsal used 747 simulated note trials including the initial attempts, with a limit of 32 per note. Each final test starts with a fresh pickup and runs for 96 seconds without resets. The listener rescored the original 24 kHz recordings. We checked joint limits, flexion and contact on the transfer runs, tracking 44 hinges at every physics step. The results cover this score and these simulated conditions only.

**Inspect a grip failure.** Click “定位握弓修正” to jump to note 80 in scene 54003. All 25/25 audio windows passed, but a finger pad lost load for one physics step. The first ten practice trials failed the grip check. Slowing the wrist roll and adjusting support worked on trial eleven. Across six final takes, peak slip stayed below 1.858 mm and the smallest joint margin was 0.512°. These checks cover the MuJoCo model and exclude the web meshes.

[Independent reload checks](evidence/adaptation-reloaded.json) cover all 6 scenes. The incoming bow positions for notes 29 and 61 differ by about 3.6 mm. Rounding to centimetres caused the old memory to select the wrong bow force in two scenes. New memories keep millimetre travel and the feedback mode without score indices. After loading each scene’s certified library and taking the bow again, the robot reproduced every note record and PCM sample with no probes or rehearsal. This measures repeatability under the same conditions.

Generate a silent viewer from the repository data. Select a scene, choose “试弓前后” and click “下个差异” to compare all four verdicts at a changed note.

```bash
python -m tools.adaptation_report evidence/adaptation.json --html MonoBow-Adaptation.html
```

<details>
<summary>Retrain the policy, verify recordings and embed audio previews</summary>

Optional retraining writes a new directory. To use the new library, replace both profile paths in the evaluation commands with `run_ensemble/frozen.json`.

```bash
python -m tools.ensemble --out run_ensemble
python -m tools.probe_fit --out run_ensemble/calibration.json
python -m tools.probe_fit --profile run_ensemble/profile.json --calibration run_ensemble/calibration.json --out run_ensemble/frozen.json
```

These commands use the shipped profile. Choose fresh output directories for each run. The last command checks every note against the original WAV and embeds previews using FFmpeg with libmp3lame. Switching takes preserves playback position.

```bash
python -m tools.field_audit --mode direct --first 54000 --count 6 --jobs 4 --out run_holdout/direct
for policy in uncalibrated adapt refine; do
  python -m tools.field_audit --mode "$policy" --profile evidence/adaptation-profile.json --first 54000 --count 6 --jobs 4 --out "run_holdout/$policy"
done
python -m tools.adaptation_report run_holdout --profile evidence/adaptation-profile.json --out run_holdout/report.json --html MonoBow-Adaptation.html --sound run_holdout
```

A fresh process loads the skill bank for each scene. The audit checks the PCM samples, every action and response, contact and joint summaries.

```bash
python -m tools.field_audit --mode retained --memory run_holdout/refine --first 54000 --count 6 --jobs 4 --out run_holdout/retained
python -m tools.reload_audit run_holdout --out run_holdout/reloaded.json
```

</details>

### Stage V · Can the robot play in tune with a different bow?

[Listen to the retrained take](docs/media/field.wav) · [30 paired trials](evidence/field.json) · [Original-condition recall](evidence/field-recall.json) · [Practice history](evidence/field-practice.json) · [Independent reload](evidence/field-retained.json)

**Listen to note 71.** In scene 53000 a brief change in string tension starts 71.05 seconds into the study, lowering the pitch by up to 18 cents. Playing this note in isolation from the same starting state with feedback disabled gives 18/25 stable windows and a P95 pitch error of 17.32 cents. With feedback enabled, the robot hears a flat note at 240 ms and moves its left fingertip by 1.58 mm. After two further adjustments, 25/25 windows pass and P95 falls to 10.50 cents. Build the offline viewer from the archived data, click “定位纠偏音” and press play.

```bash
python -m tools.field_report evidence/field.json --recording docs/media/field.wav --html MonoBow-Field.html
```

- **Memory** retrieves gestures by pitch, duration, bow position and the preceding action. It retains acoustic features, failure diagnoses and outcomes of repair strategies, without bar numbers, note indices or simulator snapshots. Under the original conditions, retrieval alone reproduces the Stage IV recording sample for sample across all 94 notes.
- **Practice** uses sound and pad contact to propose up to 32 trials per note on separate physics branches. When a fingertip unloads at the start of a string crossing, the learner can change the preceding grip. Both notes must pass on one branch. After 143 trials in scene 53000, the robot picked up the bow again and played continuously, then reloaded its saved skills for a second independent take. Both passed 94/94 with identical audio samples. The repeat used 14 adjustments on 11 notes, passed 2,546/2,546 stable windows and reached 1.978 mm of peak frog drift. A 4 kHz audit checked joint limits and flexion directions across 44 hinges and 391,800 pickup and performance steps.
- **Listening** uses the latest 40 ms of emitted sound at 20 ms intervals to adjust finger position or bow speed. Vibrato estimation spans a full modulation cycle. Each intervention also gets an isolated control trial with feedback off, starting from the same state. These branches never influence the performance or action selection.
- **Generalization** was tested on 30 paired layouts with identical disturbances. All 30 pickups succeeded on the first grasp, including one rescan. Direct reuse finished 30 takes and passed 2,092/2,820 notes. Experimental braking, unloading and re-engagement finished 27 takes and passed 1,839/2,820 notes. **Both scored 0/30 complete passes.** Among positions reached by both, 287 improved and 484 regressed. By primary failure diagnosis, weak fundamental energy dropped from 492 notes to 104 while timing failures rose from 27 to 486. Earlier commands can affect later notes. All failures remain in the report and unplayed notes earn no credit.
- **Safety follow-up** covers shoulder collisions in scenes 53004, 53010, 53012. Disabling abrupt braking, balancing speed changes during steady motion and replanning from measured travel let all 3 finish 94 notes. Acoustic or grip failures remained. Scene 53000 was used for development and its retrained results are reported separately. The physical hinge checks do not audit browser meshes.

Randomization covers the stationary rack pose, bow mass ±3%, mass distribution between shaft and frog, rosin friction, hair contact stiffness ±5%, four independent string tensions ±0.6% and range noise bounded by 10–40 μm. Each take includes one 0.46-second tension pulse. Contact stiffness approximates hair tension. The scanner still assumes known dimensions. The feedback clock is simulated and hardware latency is untested.

To rerun the simulation, build memory from Stage IV, then run the paired trials, practice and reload. Only `feedback` enables the experimental braking action associated with collisions. Use it only as a simulation control.

```bash
python -m monobow.memory evidence/recital.json --out field-skills.json
python -m tools.field_audit --mode recall --nominal --first 20270101 --count 1 --memory field-skills.json --out run_recall
python -m tools.field_audit --mode direct --jobs 4 --out run_direct
python -m tools.field_audit --mode feedback --jobs 4 --out run_feedback
python -m tools.field_audit --mode learn --first 53000 --count 1 --out run_field
python -m tools.field_audit --mode retained --contrast --first 53000 --count 1 --memory run_field/53000-skills.json --out run_retained
for seed in 53004 53010 53012; do
  python -m tools.field_audit --mode guarded --first "$seed" --count 1 --out "run_check_$seed"
done
python -m tools.field_report run_direct run_feedback \
  --practice run_field/53000.json --retained run_retained/53000.json --recording run_retained/53000.wav \
  --check run_check_53004/53004.json --check run_check_53010/53010.json --check run_check_53012/53012.json \
  --out field.json --html MonoBow-Field.html
```

### Stage IV · From a randomly placed bow to a complete Ode to Joy

[Playing view](docs/media/recital-stage.jpg) · [Listen to the full take](docs/media/recital.wav) · [Random pickup tests](evidence/random-racks.json) · [Practice log](evidence/recital.json) · [Joints and fingertips](evidence/recital-pads.json) · [Browser mesh audit](evidence/recital-geometry.json)

Open the generated `MonoBow-Recital.html` and click **最终演奏**. The robot locates and picks up the bow in 2.40 seconds, then plays for 96 seconds without a break. Select **学习过程** to inspect the sound and motion of each attempt. Click **自主取弓** to replay the scan and grasp.

- **Finding the bow.** The rack is translated by up to ±30, ±40 and ±20 mm along the three axes and rotated by up to ±35° in its plane. This draw gave (−29.26, +27.83, +6.39) mm and +23.75°. The controller estimated the frog position and heading from two depth views, evaluated 12 poses, chose one of 3 feasible poses and succeeded on the first attempt.
- **Learning the score again.** The robot retained its pickup skill and started with empty musical memory. After 22 calibration probes it tried 376 strokes. Audio rejected 272 and mechanical checks rejected another 10 that sounded correct. On note 54 the little finger lost load just 2.5 ms into a string change. The next trial shortened the grip rise from 12 ms to 2 ms. Near the slip limit the learner tried the current string first. On the final sustained note it narrowed vibrato in response to the measured pitch deviation.
- **Full take.** The frozen actions covered 24 bars and 42 string changes. **94/94 notes, 2,546/2,546 stability windows and 6/6 sustained vibratos passed.** The highest per-note P95 pitch error was 13.28 cents against a limit of 15. Independent replay matched all 2,304,000 recorded samples.
- **Mechanics.** Across 393,600 physics steps from pickup through performance, all 44 joints stayed within limits with at least 0.512° to spare. Both elbows and the fingers flexed in the expected direction. All five right fingertips remained loaded during play, with a minimum of 0.193 N. Peak frog drift was 1.815 mm against a 2 mm limit. Numerical overlap at allowed contacts peaked at about 0.0232 mm against a 0.060 mm limit.
- **Browser geometry.** The mesh audit covered 144 pickup frames and 61,035 practice and performance frames, including the left finger links and pads. No intersections were found among the tested pairs outside fitted joints and designated contacts. All 272 audio failures had shoulder contact, recoil, rebound and reset.

The full score was tested on this one randomized layout. Another 12 independent layouts all passed pickup on the first attempt and were tested for pickup only. The simulation assumes a stationary rack, known frog and support dimensions and noise-free depth readings. Keep `--random-rack` and omit its number to draw a fresh layout. The program prints and saves the seed.

```bash
python -m monobow.transfer --pickup evidence/acquisition.json --random-rack 20270101 --seed 17 --out run_random
python -m tools.orientation_audit evidence/acquisition.json --random-seeds 20270102 12 --out random-racks.json
python -m tools.pad_audit run_random/lesson.json run_random/performance.wav --mechanics --out recital-pads.json
npm ci --prefix tools
node tools/arm_audit.cjs run_random/MonoBow-Recital.html > recital-geometry.json
```

### Stage IV · Reading bow orientation and choosing a grasp

[Pickup view](docs/media/orient-scan.jpg) · [Playing view](docs/media/orient-stage.jpg) · [Heading and pickup tests](evidence/orientation.json) · [Note results](evidence/orient.json) · [Finger audit](evidence/orient-pads.json) · [Mesh audit](evidence/orient-geometry.json) · [Previous pickup](docs/media/seek-scan.jpg)

Open `MonoBow-Orient.html` and click **自主取弓**. The bow and rack have been rotated 25° in their plane. The panel shows the measured heading, feasible poses, chosen elbow swivel, lateral travel and grip force. Pickup took 2.35 seconds. After 28 practice attempts the robot played the opening four bars of Ode to Joy continuously. **15/15 notes and 433/433 stability windows passed**. Independent replay matched all 384,000 audio samples.

- **Heading.** The [scanner](monobow/depth.py) fits both long edges of the frog and looks for the shaft at either end to resolve the 180° ambiguity. It recognized 72/72 headings sampled every 5° around a full circle, with randomized translations.
- **Posture.** The [planner](monobow/orient.py) uses the previously learned pickup parameters and ranks 12 combinations by joint reserves, motion and forearm clearance. If all fail it examines 9 intermediate configurations. The −35° case needed this refinement. Two pairs of short lips keep the bow from slipping off the rack before the hand closes. The bow remains a free rigid body without a drive or weld.
- **Release.** Of 7 fixed headings and 12 randomized placements and headings, 18 passed on the first attempt. One touched the rack again after lifting. The simulator discarded that trial and retried with adjusted grip force, giving **19/19** successful pickups. Successful motions took 1.90–2.65 seconds excluding retries.

Pickup is limited to ±35° in the rack plane. The arm stops before reaching outside this range. The experiment uses known frog and rack dimensions and ideal range readings. This earlier 25° test covers the opening four bars. The 94-note performance in the next section used an unrotated rack.

```bash
python -m tools.orientation_audit evidence/acquisition.json --out orientation.json
python -m monobow.transfer --pickup evidence/acquisition.json --rack-yaw-deg 25 --rack-offset-mm 0 0 0 --score monobow/ode-opening.json --memory evidence/seek.json --seed 17 --out run_orient
python -m tools.pad_audit run_orient/lesson.json run_orient/performance.wav
npm ci --prefix tools
node tools/arm_audit.cjs run_orient/MonoBow-Orient.html
```

### Stage IV · Finding the bow and learning to pick it up

[Pickup close-up](docs/media/seek-rest.jpg) · [Recital view](docs/media/seek-stage.jpg) · [Training](evidence/acquisition.json) · [Held-out placements](evidence/acquisition-test.json) · [Boundary tests](evidence/acquisition-corners.json) · [Note checks](evidence/seek.json) · [Finger loads](evidence/seek-pads.json) · [Mesh audit](evidence/seek-geometry.json)

Open `MonoBow-Seek.html` and click **自主取弓**. The panel shows the wrist’s distance to the frog, its measured path and the load on the rack. Select rounds 1 and 2 to inspect a dropped bow and a collision, then compare their parameters with round 7. The animation replays the selected motion. After pickup, the panel switches back to the spectrogram and note feedback.

- **Find.** The [depth scanner](monobow/depth.py) recognizes the frog and stick from range measurements. The controller receives neither scene offsets nor object IDs. From a common park pose, the [reach controller](monobow/seek.py) generates motion from the observed target, learned parameters and wrist tracking error. It stops if detection fails, slows if blocked and waits for 60 ms of sustained contact on all five digits before lifting.
- **Lift.** Across 3 placements and 8 rounds, the [heuristic learner](monobow/acquire.py) adjusts when to finish lateral alignment, lift clearance, grip force and speed. Round 3 cleared all three placements first. Round 7 had the lowest cost. With those parameters frozen, **12/12** unseen placements passed in 1.80–1.90 seconds with less than 0.581 mm of drift after leaving the rack.
- **Clear the rack.** Before lifting, the planner predicts the gap between the forearm and the saddle using the observed frog position and known support geometry. It raises the lift in increments if the predicted gap falls below 3 mm. Two corners needed 20 mm of additional lift. **8/8** corners passed. Disabling the predictor reproduces a collision at the all-negative corner. With prediction enabled, MuJoCo measured a minimum gap of 3.53 mm there. Collision checks continue at 4 kHz throughout.
- **Play.** At another placement, the robot picked up the bow in 1.85 seconds, transferred 48 unordered strokes and made 188 practice attempts. The continuous 96-second Ode to Joy passed **94/94 notes and 2545/2546 stability windows**. All five digits stayed loaded across 384,000 performance steps. The mesh audit found no unintended intersections across 111 pickup frames and 28,380 practice and recital frames.

The simulation assumes known frog dimensions, a stationary rack, a fixed horizontal bow orientation and calibrated, noise-free depth measurements. Translation spans ±30, ±40 and ±20 mm along the three axes. The 12 random placements and 8 corners tested pickup only. The full recital used a separate placement. Recognition and motion generation use geometry. The four control parameters above are learned.

```bash
python -m monobow.acquire --out run_acquire --seed 17
python -m monobow.transfer --pickup run_acquire/skill.json --memory evidence/pickup.json --seed 17 --out run_seek
python -m tools.pad_audit run_seek/lesson.json run_seek/performance.wav
npm ci --prefix tools
node tools/arm_audit.cjs run_seek/MonoBow-Seek.html
```

Use `--pickup` without a file to train inline. Set the test scene with `--rack-offset-mm X Y Z`. The `--fixed-pickup` option below reproduces the archived baseline.

### Stage IV · Fixed-rack baseline and left-arm shifts

[Fixed-rack recital](docs/media/pickup-stage.jpg)

[Pickup close-up](docs/media/pickup-rest.jpg) · [Full Ode · 01:36](docs/media/pickup.wav) · [Every trial](evidence/pickup.json) · [Sample comparison](evidence/pickup-pads.json) · [Mesh audit](evidence/pickup-geometry.json) · [Motor interventions](evidence/pickup-ablation.json) · [Previous view](docs/media/steady-stage.jpg)

Open `MonoBow-Pickup.html` and select 取弓 (pick up the bow). The [right hand](monobow/pickup.py) starts 54 mm from the grip point. All five fingers bear load at about 0.42 s. The rack stops carrying the bow at about 0.50 s. The controller aborts the lift if the grasp fails. At 1.6 s the first stroke starts from the physical state left by pickup. The [left palm](monobow/reach.py) is rigidly attached to the wrist. Seven shoulder, elbow and wrist joints shift it through about 50 mm. Neither arm nor the bow uses a driven slide or a weld constraint.

**Select note 63 in practice mode.** Crossing from G to A, the robot lost finger pressure for 73 steps and passed 17/25 windows. Its second grip held, but the fundamental was too weak and 0/25 passed. It kept the grip and load distribution, raised the target bow force from 0.110 N to 0.154 N and passed 25/25. The [learner](monobow/transfer.py) chooses retries from the crossing angle, measured grip and recorded sound.

| Seed 17 | Trials | Audio failures | Crossings | Unloaded steps | Max drift at 4 kHz | Peak bow force | Continuous take | Windows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Bow between fingers, assisted shifts | 228 | 130 | 26 | 0 | 1.3807 mm | 0.704 N | 94/94 | 2546/2546 |
| Rack pickup, arm shifts | 191 | 91 | 28 | 0 | 1.6483 mm | 0.972 N | 94/94 | 2546/2546 |

This run transferred 51 unordered motions from the previous experiment, took 22 pitch probes and allowed up to 32 attempts per note. The two runs started with different experience. Drift and peak bow force increased and stayed below their respective limits of 2 mm and 1 N. The minimum individual finger load over 384,000 performance steps was 0.119 N. An independent replay matched all 2,304,000 audio samples.

Checks covered 96 pickup frames and 28,290 practice and performance frames. No unintended intersections or reversed bends were detected in the tested geometry. Maximum penetration at permitted contacts was 0.0264 mm against a 0.06 mm limit. Opening the right hand dropped the bow 4.22 mm in 30 ms. Disabling the left shoulder, elbow or wrist motors separately displaced the palm by 6.12, 0.60 and 1.40 mm over the same interval.

**Scope**　The rack position is known. Approach, finger closure and lift use a planned trajectory, inverse kinematics and contact checks. MuJoCo models the three support surfaces. The post and braces undergo visual mesh checks only. The learner adapts the performance note by note. Finding a bow placed at an unknown location remains untrained.

```bash
python -m monobow.transfer --fixed-pickup --memory evidence/steady.json --seed 17 --out run_pickup
python -m tools.free_audit --pickup
python -m tools.pad_audit run_pickup/lesson.json run_pickup/performance.wav
npm ci --prefix tools
node tools/arm_audit.cjs run_pickup/MonoBow-Pickup.html
```

### Stage IV · Can all five fingers stay in contact through a string crossing?

[Watch notes 79 and 80 · 00:12.15](docs/media/steady.mp4) · [Full Ode · 01:36](docs/media/steady.wav) · [Grip close-up](docs/media/steady-brace.jpg) · [Every trial](evidence/steady.json) · [Previous take at 4 kHz](evidence/free-pads.json) · [Mesh audit](evidence/steady-geometry.json)

**Watch note 80.** The first attempt passed the listening test, but at least one finger lost pressure for 5 simulation steps. The robot retried without a whip strike. It kept the same fourth finger on the A string and briefly tightened its right hand during the crossing. All five fingers stayed loaded on the second attempt and all 25 audio windows passed.

The [grip controller](monobow/steady.py) checks each finger every 0.25 ms. A single unloaded finger or 2 mm of drift at the frog disqualifies a motion. The learner can shift more load to the little finger, adjust where the bow meets the string or use spare time before the attack to extend a crossing by up to 12%. The extra squeeze fades within 160 ms. The final take used it on 31 notes.

| Same score, seed 17 | Trials | Audio failures | Crossings | Unloaded steps (4 kHz) | Max drift (1 kHz) | Peak bow force | Continuous take | Windows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Free bow](docs/media/free-stage.jpg) | 201 | 104 | 36 | 24 | 1.9765 mm | 0.967 N | 94/94 | 2546/2546 |
| All fingers loaded | 228 | 130 | 26 | 0 | 1.3806 mm | 0.704 N | 94/94 | 2546/2546 |

Both runs started with the same 60 transferred gestures, 22 listening probes and a limit of 32 trials per note. The new run took 27 more trials and reduced peak drift by about 30%. Over the 384,000 physics steps in the continuous 96-second take, the lowest individual finger force was 0.283 N and peak drift at 4 kHz was 1.3807 mm. The earlier take was simulated again at the same rate and matched its recording sample for sample.

The audit found no unintended intersections or reversed joints in the parts checked across 35,871 practice and recital frames. Peak contact penetration was 0.0304 mm against the unchanged 0.06 mm limit. The 31 g bow starts between the fingers. Inverse kinematics still drives the shoulder, elbow and wrist targets, and a mechanism assists left-hand shifts.

Open the generated `MonoBow-Steady.html` in a browser. Select 学习过程 (practice), choose note 80 on the score and click 握弓 (grip) for a close-up. Compare the two attempts in the list below. The last command requires the recording dependencies. Add `--full` to include the entire recital.

```bash
python -m monobow.transfer --steady --memory evidence/grip.json --seed 17 --out run_steady
python -m tools.pad_audit evidence/free.json docs/media/free.wav --out run_steady/baseline.json
npm ci --prefix tools
node tools/arm_audit.cjs run_steady/MonoBow-Steady.html
python -m tools.dashboard_film run_steady/MonoBow-Steady.html run_steady/frames --fps 20
```

### Stage IV · Can the hand hold a free bow?

[Watch the retry and recital excerpt · 00:20](docs/media/free.mp4) · [Full Ode · 01:36](docs/media/free.wav) · [Grip close-up](docs/media/free-close.jpg) · [Shoulder response](docs/media/free-reaction.jpg) · [Every trial](evidence/free.json) · [Mesh audit](evidence/free-geometry.json) · [Motor controls](evidence/free-ablation.json)

**Open the hand.** With a steady grip the bow moved 0.002 mm in 30 ms. Opening the fingers broke contact with all five pads and the bow fell 4.23 mm. Disabling the finger, wrist, elbow or shoulder motors separately displaced the bow by 1.33, 2.28, 0.97 and 3.36 mm respectively over the same interval.

The [free bow](monobow/freebow.py) has six degrees of freedom. We removed all four guide drives and the carriage. Gravity, finger contact and string forces act on the bow. Ten finger hinges and seven shoulder, elbow and wrist axes drive the right hand. A feedback controller corrects wrist height and finger posture as the frog slips. The learner uses recordings to choose grip force, finger loading, fingering, bow speed, contact point and timing. The controller uses measured simulator states and inverse kinematics. The 31 g rigid bow starts between pre-curled fingers, clear of the pads. The hand closes under gravity. Picking up a bow from a table and unassisted left-hand shifts are outside this experiment.

**Listen to note 6.** In the clip the first G4 attempt shown passes 13 of 25 windows. The robot reacts to the mistake, changes from finger 3 to 2, shifts its hand, lowers the grip target from 5.55 to 4.80 N and revises the attack. The retry passes all 25 windows. On note 91 an acoustically successful trial still failed both the force and slip checks.

| Seed | Prior gestures | Calibration probes | Auditions | Audio failures | String changes | Continuous take | Stable windows |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 17 | 60 | 22 | 201 | 104 | 36 | 94/94 | 2546/2546 |

The final take restarts from the initial state and executes the selected gestures over 96 seconds without retries. Local feedback stays active. Each note is rescored from the saved WAV. Across 384,000 physics steps the peak bow force was 0.967 N, minimum opposing force 2.977 N and maximum intended contact overlap 0.0304 mm (limit 0.060 mm). Of 96,000 samples at 1 kHz, 95,995 show all five pads loaded. The ring or little finger unloaded at five samples on notes 63 and 80. The thumb maintained opposition throughout. The maximum frog displacement was **1.9765 mm** on note 93, close to the 2 mm rejection threshold. The right elbow flexed from 44.3° to 117.4°. The mesh audit covers 30,780 playback frames, including practice and the separate recoil simulation. Across 23,854,500 pair checks on the monitored parts, we found no unintended intersections, floor crossings or joint hyperextension. The largest mismatch between the wrist and hand in playback was 0.070 mm. All 104 listening failures produced shoulder contact, recoil, rebound and reset.

After the quick start, use a new output directory. Open `MonoBow-Free.html` locally and select 握弓 for the close-up. The last command records the retry and the complete take using Chromium, EGL and FFmpeg on Linux. Omit `--full` for the short preview.

```bash
python -m monobow.transfer --free --memory evidence/grip.json --seed 17 --out run_free
python -m tools.free_audit --run run_free --out run_free/free-ablation.json
npm ci --prefix tools
node tools/arm_audit.cjs run_free/MonoBow-Free.html
python -m pip install -r tools/studio-requirements.txt
python -m playwright install chromium
python -m tools.screenshots run_free/MonoBow-Free.html
python -m tools.dashboard_film run_free/MonoBow-Free.html run_free/frames --full
```

### Stage IV · Skill transfer with the guide installed

[Listen to the guided Ode · 01:36](docs/media/grip.wav) · [Bow grip](docs/media/grip-close.jpg) · [Shoulder response](docs/media/grip-reaction.jpg) · [Every audition](evidence/grip.json) · [Mesh audit](evidence/grip-geometry.json)

**Listen to the first note.** The robot brought 58 individual bow strokes from the previous Ode. With the new contact grip, the first attempt missed every stable window. It left the fingering, bow speed and timing commands unchanged, raised target grip force from 4.80 N to 5.55 N and reduced the index finger’s share from 28% to 24.5%. All 25 windows passed on the second attempt. Select 握弓 to follow the frog and read each finger’s normal force.

**Try a new score.** The new continuous take produced 60 distinct actions. Each stores the target frequency, listening score and gesture parameters. Shuffling the recital rows produces the same library. The player looks up pitch and duration, then auditions each suggestion from the current physical state of the new piece. The [original four-bar interval study](monobow/intervals.json) includes two B4 notes of different lengths. That pitch never occurs in the Ode. Both notes required adjustments by ear.

| Same acceptance gates | Auditions | Audio failures | Continuous take | Stable windows | Peak bow force |
| --- | ---: | ---: | ---: | ---: | ---: |
| Relearning the Ode | 209 | 110 | 94/94 | 2546/2546 | 0.883 N |
| [New score, cold start](evidence/intervals-cold.json) · [Audio](docs/media/intervals-cold.wav) | 108 | 91 | 16/16 | 416/416 | 0.498 N |
| [New score, with memory](evidence/intervals-warm.json) · [Audio](docs/media/intervals-warm.wav) | 44 | 28 | 16/16 | 416/416 | 0.749 N |

Both new-score runs used seed 17 and a budget of 32 proposals per note. Counts exclude the same 26 calibration probes, infeasible inverse-kinematics proposals and the final take. The player selected a transferred action directly for 6 notes and needed 64 fewer auditions (59.3%). Peak bow force increased but stayed below 1 N. This result covers one short study and one seed. Each recording is a continuous performance from reset with frozen actions, checked note by note from the exported WAV.

**Physical scope.** The [right hand](monobow/grip.py) replaces the wrist-to-frog weld with two actuated hinges per finger. A guide still assists the bow and the left wrist remains attached to its shifting carriage. The simulator checks fingertip contact, peak digit force and bow force at 4 kHz, and relative wrist-to-frog displacement at 1 kHz. The Ode used all four strings with 29 crossings and passed vibrato on all 6 long notes. Over 384,000 steps the minimum opposing force was 1.264 N and peak digit force was 9.084 N. Maximum relative displacement was 0.678 mm. The largest allowed-contact overlap in the playing model measured 0.0251 mm against a 0.060 mm limit.

**Impact and recovery.** Each failed listening verdict triggers one strike. A [separate two-axis waist model](monobow/recoil.py) runs in the silent interval after the stroke. A 72 g effective tip mass hits the shoulder at a speed derived from the wind-up time. The instrument, arms and torso share a lumped inertia. The response is excluded from audio grading. The model omits full flexible-whip dynamics and whole-body balance during playing. Across 31,275 frames of Ode practice and performance, the audit found no unexpected intersections in the tested pairs or floor crossings. All 110 audio failures produced a shoulder contact, recoil, rebound and reset. Minimum bow clearance during recoil was 19.0 mm. The [audit script](tools/arm_audit.cjs) lists the tested pairs.

Install the dependencies in Quick start, then run the following commands. Each output directory contains a standalone `MonoBow-Grip.html` for practice and recital playback. Use fresh directories on subsequent runs.

```bash
python -m monobow.transfer --out run_grip --memory evidence/dual-v2.json --seed 17
python -m monobow.transfer --out run_cold --score monobow/intervals.json --seed 17
python -m monobow.transfer --out run_warm --score monobow/intervals.json --memory run_grip/skills.json --seed 17
npm ci --prefix tools
node tools/arm_audit.cjs run_grip/MonoBow-Grip.html
python -m tools.screenshots run_grip/MonoBow-Grip.html
```

### Stage III · A lighter bow landing

[Watch the correction on note 31 and a performance excerpt · 00:12.00](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual-v2.mp4) · [Full 96-second take](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual-v2.wav) · [Practice and recital log](evidence/dual-v2.json) · [Controlled comparison](evidence/landing-comparison.json) · [Frame audit](evidence/dual-v2-geometry.json)

Listen to the start of the clip. The fundamental of note 31 is weak. The whip sounds after the stroke ends and the recording fails its check. The robot changes bow speed and contact point to separate the new attack from the preceding note’s decay. Trial 316 passes. The clip then cuts to seconds 74–82 of the continuous performance. Drag the force curve in the viewer or click “定位峰值” to revisit the highest load so far in the current note. Practice curves show 100 Hz samples. Candidate peak checks and the full performance use 4 kHz data.

| Side view | Fingertips |
| :---: | :---: |
| [![Bowing and shifting with both arms](docs/media/dual-v2-side.jpg)](docs/media/dual-v2-side.jpg) | [![Pressing and lifting the left fingers](docs/media/dual-v2-fingers.jpg)](docs/media/dual-v2-fingers.jpg) |

[Bridge close-up](docs/media/dual-v2.jpg) · [Supporting thumb](docs/media/dual-v2-thumb.jpg) · [Shoulder contact](docs/media/dual-v2-wide.jpg) · [Recoil after contact](docs/media/dual-v2-reaction.jpg)

**Replay the response**　After a failed audio check, click “回看挥鞭” to watch the robot stop, glance over, react to contact, rebound and settle. Shift-click to pause at contact. Bridge and finger close-ups temporarily cut to a wide shot and return when the robot settles. The waist response is a replay animation triggered by contact. Both arms and the fingers retain their relative poses from the simulation. The animation has no effect on audio grading.

**Reducing the impact**　The controller uses the gap and closing speed relative to the strings to slow the bow hair before gradually applying force. Replaying the old actions reduced the peak to 0.535 N, but only 52 notes passed. The robot tried 693 gestures during retraining, with 334 failed audio checks. On note 70 one candidate passed the audio check but reached 1.311 N, above the 1 N selection limit for this simulation. The learner received only a yes or no from the force check. It advanced acceleration by 5 ms while keeping bow travel constant. All 25/25 windows passed. This limit applies only to simulated gesture selection.

| Same score, checked at 4 kHz | Peak bow force | Steps above 1 N | Notes passed |
| --- | ---: | ---: | ---: |
| Original controller and actions | 4.124 N | 135 | 94/94 |
| New controller and original actions | 0.535 N | 0 | 52/94 |
| New controller and retrained actions | 0.914 N | 0 | 94/94 |

**Continuous verification**　The frozen gestures ran for 96 seconds from a fresh state, using all four strings with 31 string changes. Under the original criteria, 2,546/2,546 sustained windows and all 6 long-note vibratos passed. Across 384,000 physics steps, wrist attachment error stayed below 0.0063 mm. Peak overlap at allowed contacts was 0.0238 mm against the unchanged 0.060 mm limit. Across 87,405 frames of practice and performance at 60 fps, the left forearm-to-palm angle ranged from 13.4° to 18.1°. The audit found no reversed elbows, hyperextension of the four stopping fingers or intersections between arm shells and the tested surroundings or floor. See the dual-arm model below for scope and simplifications.

**Pedestal and ground clearance**　The added pedestal height went from 104 mm to 65 mm. Both arms, the violin and the bow kept their original dimensions. At the scale of the playback scene, the bow cleared the floor by at least 28.5 mm during the recital and 14.1 mm during recoil and rebound in practice. These frame-by-frame mesh measurements apply only to this replay.

After installing the dependencies, run the commands below. Open `run_dual/MonoBow-Dual.html` to explore practice and the full performance. The second command retests the old actions independently. The last two check the viewer meshes.

```bash
python -m monobow.dual --out run_dual --seed 17
python -m tools.landing_audit --out landing-comparison.json
npm ci --prefix tools
node tools/arm_audit.cjs run_dual/MonoBow-Dual.html
```

### Stage III · Playing with both arms (previous version)

[Watch practice and performance · 00:15.85](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual-v1.mp4) · [Full 96-second recording](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual.wav) · [Trials and verification](evidence/dual.json) · [Arm model](monobow/arms.py) · [Browser mesh audit](tools/arm_audit.cjs) · [Frame audit](evidence/dual-geometry.json)

Listen for the first note. The first stroke has a weak fundamental. The whip follows the verdict after the stroke ends. The robot adjusts its motion and passes on its second attempt. The clip then shows seconds 74–86 of the continuous performance with the original score, spectrogram and live joint readings.

| Side view | Fingertip contact |
| :---: | :---: |
| [![Bow and support arms from the side](docs/media/dual-v1-side.jpg)](docs/media/dual-v1-side.jpg) | [![Pressing and lifting fingers](docs/media/dual-v1-fingers.jpg)](docs/media/dual-v1-fingers.jpg) |

[See the supporting thumb](docs/media/dual-v1-thumb.jpg) · [See the response to a failed stroke](docs/media/dual-v1-wide.jpg)

**Learning again**　The robot received the same 24-bar study without fingering marks. It tried 695 candidates and failed 381 times. The performance includes 38 string changes. On note 61 it struggled on the G string, switched to D and adjusted the timing. Attempt 18 passed. The robot froze 94 actions and played from a fresh simulation state. The original audio checks passed for 94/94 notes, 2,545/2,546 sustained windows and all 6 two-beat vibratos. Note 27 missed one window. Its 24/25 met the original minimum of 95% per note.

**Joints and contacts**　Each arm has 3 shoulder axes, 1 elbow axis and 3 wrist axes. The solver couples 14 torque-limited drives to the 20 active left-hand joints, bow and four strings. Across 384,000 substeps, right elbow flexion was 40.1°–117.8° and left elbow flexion was 87.7°–99.1°. The largest wrist attachment displacement was 0.0060 mm. Peak overlap at allowed contacts was 0.0276 mm against the original 0.060 mm limit. Median bow force under load was 0.145 N. The original 1 kHz trace peaked at 4.03 N on note 76. The 4 kHz comparison above caught a higher peak on note 74.

**Replay checks**　Across 92,712 frames of practice and performance at 60 fps, the angle between the left forearm and palm ranged from 13.4° to 18.1°. The audit found no reversed elbows, hyperextension of the four stopping fingers or intersections between the arm shells and surrounding parts or floor. It excludes fitted joints and mating surfaces.

**Scope**　The neck is fixed and the model assumes gravity compensation. Guide stages share the bow and shift loads. The right hand has a fixed grip. The learner chooses gestures from audio feedback. The controller tracks those gestures with limited motor torque. The viewer samples measured joint states at 100 Hz. Physics uses simplified collision shapes. A separate triangle test checks the visible arm shells against nearby parts. The whip is a replay response to a failed grade.

After installing the dependencies in Quick start, run the commands below. Open `run_dual_v1/MonoBow-Dual.html` to compare attempts or play the full take. The last two commands check the replay meshes.

```bash
python -m monobow.dual --legacy --out run_dual_v1 --seed 17
npm ci --prefix tools
node tools/arm_audit.cjs run_dual_v1/MonoBow-Dual.html
```

### Stage III · Five articulated digits (previous version)

[View the five-digit dashboard](docs/media/dex.jpg)

[Watch the left hand · 00:12](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex-hand.mp4) · [Full recording](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex.wav) · [Trials and contact report](evidence/dex.json) · [Physics model](monobow/dexterous.py)

| Stopping the string | Supporting the neck |
| :---: | :---: |
| [![Middle finger playing A4 on the D string](docs/media/dex-fingers.jpg)](docs/media/dex-fingers.jpg) | [![Thumb pad in contact with the underside of the neck](docs/media/dex-thumb.jpg)](docs/media/dex-thumb.jpg) |

Two views of the same instant in bar 20. The middle finger stops the D string with 2.65 N on the left. The thumb supports the neck with 2.94 N on the right.

The 12-second clip plays seconds 74–86 at normal speed. Both hands are visible in the bridge view. In the close-up, follow the little finger on the D string, the middle finger crossing from A to D, and the index finger landing on E. Mint bands indicate which pad carries the load.

[Earlier full demo · 02:19.90](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex.mp4) · [Earlier hand comparison · 00:12](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex-compare.mp4)　Both videos predate the palm redesign. Use the new clip and recording above to check the current fingering.

The score follows all 94 notes in the continuous take. The bottom strip shows finger force, thumb support and hand shift. [Open the full stage view](docs/media/dex-wide.jpg) to see the microphone stand and the instant the whip reaches the robot. Switch to the bridge view in the player to inspect the arched top, recessed f-holes and purfling.

The learner started over with the same 24-bar Ode to Joy study and separate bow strokes. It made 22 calibration probes, then evaluated 362 candidate actions. Of those, 104 failed. With the chosen actions frozen, a fresh simulation played for 96 seconds without a reset. A new audit of the WAV passed all 94 notes, 2,546 sustain windows and six two-beat vibrato checks. The index through little fingers played 32, 22, 10 and 30 notes respectively. The chosen fingering used all four strings, with 42 string crossings and no open notes.

The palm extends from behind the neck. Each finger has a mechanical stop based on the angle of its metacarpal. This keeps the knuckle from bending backwards as the finger spreads across strings. The fingers have different lengths. Free fingers hover at different heights above the strings, with their tips angled toward the fingerboard. The active finger brings its pad down onto the chosen string. Each digit has four torque-limited hinges and a compliant pad. The controller proposes joint targets. MuJoCo resolves their motion. The thumb presses up under the neck, with preload adjusted from the finger load and neck reaction. The wrist can yield vertically. Measured stop position, string deflection and board force feed four acoustic waveguides. The learner receives acoustic observations only. The viewer replays measured joint positions.

**Model limits**　The neck is fixed, wrist travel is guided and gravity is compensated. The viewer uses inverse kinematics to align the forearm with the palm. The elbow is outside the contact simulation. Collision shapes are simplified. Each stopping region has one normal coordinate per string. Whole-instrument balance, tangential pad friction and multi-finger chords are outside this model. Across 384,000 steps the thumb reaction stayed between 2.12 and 2.95 N. Maximum soft-contact overlap was 21.52 µm against the existing 60 µm limit. A separate test exercises all 16 finger/string combinations.

Run the five-digit study and open `run_dex/MonoBow-Dexterous.html`. Switch between practice and **最终演奏** (final take). Choose **指尖** for fingering or **拇指** for the thumb under the neck.

```sh
python -m monobow.dex --out run_dex --seed 17
python -m unittest tests.test_dexterous -v
```

### Stage III · One score, two bowings

[![Ode to Joy with slurs, synchronized notation, recorded spectrum and measure tracker](docs/media/concert.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/concert.mp4)

**Listen to the opening two bars, then hear them again at 00:08.** A starts a new stroke for every note. B plays the full 96 seconds. Between notes two and three the right hand keeps moving while the left hand changes fingers. The new pitch first arrived 60 ms late. The player advanced the exchange by 20 ms, reducing the measured delay to 40 ms.

With seed 17, 39 of 90 two-bar auditions passed. The player retained one feasible route per pair of bars, including 16 changes of pitch within a stroke. String crossings fell from 38 to 19. Mean absolute level change between consecutive notes fell from 2.78 to 1.64 dB. The worst per-note P95 pitch error rose from 12.34 to 12.42 cents.

**The two audits answer different questions.** B scores 78/94 under the original detached-stroke test. At the 16 slurs we check the timing of both pitches, uninterrupted sound, bow speed and contact. B passes 94/94 with articulation-specific timing, 2,546/2,546 sustain windows and all 6 two-beat vibrato tests. A failed practice phrase triggers one whip response at its end. The recital uses the clean simulation audio.

[Phrase audio](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/concert.wav) · [Detached audio](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.wav) · [Listening and planning](monobow/phrasing.py) · [Phrase search](monobow/ensemble.py) · [Every audition](evidence/concert-search.json) · [Fresh take](evidence/concert.json) · [Method and limitations](CONCERT.md)

### Stage III · Learning from a bare score

[![Ode to Joy with the chosen finger, measured string, bow tilt, hand travel and spectrum](docs/media/solo.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.mp4)

**The video starts at the first beat.** The robot uses 22 probes to hear how finger placement changes pitch on each string. Given pitch and duration, it can try different fingers, strings, shifts, bow directions, attack and release times, straight tones and vibrato from the same point in the phrase. For note 30, both open and stopped D4 were in tune. The robot chose its fourth finger on G with vibrato.

With seed 17, 138 of 381 auditions failed. The frozen actions ran for 96 seconds from a fresh state, passing 94/94 notes and 2,546/2,546 windows. Compared with the earlier version below, mean absolute attack error fell from 14.47 ms to 3.19 ms and release error from 21.91 ms to 4.04 ms. Crossings rose from 23 to 38 and the worst per-note P95 pitch error rose from 11.77 to 12.34 cents.

[Complete audio](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.wav) · [Learner](monobow/explore.py) · [Training and audit](monobow/solo.py) · [Auditions](evidence/solo.json) · [Control without a vibrato bonus](evidence/solo-control.json) · [Results and limitations, Chinese](SOLO.md)

The score has no expression markings. Human choices remain in the timing target, a preference for regular vibrato and the cost of movement. With the vibrato bonus disabled, only 1 of 6 two-beat notes passed the vibrato audit. This is a reduced MuJoCo simulation, with no hardware validation.

### Stage III · Ode to Joy across four strings (earlier version)

[![Note 30 on the G string. The measured vibrato is visible in the spectrogram.](docs/media/ode.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/ode.mp4)

**Watch note 30 at 00:06.70.** The open D is just −0.34 cents from the target, but the exercise calls for vibrato and the microphone detects no regular oscillation. The robot tilts the bow onto the stopped G string. Pitch feedback guides the hand from 44.0 mm to 51.6 mm, then back to 50.6 mm. The fourth attempt passes both pitch and vibrato checks.

**The full performance begins at 00:20.75.** This solo study in D major uses the Joy theme from the finale of Beethoven’s Ninth Symphony. The written-out repeat brings the study to 24 bars, with the last 8 an octave higher. With seed 17 the robot practiced 132 strokes, including 38 failures. The frozen 96-second take contains 23 string crossings and 3 shifts up and back. All 94 notes pass. The listener measures vibrato at 5.25 Hz on all 6 sustained notes. The worst per-note P95 pitch error is 11.77 cents.

[Complete audio](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/ode.wav) · [Fingertip view](docs/media/shift.jpg) · [Four-string model](monobow/violin.py) · [Score and learner](monobow/ode.py) · [Note log](evidence/ode.json) · [Reproduction and tests, Chinese](ODE.md) · [1864 score](https://imslp.org/wiki/Symphony_No.9_(Beethoven,_Ludwig_van))

The exercise specifies fingering ranges, vibrato on sustained notes and separate bow strokes. Acoustic feedback guides bow angle, shift distance, finger position, bowing and vibrato rate and depth. MuJoCo solves contact and four digital waveguides feed a common body response. The on-screen arms follow the measured motion through inverse kinematics. Results apply to this reduced simulation only. Hardware testing remains open.

### Stage I · Listening to one open string

[![Robot 07 with its synchronized staff, spectrogram, 40-round learning curve and policy statistics](docs/media/learning.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4)

The video plays one stroke per round at its original speed, with the original sound. Start at **01:05** to see the robot clear the threshold for the first time. The highest-scoring round, number 32, begins at **02:16**.

In **round 16**, the robot gets close to 440 Hz under nominal conditions. Only 94 of 100 analysis windows pass, one short of the minimum. The robot stops and looks over its shoulder. The arm beside it cracks the whip. In **round 17**, all three conditions pass for the first time. The arm stays still. In **round 18**, the stroke fails with the string set higher, and the whip cracks again.

**How does the robot choose its next stroke?** MuJoCo computes the contact between bow and string. A digital waveguide turns friction and string vibration into sound. The listener measures pitch accuracy, periodicity, energy near the fundamental and changes in volume. The learner uses these measurements to adjust bow pressure, bow speed, distance from the bridge, attack time and the initial pressure multiplier.

The learner tests each action under three conditions. A round passes only if all three strokes pass. It keeps the best action so far, then chooses whether to continue a promising adjustment, fine-tune a parameter or explore a new region. The whip makes a failed listening test visible. The learner never uses the sound of the whip.

| Bow placement near the bridge | Round 16 · shoulder contact after a failed stroke |
| --- | --- |
| ![Close-up of bow hair, strings and bridge](docs/media/bridge.jpg) | ![Round 16 under nominal conditions. The whip touches the shoulder after 94/100 windows pass](docs/media/contact.jpg) |

### Stage II · Two hands, one string

[![Physical finger contacts, bowing and the interactive score for Twinkle, Twinkle, Little Star](docs/media/twinkle.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.mp4)

[Practice highlights and the complete take](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.mp4) · [48 seconds of unedited violin simulation](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.wav) · [Fingertip view](docs/media/fingertips.jpg) · [Score](monobow/twinkle.json) · [All 187 attempts](evidence/twinkle.json)

The first E5 sounds like the open string at 440.36 Hz. Increasing finger force from 0.45 to 1.30 N brings it to 645.78 Hz. The learner moves the finger from 105.0 to 109.4 mm from the nut, then adjusts the bow to strengthen the fundamental. It reuses the same finger force for F♯5.

**Jump to 00:33.15 for the complete performance.** With seed 17, 17 attempts failed in isolation. The next three takes stopped on notes 20, 27 and 39, each a C♯5. The fourth take passed 42/42 notes with 1,347/1,350 stable windows. The video shows selected mistakes. The interactive replay includes all 20 strikes. Each follows a failed sound check.

Four linear fingers share the MuJoCo simulation with the bow. Each has a moving rail, a pressure actuator, a compliant pad and a local string displacement coordinate. The learner uses sound alone to revise its actions. This is a reduced contact model. The [model and tests](TWINKLE.md) document its limits. The melody is transposed to A major from the public-domain [1896 score](https://commons.wikimedia.org/wiki/File:Song-stories-for-the-kindergarten_1896_twinkle-twinkle-little-star_sheet-music.gif).

### Control study · Returning Tide

[![The score, finger positions, measured spectrum and note-by-note practice log](docs/media/melody.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/melody.mp4)

[Watch the lesson](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/melody.mp4) · [Hear the final 16-second take](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/etude.wav) · [Score](monobow/etude.json) · [Note log](evidence/melody.json)

The eighth note, C5, passed all 75 windows in isolation. After a two-beat B4, the same action passed only 70. The robot stopped and the arm struck once. The learner kept the finger position, increased bow pressure from 0.107 to 0.114 N and moved the bow from 55.8 to 61.9 mm from the bridge. **Start at 00:45.25 to hear the second take.** All 14 notes passed in sequence, with 450/450 stable windows.

This original four-bar study runs at 60 BPM. The learner starts with the bowing action from Stage I. Six isolated attempts failed, followed by one failure in the first full run and none in the second. Each failure triggers one strike after the note ends. Each run carries a single MuJoCo state and the string’s vibration history across beats. This earlier control study uses an ideal stop. Run it with `--ideal`.

### Quick start

Use **Python 3.12**. The first run compiles some numerical routines. No API keys, model weights or audio downloads are required.

```bash
git clone https://github.com/fanchou/MonoBow.git
cd MonoBow
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m monobow.studio
```

In Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1`.

Run the phrase experiment. Open `run_concert/MonoBow-Concert.html` and select **最终演奏** for B. Switch A / B at the same beat, use **听整句** to repeat two bars or **乐句练习** to inspect the auditions.

```bash
python -m monobow.concert --out run_concert --seed 17 --rounds 2
```

Run the detached baseline independently. Open `run_solo/MonoBow-Solo.html` in a browser. Choose **最终演奏** for the whole take or **学习过程** to compare auditions. A ★ marks the selected action.

```bash
python -m monobow.solo --out run_solo --seed 17
```

To reproduce the earlier four-string experiment, run the command below. Open `run_ode/MonoBow-Ode.html` and choose **最终演奏** for the complete take or **学习过程** to compare attempts. The four-string panel shows the loaded string, bow angle, hand shift and vibrato measured on the most recent sustained note.

```bash
python -m monobow.ode --out run_ode --seed 17
```

Stage II defaults to Twinkle, Twinkle, Little Star and the four simulated fingers. It includes the Stage I starting action. Use a new output directory.

```bash
python -m monobow.melody --out run_melody --seed 17
```

Open `run_melody/MonoBow-Melody.html`. Select **最终演奏** for the uninterrupted take or **学习过程** for the full lesson. Click a note or an attempt to seek. Select a comparison card to hear that attempt alone. Pass another JSON score in the same format with `--score`. See the [training and acceptance guide, Chinese](TWINKLE.md).

For Stage I, open **`MonoBow-Studio.html`** in a WebGL 2 browser. The command re-simulates all 40 rounds from saved parameters. The result plays offline with training and held-out validation in one view. Run the full experiment below to add the failed-case retry tab. Start at low volume. The viewer labels are in Chinese.

- **Every stroke (逐弓反馈)** plays all 120 strokes in training order by default. A failed stroke triggers one strike. On a pass, the arm waits and the robot nods. In round 10, the same action passes, fails and passes across the three conditions.
- **One stroke per round (每轮一弓)** matches the video. You hear the lowest-scoring failed stroke or, if all three pass, the lowest-scoring pass. With seed 17, 9 of 40 rounds pass and 31 trigger a strike.
- **The staff above the robot** tracks a single sustained stroke with 12 note markers. Click a note or drag to move the robot, sound and spectrogram together. With the staff focused, use the arrow keys to move between markers and Home or End to reach the start or end of the stroke. Toggle the staff with **乐谱**.
- **Scrub the spectrogram** to move the robot and audio together. The top-right readout shows the pitch of the last complete window and the running count of stable windows. With the plot focused, the left and right arrows step by 20 ms, or 100 ms with Shift.
- Click a bar for a round or a cell below the chart for a particular stroke. The robot, spectrogram, telemetry and policy update together. Space toggles playback, arrow keys change strokes and the ±1 controls step through frames. Click **End stroke (收弓)** to jump to the decision. After a failure, **Replay strike (听挥鞭)** isolates the swing, crack and shoulder impact.

### Watch the learner

```bash
python -m monobow.live --studio --out run_live --seed 17 --attempts 40
```

Press play when the first round arrives. As each round finishes, the viewer queues the new recordings and motion traces. Open `run_live/MonoBow.html` for offline replay. The `--studio` flag also saves the same dashboard as `MonoBow-Studio.html`. Use a fresh directory for each run.

![The full timeline with 28, 15, 10 and 9 impacts in consecutive groups of ten rounds](docs/media/feedback.jpg)

In the default view, each cell represents one stroke. Green means pass, orange means fail and grey means pending. Across 120 strokes, [seed 17](evidence/feedback.json) produced 62 strikes and [seed 29](evidence/feedback-seed29.json) produced 46. [Compare the listening results and contact events](ACCEPTANCE.md#听音与击打).

Each bar shows the combined score for one round. The step line tracks the best action retained so far. Compare rounds 1, 17 and 32, then open B17 under **Perturbation tests (扰动验证)**. All 100 windows pass, but the volume varies too much across the full sustain.

### Results and limits

| Experiment | Seed 17 |
| --- | --- |
| 40 rounds, 3 training conditions per round | First pass across all three conditions in round 17, highest combined score in round 32 |
| Round 32, nominal conditions, 2-second sustain | 439.98 Hz median pitch, 100/100 stable windows, 0.204 dB standard deviation in level |
| Separate retry policy on 196 perturbed rigs | 185 passed on the first bow, 9 on the second and 2 on the third |
| Final independent panel of 64 rigs, included above | 61/64 on the first bow, 64/64 within three bows |

Stage I uses a four-axis mechanism and one open string tuned to A4. The viewer maps the simulated bow travel onto a two-armed robot. The other three strings are visual details. The listening result determines whether the arm strikes, and the size of the error affects the timing. The reaction and whip motion are animated. Sound effects are mixed in after scoring. These results have only been verified in simulation.

<details>
<summary><strong>Reproduce the run and compare the original failed recordings with retries</strong></summary>

```bash
python -m monobow.train --out run_demo --seed 17 --attempts 40
python -m monobow.robust run_demo
python tools/audit.py run_demo --robust
python -m monobow.build run_demo --out run_demo/MonoBow.html
python -m monobow.studio run_demo --lab --out run_demo/Studio.html
```

Open `run_demo/Studio.html` and select **Extended B, case 18 (扩展 B · 18)** under **Retry failures (失败重试)**. The three strokes pass 89, 86 and 100 windows on the same rig. The candidate order is frozen before evaluation. Only a failed listening report unlocks the next bow.

</details>

### Explore and contribute

| Topic | Entry points |
| --- | --- |
| From contact to sound | [Physics](monobow/physics.py) · [Waveguide](monobow/string.py) |
| Action selection | [Listener](monobow/listener.py) · [Heuristics](monobow/learner.py) · [Retry policy](monobow/robust.py) |
| Studio and sound design | [Animation and export guide, Chinese](STUDIO.md) · [Procedural foley](monobow/foley.py) |
| Reproducibility | [Experiments, Chinese](docs/EXPERIMENTS.md) · [Validation, Chinese](ACCEPTANCE.md) · [Data](evidence/) |

[Issues](https://github.com/fanchou/MonoBow/issues) and pull requests are welcome. Include the OS, Python version, seed, command and round number. For algorithm changes, keep failed examples and compare results with the same search budget and acceptance thresholds. Run `python -m unittest discover -v` before submitting. Install Node.js to include the 3D scene checks.

### Inspiration

- [@Trinkle23897 on heuristic learning](https://x.com/Trinkle23897/status/2138156935421755597) inspired the approach of choosing and adapting actions from experimental feedback.
- [The robot rehearsal video shared by @0xfflock](https://x.com/0xfflock/status/2138420825946759246) informed the studio composition, pause, glance, whip timing and final wait. Close-ups at 00:09–00:11 informed the left hand’s silhouette and resting pose. MonoBow uses its own joint dimensions, controls and fingering policy.

### License

© 2026 Fan Zhou · [MIT](LICENSE). Use, modification, redistribution and commercial use are permitted with the copyright and permission notices retained. The bundled [Three.js](monobow/web/vendor/THREE-LICENSE.txt) retains its own notice. The linked posts and video belong to their respective rights holders and are outside this project's MIT license.

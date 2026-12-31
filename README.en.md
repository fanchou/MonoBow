<div align="center">

# MonoBow

**A robot learns to sustain a single note by listening to its own bow strokes.**

[简体中文](README.md) · English

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)](pyproject.toml)
[![MuJoCo 4.2.0](https://img.shields.io/badge/MuJoCo-4.2.0-087F73?style=flat-square)](monobow/arm.xml)
[![MIT License](https://img.shields.io/badge/License-MIT-253441?style=flat-square)](LICENSE)

[All 40 rounds · one bow per round](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4) · [Audio only](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/studio.mp3) · [Quick start](#quick-start) · [Results](#results) · [Inspiration](#inspiration)

[![Robot 07 with its synchronized spectrogram, 40-round learning curve and policy statistics](docs/media/learning.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4)

</div>

On trial 16 under nominal conditions, the robot gets close to 440 Hz. It passes 94 of the 100 analysis windows, one short of the minimum. It stops, looks over its shoulder, and the other arm cracks a whip. On trial 17 it passes all three training conditions for the first time. The arm stays still. On trial 18 the high-string condition fails and the whip returns.

**What changes between strokes?** MuJoCo solves the contact between bow and string. A digital waveguide turns friction and string vibration into audio. The listener measures pitch, periodicity, spectral energy and level stability from the waveform. Using only those reports, the learner adjusts bow pressure, speed, distance from the bridge, attack time and initial pressure.

| Bow placement near the bridge | Trial 16 after a failed stroke |
| --- | --- |
| ![Close-up of bow hair, strings and bridge](docs/media/bridge.jpg) | ![Whip tip at the shoulder in the nominal condition with a score of 94 percent](docs/media/contact.jpg) |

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

Open **`MonoBow-Studio.html`** in a WebGL 2 browser. The command re-simulates all 40 rounds from saved parameters. The result plays offline with training and held-out validation in one view. Run the full experiment below to add the failed-case retry tab. Start at low volume. The viewer labels are in Chinese.

- **逐弓反馈** plays all 120 bows in training order by default. Each failed bow triggers one strike. The arm stays still on a pass. Try round 10, where the same action passes, fails and passes under the three conditions.
- **每轮一弓** matches the video above. A round passes only if all three conditions pass. For a failed round the viewer plays the lowest-scoring failure.
- **Scrub the spectrogram** to inspect a moment in the stroke. The readout shows pitch from the last complete window and the running count of stable windows. With the plot focused, step by 20 ms using the arrow keys or by 100 ms with Shift.
- Click a bar for a round or a cell below the chart for a particular stroke. The robot, spectrogram, telemetry and policy update together. Space toggles playback, arrow keys change strokes and the ±1 controls step through frames. Click **收弓** to jump to the decision. After a failure, **听挥鞭** isolates the swing, snap and shoulder impact.

### Watch the learner

```bash
python -m monobow.live --studio --out run_live --seed 17 --attempts 40
```

Press play when the first round arrives. As each round finishes, the viewer queues the new recordings and motion traces. Open `run_live/MonoBow.html` for offline replay. The `--studio` flag also saves the same dashboard as `MonoBow-Studio.html`. Use a fresh directory for each run.

![The full timeline with 28, 15, 10 and 9 impacts in consecutive groups of ten rounds](docs/media/feedback.jpg)

Each cell shows a pass in green, a failure in orange or a pending result in grey. Seed 17 produced [62 strikes](evidence/feedback.json) across 120 bows. With seed 29 the same gates produced [46](evidence/feedback-seed29.json).

The bars show individual scores. The step line tracks the best retained action. Compare trials 1, 17 and 32, then inspect case B17 under **扰动验证**. It passes every individual window but fails the whole-stroke level stability check.

### Results

| Experiment | Seed 17 |
| --- | --- |
| 40 attempts in three training conditions each | First pass on trial 17, best training score on trial 32 |
| Trial 32, nominal rig, two-second sustain | 439.98 Hz, 100/100 stable windows, 0.204 dB level deviation |
| Separate retry policy on 196 perturbed rigs | 185 passed on the first bow, 9 on the second and 2 on the third |
| Final independent panel of 64 rigs, included above | 61/64 on the first bow, 64/64 within three bows |

The physical experiment uses a four-axis rig and one open string tuned to A4. The studio maps the recorded bow travel to a two-armed character. Three strings are visual details. The listener determines whether to strike and the size of the error affects reaction time. The gestures are animated. The learner receives only measurements of the original bow signal. Sound effects enter the mix after scoring. Validation covers simulation only.

<details>
<summary><strong>Reproduce the run and compare the original failed recordings with retries</strong></summary>

```bash
python -m monobow.train --out run_demo --seed 17 --attempts 40
python -m monobow.robust run_demo
python tools/audit.py run_demo --robust
python -m monobow.build run_demo --out run_demo/MonoBow.html
python -m monobow.studio run_demo --lab --out run_demo/Studio.html
```

Open `run_demo/Studio.html` and select **扩展 B · 18** under **失败重试**. The three strokes pass 89, 86 and 100 windows on the same rig. The candidate order is frozen before evaluation. Only a failed listening report unlocks the next bow.

</details>

### Explore and contribute

| Topic | Entry points |
| --- | --- |
| From contact to sound | [Physics](monobow/physics.py) · [Waveguide](monobow/string.py) |
| Action selection | [Listener](monobow/listener.py) · [Heuristics](monobow/learner.py) · [Retry policy](monobow/robust.py) |
| Studio and sound design | [Animation and export guide, Chinese](STUDIO.md) · [Procedural foley](monobow/foley.py) |
| Reproducibility | [Experiments, Chinese](docs/EXPERIMENTS.md) · [Validation, Chinese](ACCEPTANCE.md) · [Data](evidence/) |

[Issues](https://github.com/fanchou/MonoBow/issues) and pull requests are welcome. Include the OS, Python version, seed, command and trial number. For algorithm changes, keep failed examples and compare results with the same search budget and acceptance thresholds. Run `python -m unittest discover -v` before submitting. Install Node.js to include the 3D scene checks.

### Inspiration

- [@Trinkle23897 on heuristic learning](https://x.com/Trinkle23897/status/2138156935421755597) inspired the approach of choosing and adapting actions from experimental feedback.
- [The robot rehearsal video shared by @0xfflock](https://x.com/0xfflock/status/2138420825946759246) informed the studio composition, pause, glance, whip timing and final wait.

### License

© 2026 Fan Zhou · [MIT](LICENSE). Use, modification, redistribution and commercial use are permitted with the copyright and permission notices retained. The bundled [Three.js](monobow/web/vendor/THREE-LICENSE.txt) retains its own notice. The linked posts and video belong to their respective rights holders and are outside this project's MIT license.

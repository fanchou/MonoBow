<div align="center">

# MonoBow

**A robot learns to sustain a single note by listening to its own bow strokes.**

[简体中文](README.md) · English

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)](pyproject.toml)
[![MuJoCo 4.2.0](https://img.shields.io/badge/MuJoCo-4.2.0-087F73?style=flat-square)](monobow/arm.xml)
[![MIT License](https://img.shields.io/badge/License-MIT-253441?style=flat-square)](LICENSE)

[22-second video](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4) · [Audio only](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/studio.mp3) · [Quick start](#quick-start) · [Results](#results) · [Inspiration](#inspiration)

[![Robot 07 finishes a successful open-string exercise. The second arm stays still.](docs/media/studio.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4)

</div>

On trial 16 the robot gets close to 440 Hz. It passes 94 of the 100 analysis windows, one short of the minimum. It stops, looks over its shoulder, and the other arm cracks a whip. On trial 17 it passes all three training conditions for the first time.

**What changes between strokes?** MuJoCo solves the contact between bow and string. A digital waveguide turns friction and string vibration into audio. The listener measures pitch, periodicity, spectral energy and level stability from the waveform. Using only those reports, the learner adjusts bow pressure, speed, distance from the bridge, attack time and initial pressure.

| Bow placement near the bridge | Trial 16 after a failed stroke |
| --- | --- |
| ![Close-up of bow hair, strings and bridge](docs/media/bridge.jpg) | ![Whip tip at the shoulder on frame 837 with a score of 94 percent](docs/media/contact.jpg) |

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

Open **`MonoBow-Studio.html`** in a WebGL 2 browser. The command re-simulates four strokes using the saved parameters. The resulting file plays offline. Start at low volume. The current viewer labels are in Chinese.

- Click **试听挥鞭与触肩** under any of the first three takes. Listen for the rush of air, the tip snap and the hollow impact followed by the metal bracket settling. The fourth take passes, so the arm stays still.
- Press Space to play or pause. Step through frames with the arrow keys, drag to orbit and double-click to reset.
- Run `python -m monobow.studio --trials 32 16 17 --out replay.html` to change the order. Only the middle take triggers a strike.

### Watch the learner

```bash
python -m monobow.live --out run_live --seed 17 --attempts 40
```

The local viewer updates its spectrogram, parameters and learning curve after each attempt. Open `run_live/MonoBow.html` to replay the experiment later. Use a fresh directory for each run.

![The four-axis rig, a measured pitch of 439.98 Hz, the learning curve and heuristic statistics](docs/media/learning.jpg)

The bars show individual scores. The step line tracks the best retained action. Compare trials 1, 17 and 32, then inspect case B17 under **扰动验证**. It passes every individual window but fails the whole-stroke level stability check.

### Results

| Experiment | Seed 17 |
| --- | --- |
| 40 attempts in three training conditions each | First pass on trial 17, best training score on trial 32 |
| Trial 32, nominal rig, two-second sustain | 439.98 Hz, 100/100 stable windows, 0.204 dB level deviation |
| Separate retry policy on 196 perturbed rigs | 185 passed on the first bow, 9 on the second and 2 on the third |
| Final independent panel of 64 rigs, included above | 61/64 on the first bow, 64/64 within three bows |

The physical experiment uses a four-axis rig and one open string tuned to A4. The studio maps the recorded bow travel to a two-armed character. Three strings are visual details. The head turn, whip and recoil are choreographed. Sound effects enter the mix after scoring. Validation covers simulation only.

<details>
<summary><strong>Reproduce the run and compare the original failed recordings with retries</strong></summary>

```bash
python -m monobow.train --out run_demo --seed 17 --attempts 40
python -m monobow.robust run_demo
python tools/audit.py run_demo --robust
python -m monobow.build run_demo --out run_demo/MonoBow.html
python -m monobow.studio run_demo --lab --out run_demo/Studio.html
```

Open `run_demo/Studio.html` and select **扩展 B · 18** under **扰动复测**. The three strokes pass 89, 86 and 100 windows on the same rig. The candidate order is frozen before evaluation. Only a failed listening report unlocks the next bow.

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

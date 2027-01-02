<div align="center">

# MonoBow

**给机器人一份没写指法的琴谱，它会怎么拉？**

MonoBow 让机器人在 MuJoCo 中听着自己的琴声练琴。从一根空弦到《小星星》，再到四弦演奏《欢乐颂》，每次试弓后，它根据录音调整动作。最后，机器人必须连续拉完整首练习曲。

简体中文 · [English](README.en.md)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)](pyproject.toml)
[![MuJoCo 4.2.0](https://img.shields.io/badge/MuJoCo-4.2.0-087F73?style=flat-square)](monobow/arm.xml)
[![MIT License](https://img.shields.io/badge/License-MIT-253441?style=flat-square)](LICENSE)

[早期版《欢乐颂》演示 · 02:19.90](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex.mp4) · [听分弓与连弓的差别 · 01:45.80](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/concert.mp4) · [自主选奏 · 01:37.80](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.mp4) · [四弦《欢乐颂》 · 01:58.55](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/ode.mp4) · [双手学琴《小星星》 · 01:22.95](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.mp4) · [按谱学琴 · 01:03.05](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/melody.mp4) · [40 轮长弓训练 · 02:58.5](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4) · [试听音轨](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/studio.mp3) · [运行演示](#快速开始) · [实验结果](#结果与边界) · [参考来源](#参考来源)

[![机器人从旋转的弓架取弓，右侧显示朝向和姿态选择](docs/media/recital-scan.jpg)](docs/media/recital-scan.jpg)

</div>

### 第十八阶段 · 跨音调压后，先听基频能否自行回升

[听 96 秒原音](docs/media/catch.wav) · [连续动作记录](evidence/catch-example.json) · [同起点试验](evidence/catch-training.json) · [冻结策略](evidence/catch-policy.json) · [开发集整曲复演](evidence/catch-development.json) · [新场景逐音对照](evidence/catch-evaluation.json)

**零复练 94/94，整曲通过从 19/64 升至 23/64。** 新通过的第一场是 81013。两版从取弓到第 72 音的 200 毫秒处，前 1732800 个录音采样点完全一致。此时音准已稳，基频能量占比却从 16.20% 降至 13.01%，弓根最大滑移 1.121 毫米。机器人短暂减小弓压再回升，保持触弦点和运弓行程。该音的稳定窗从 0/25 升到 24/25，整曲从 93 音升到 94 音通过，稳定窗 2545/2546，连续衔接 93/93，指腹卸力 0 步。独立从取弓重跑，原音和动作记录逐字节一致。

| 同一批场景 | XVII 反馈选弓 | XVIII 提前纠偏 |
|---|---:|---:|
| 整曲通过 / 全部场景 | 19/64 | 23/64 |
| 机械通过 / 完奏 | 64/64 | 64/64 |
| 通过音符 | 5946/6016 | 5954/6016 |
| 稳定窗 | 161671/162944 | 161843/162944 |
| 分散失误 / 连锁起点 | 68 / 1 | 60 / 1 |
| 全曲前段弱基频窗 | 501/58624 | 437/58624 |
| 调压后未过音符 | 55/3606 | 48/3606 |
| 调压后前段弱基频窗 | 410/34908 | 348/34908 |
| 调压后首个计分窗已弱的音 | 49 | 44 |
| 调压后短时恢复 / 其余跌落 | 0 / 1 | 0 / 1 |

**稳定音保护。** 原先通过的 5946 音保住 5944 音。共挽回 10 音，损失 2 音，均为新增分散失误。81017 的第 72 音本能自行回升，提前干预后失败。81047 的第 93 音在干预后第 21 音才退步。按干预当音、随后两音、更晚的音分组，挽回 8 / 1 / 1 音，退步 1 / 0 / 1 音。时间距离只用于定位。原先通过的音新增 18 个前段弱窗。整曲新增 5 场通过，失去 1 场。10 场通过音数提高、52 场持平、2 场减少。

**何时动手。** 开发集沿用 79000–79031 和 80000–80031 的原始场景，包括 2 场取弓拒绝。对 83 处起点分别尝试 12 种受限调压动作，合计 996 次，按原策略继续决定后两音的动作。拒绝损坏原通过音、接触不安全或让原通过音及后两音前段弱窗或跌落增加的候选。按触弦条件分组，不向控制器提供场景号或音序。逐场留出验证时，考虑回升趋势后共干预 10 次，直接挽回 7 音，仍有 1 次未通过保护检查。去掉趋势判断只干预 1 次且未通过保护检查。开发集整曲复演覆盖 XVII 预计会改变的 4 场，370 → 373 音通过，未损失原通过音。

演奏时，机器人保留已有动作的优先权。它结合前三音的稳定率、基频、音准、滑移、指腹力及弓压，检查当前音的接触和 180、200 毫秒两帧声音。预计计分开始时能恢复到 38% 的音保留原动作。新场景中有 91 次符合观察条件，51 次预计能恢复，16 次实际纠偏，全部发生在跨音调压后。只有一种压力动作通过开发筛选，短暂减压 26 毫秒，再用 12 毫秒调至 95 mN。保留安全和趋势检查，分别从相似度中去掉声音、去掉手部、只比较上一音，均未改变这 16 次纠偏。相同三种检查对原反馈选弓分别改变 24、37、35 次选择。

**验收边界。** MuJoCo 仿真中预先固定 81000–81063，两组各自取弓，四根空弦各校准半秒，随后整曲不试拉、不回退。采用原 24 kHz 录音、95% 稳定窗、38% 基频能量占比及全部原声学和机械门槛。相邻目标弓压相差至少 20 mN 计入调压，固定在 XVII 的位置与按两版各自位置统计结果一致。前段指计分开始后前 200 毫秒，短音截至计分结束。跌落指从线以上降到 38% 以下，在 120 毫秒内且计分结束前恢复单列。改善主要发生在首个计分窗，未观察到短时跌落次数减少。

**回归和复现。** 新增 35 项测试全部通过。全套 440 项中原有 16 项仍失败，10 项为历史录音浮点结果的精确比较，6 项涉及早期物理场景。失败清单与 XVII 相同。完整仓库使用 Python 3.12、锁定依赖、LF 换行及 Bash。试听页需要 FFmpeg。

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

### 第十七阶段 · 从前三音的声音和手感选择弓法

[听 96 秒原音](docs/media/response.wav) · [连续动作记录](evidence/response-example.json) · [三音分支](evidence/response-training.json) · [冻结策略](evidence/response-policy.json) · [开发集整曲复演](evidence/response-development.json) · [新场景逐音对照](evidence/response-evaluation.json)

**零复练 94/94，8/32 场整曲达标。** 场景 80002 是相对 XVI 新通过、且实际执行过反馈选弓的首个场景。三版在同一场景分别通过 86 → 93 → 94 音。新版执行 6 次反馈选弓，2546/2546 个稳定窗，93/93 次连续衔接，指腹卸力 0 步。从取弓开始独立重跑，录音和动作记录逐字节一致。

| 指标 | XIV 延迟确认 | XVI 三音保护 | XVII 反馈选弓 |
|---|---:|---:|---:|
| 整曲通过 / 全部场景 | 1/32 | 6/32 | 8/32 |
| 机械通过 / 完奏 | 28/30 | 28/30 | 28/30 |
| 通过音符 | 2703/2820 | 2767/2820 | 2782/2820 |
| 稳定窗 | 74418/76380 | 75602/76380 | 75767/76380 |
| 连续三音都通过 | 2451/2760 | 2615/2760 | 2654/2760 |
| 分散失误 / 连锁起点 | 72 / 25 | 44 / 5 | 33 / 3 |
| 全曲前段弱基频窗 | 713/27480 | 344/27480 | 263/27480 |
| 调压后未过音符 | 86/1977 | 32/1977 | 28/1977 |
| 调压后前段弱基频窗 | 599/19230 | 214/19230 | 217/19230 |
| 调压后前段跌至线下的音 | 11 | 5 | 3 |

**原来通过的音保住了多少。** 与同场景 XVI 相比，2742/2767 个原先通过的音仍通过。挽回 40 个，退步 25 个，其中新增分散失误 23 个。通过数提高 12 场、持平 11 场、降低 7 场，整曲新增达标 5 场，失去 3 场。第 22、48、72 音通过场次从 29 / 30 / 24 变为 29 / 30 / 22。按最近一次反馈选弓的当音、后两音、再往后的音分组，分别挽回 7 / 5 / 28 音，退步 1 / 2 / 22 音。其中 1 / 2 / 20 个为新增分散失误。时间距离只描述变化出现的位置。

**跨音调压。** 表中三组用 XIV 的调压位置作统一对照。固定在 XVI 的调压位置时，16590 个前段窗口中弱窗反而增加了（204 → 213）。首窗已弱的音从 24 个减少到 22 个，由达标跌至 38% 以下并在 120 毫秒内且计分结束前恢复 0 → 0 次，其余跌落 3 → 2 次。按各自实际调压位置，弱窗为 204/16590 → 203/16400。全曲持续段基频能量占比曾低于 45% 的音有 124 → 98 个。45% 和 120 毫秒只用于诊断。

**怎样选弓法。** 在 79000–79031 的 512 个历史起点共试 4832 个分支。每次只换首音动作，后两音重新听、重新选。任一已通过音退步、后两音增加弱窗或跌落、路径不通或握弓异常，都会淘汰该候选。至少覆盖 30 个不同场景才保留。前一版已调整的动作不覆盖。按场景留一验证，结合前三音的基频占比、稳定窗比例、音偏、滑移、指腹力与弓压的水平及变化，使用 8 个近邻并纳入并列样本。新批次实际执行 180 次。固定真实历史，去掉声音相似度、去掉手部相似度、只留上一音，各有 9、17、17 次选中的新弓法会改变。这里仅重算当前决策，无法推断整曲收益。

**整曲筛选。** 在开发集对比全体合格动作与只保留至少两个独立场景直接获益的动作。原有 9 场满分，两组分别保住 1、5 场，分别新增 20、21 个失误。按丢失满分场次、原通过音损失、新增分散失误的顺序优先保护，选中要求重复获益的版本。开发集复演通过 9 → 15 场，79019 为 92 → 94 音。79019 的第 73 音在两组中均为 8/8 个稳定窗。若全选，音量标准差为 1.244 dB，超过 1.2 dB 上限。要求重复获益后降至 0.267 dB。以上复演均不进入新成绩。

**验收边界。** 新场景 80000–80031 的三版共用同一乐谱、取弓条件和四次各半秒的空弦校准，随后整曲不复练、不回退。80011、80013 在移弓时发生碰撞，另外 80005、80025 虽然完奏但未通过握弓检查。四场均保留在整曲分母中。稳定窗至少 95%，基频占比至少 38%，音准、音量、周期性、起收音、揉弦和机械验收不变。调压按相邻目标弓压差至少 20 mN 计算。前段为计分段前 200 毫秒，短音截至计分末尾。分散失误要求前后各两音内无其他失误。

**回归。** 新增的 42 项测试全部通过。全套 405 项中原有 16 项仍失败，其中 10 项是历史录音浮点结果的精确比较，6 项涉及早期物理场景。与 XIV 的失败清单逐项相同。

**复现。** 在完整仓库用 Python 3.12、锁定依赖、LF 换行和 Bash 运行。试听页另需 FFmpeg。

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

### 第十六阶段 · 起弓时保护后两个音

[听原始整曲 WAV](docs/media/continuation.wav) · [逐音动作与手部记录](evidence/continuation-example.json) · [三音分支训练](evidence/continuation-training.json) · [冻结策略](evidence/continuation-policy.json) · [32 组三版对照](evidence/continuation-evaluation.json)

**零复练 94/94，9/32 场整曲通过。** 编号最小、实际用了三音保护并相对 XIV 新达标的场景是 79002。同一场景三版分别通过 89、91、94 音。连续 96 秒，8 次三音保护，2546/2546 个稳定窗，93/93 次状态衔接。独立重跑复核了全部指令和录音，PCM 逐样本一致。

| 指标 | XIV 延迟确认 | XV 自适应起弓 | XVI 三音保护 |
|---|---:|---:|---:|
| 整曲通过 / 全部场景 | 2/32 | 0/32 | 9/32 |
| 机械通过 / 完奏 | 31/32 | 32/32 | 32/32 |
| 通过音符 | 2894/3008 | 2911/3008 | 2969/3008 |
| 稳定窗 | 79384/81472 | 79986/81472 | 80758/81472 |
| 连续三音都通过 | 2629/2944 | 2659/2944 | 2827/2944 |
| 分散失误 / 连锁起点 | 78 / 19 | 91 / 3 | 39 / 0 |
| 全曲前段弱基频窗 | 705/29312 | 678/29312 | 245/29312 |
| 调压后未过音符 | 90/2115 | 75/2115 | 25/2115 |
| 调压后前段弱基频窗 | 598/20574 | 603/20574 | 174/20574 |
| 调压后前段跌至阈值下的音 | 11 | 2 | 4 |

**稳定音保住了多少。** 以 XIV 为对照，保住原先通过的 2859/2894 音，改善 110 音，退步 35 音，其中新增分散失误 35 音。原通过音的前段弱基频窗按谱位分开统计，减少 3 个，增加 219 个。场景通过音数增加 25 场、持平 6 场、减少 1 场，双侧配对符号检验 p = 8.047e-07。新增整曲通过 8 场，失去 1 场。79019 原本达标，新版在第 22、48 音失误。

**上轮的第 41 音。** 在这批新场景中，第 40、41、42 音的通过场次，XV 为 32 / 0 / 32，XVI 为 32 / 32 / 32。第 41 音前段弱基频窗从 256 变为 0。全曲相对 XV 改善 91 音，退步 33 音，新增分散失误 33 音。前面动作会改变后续手和弦的状态，逐音变化可能来自更早的干预。

**短时衰减。** 同一组调压位置中，首个计分窗已经偏弱的音从 64 变为 18。前段由达标跌至线下、在 120 毫秒内且计分结束前恢复的跌落从 2 次变为 1 次，其他跌落从 9 次变为 3 次。按各自实际弓压指令变化统计，XIV 前段弱窗 598/20574，XVI 为 143/17690。120 毫秒只做诊断。

**三音保护。** 用 XV 的 31 场历史完奏做离线训练。930 个起点共比较 3717 个候选，3213 个完成三音且没有安全或通过音退步。只改第一音，后两音用各自分支新听到的声音和手部反馈重新决策。按场景留一选择邻域，至少参考 30 个相近场景。只要邻域中有一个候选记录不完整、接触不安全或损伤原通过音，就否决该动作。执行前核对弓架空间和弓程。线上只执行当前音，下一音再根据最近三音的稳定度、基频、音偏、滑移和接触力决定。共作出 256 次干预。在实际历史上去掉声音相似度、去掉手部相似度或只留上一音，分别改变 0、0、0 次三音保护决策。这层在本批次始终选中相同的 8 个位置。对完整起弓控制器做同样复核，三种条件分别改变 76、11、2 次动作。该诊断只比较动作，不能证明某个信号对整曲得分的贡献。

**固定验收。** 控制器使用同一份琴谱离线训练。79000–79031 未参与训练，每场只在曲前试 4 次半秒空弦，之后不复练、不回退。三组均完成全部取弓与整曲演奏。表中跨音调压统一按 XIV 相邻目标弓压差至少 20 mN 的位置统计。基频能量占比至少 38%，稳定窗至少 95%，音准、音量、起收音、揉弦、握弓与关节判据全部沿用。低基频窗取计分段前 200 毫秒，短音截至计分结束。分散失误按前后各两音计算。

**复现。** 使用完整仓库、锁定依赖、Python 3.12、LF 换行和 Bash，在新目录运行。生成试听页另需 FFmpeg。Windows 全量 363 项，新增 36 项通过，16 条既有失败记录保持不变。上一阶段的 32 组复核结果一致。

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

### 第十五阶段 · 调压后怎样稳住起弓？

[同起点训练](evidence/launch-training.json) · [冻结策略](evidence/launch-policy.json) · [32 组整曲记录](evidence/launch-evaluation.json)

**本轮没有达到 94/94。** 两版最高均为 93/94。减少了连锁失误，却增加了分散失误和调压后的弱基频窗。此版本保留为可选实验，未替换既有策略。

[事后同起点复演](evidence/launch-followup.json) 按新增后继失误最多的动作选中第 40 音。在 31 场中只撤掉这一次起弓改变，后两音照常根据新反馈决策。第 40–42 音通过场次从 31、0、31 变为 29、31、31。直接取消会损伤两个原本稳定的音。这些离线分支不计入整曲成绩。

| 指标 | 延迟确认 | 自适应起弓 |
|---|---:|---:|
| 全部场景整曲通过 | 0/32 | 0/32 |
| 机械通过 / 完奏 | 29/31 | 28/31 |
| 通过音符 | 2799/2914 | 2809/2914 |
| 稳定窗 | 77289/78926 | 77549/78926 |
| 全曲前段弱基频窗 | 645/28396 | 656/28396 |
| 跨音调压后未过音符 | 96/2043 | 89/2043 |
| 跨音调压后前段弱基频窗 | 580/19872 | 596/19872 |
| 调压后前段从达线跌到线下的音 | 10 | 1 |
| 分散失误 / 连锁起点 | 84 / 16 | 101 / 2 |

共 10 场通过音数增加，10 场持平，11 场减少。以场景为单位的双侧符号检验 p = 1。按相同谱位统计，96 音改善，86 音退步，其中 85 音成为新增分散失误。新增整曲达标 0 场，原本达标后退步 0 场。双方各有 1 场未取起弓，保留在整曲分母中。连续演奏会改变后面的手和弦的状态，逐音差异无法单独归因于本音动作。

**怎么选动作。** 在前一阶段的 24 场原始演奏中，对 648 个相同起点各试 10 组触弦点、弓压、起弓时刻、加速时长和手指支撑。6,449 组执行，31 组不可用。至少有 16 个场景支持、未损伤已通过音、握弓安全、前段弱窗与跌落次数均未增加的方案，才进入候选。最近三个音的稳定窗、基频能量、音偏、滑移、指腹力和峰值弓压参与排序。对实际路径再次检查弓架间隙，并按 1 毫秒控制步长保持弓程。共执行 648 次。在相同历史上分别去掉声音相似度、手部相似度、只保留上一音，分别改变 65、15、6 次起弓决定。这是决策复核，未重新模拟删去反馈后的整曲。

**验收。** 失误前后两音内没有其他失误才算分散，后两音内还有失误则算连锁起点。78000–78031 在策略冻结后逐场配对。每场只做 4 次半秒空弦校准，开曲后不试演、不回退。保留原有录音、音准、时序、握弓和关节判据。调压分析固定使用对照组相邻弓压指令相差至少 20 mN 的位置，统计评分区起始 200 毫秒内基频能量占比低于 38% 的窗口，短音仅统计实际评分区。另计从达线跌至线下的音，区分持续偏弱和短时衰减。

**复现。** 完整仓库、锁定依赖、Python 3.12、LF、Bash，试听页另需 FFmpeg。Windows 全量回归 327 项，新增 32 项通过，16 条既有失败记录与上阶段相同。对 10 份旧录音单独复判，784 个音的通过结论和稳定窗计数一致，414 个音仍有浮点字段差异。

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

### 第十四阶段 · 调压后的短时基频衰减

[同起点训练](evidence/decay-training.json) · [初版策略](evidence/decay-policy.json) · [64 组对照](evidence/decay-evaluation.json) · [延迟确认策略](evidence/decay-confirm.json) · [24 组新场景](evidence/decay-confirmation.json)

**零复练 94/94。** 初版整曲通过 2/64，同场景第十三阶段通过 3/64。初版达标场景为 74001、75020，其中 2 场与旧策略的原始录音完全一致。延迟确认版另测 24 场，通过 1 场，同场景旧策略通过 1 场。两次实验分开报告。每次独立取弓，试四根空弦各 0.5 秒，随后连续演奏 96 秒。没有复练、分支或回退。取弓失败计入整曲分母，逐音只统计两组均拉完的场景。

下表从第十三阶段修订版指向新控制器。前两行是初版，第三行是观察到 74008 退步后设计的延迟确认版。前段取原计分持续段的前 200 毫秒，短音截到持续段末尾。低基频按低于 38% 的窗口计，跌破按从合格水平降至门槛下的音符计。稳定窗比例仍须至少 95%。分散失误和连锁起点沿用前一阶段定义。新增分散失误仅计旧策略通过的谱位。

| 场景 | 拉完 | 整曲通过 | 通过音数 | 前段低基频窗 | 前段跌破 | 分散失误 | 连锁起点 | 机械通过 | 新增分散失误 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 74000–74031 | 32 | 2 → 1 | 2879 → 2896 | 789 → 673 | 25 → 18 | 102 → 93 | 14 → 10 | 31 → 31 | 7 |
| 75000–75031 | 31 | 1 → 1 | 2797 → 2804 | 634 → 600 | 19 → 13 | 103 → 90 | 8 → 11 | 29 → 29 | 13 |
| 76000–76023 | 24 | 1 → 1 | 2176 → 2182 | 488 → 466 | 8 → 7 | 62 → 56 | 10 → 10 | 22 → 22 | 2 |

**对照与风险。** 初版在 21 场触发 23 次，改善 50 音，退步 26 音。74008 第 27 音调压后，第 30 音未过，旧策略该场为 94/94。延迟确认版在 5 场触发 5 次，7 次暂缓中取消 4 次，改善 8 音，退步 2 音。弓、手和弦的状态连续继承，后续谱位的差别不能单独归因于当前音。两个策略都保留为可选项。

**延迟确认版的边界。** 76009 达标，录音与旧策略完全相同。24 场中 4 场通过音数增加，20 场持平。5 个实际调压音有 3 个由失败变为通过，其余 2 个继续通过。新增分散失误在 76000 的第 36 音、76023 的第 43 音。按实际历史分别去掉声音相似度、手部相似度，或只保留上一音，各改变 1 次候选选择。此项诊断只比较决策，不代表整曲因果效果。

**动作与学习。** 用第十三阶段的 40 个场景开发，37 场原始录音逐样本复现，另 3 场复现取弓拒绝。471 个相同起点各比较 12 个压力和触弦点方案，历史与握弓检查后保留 465 个样本。按场景留一选择干预阈值。在线比较最近三个音的基频、稳定窗、音偏、滑移、指腹力和弓压，并检查本音已听到的声音。至少两次匹配的救回记录、附近样本无稳定音退步且接触安全，才考虑调压。短音在 180 毫秒检查，长音在 200 毫秒检查弱起音，300 毫秒检查持续衰减。延迟确认版对 300 毫秒时仍有 43% 以上基频能量的候选再听 100 毫秒。只在周期性、滑移和下降趋势均支持时执行。43% 用于选动作，不参与验收。

**复现。** Windows 全量 295 项，新增 23 项通过，16 条既有失败记录与第十三阶段相同。完整回归依赖仓库旧媒体。请在完整仓库副本和新目录中运行，使用锁定依赖、Python 3.12、Bash、LF 换行，生成试听页另需 FFmpeg。Windows 与其他平台的浮点复演可能不同。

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

### 第十三阶段 · 调压后能把基频稳定下来吗？

[训练](evidence/fundamental-training.json) · [初版策略](evidence/fundamental-policy.json) · [首轮](evidence/fundamental.json) · [握弓复演](evidence/fundamental-support.json) · [弓内复演](evidence/fundamental-recovery.json) · [修订版](evidence/fundamental-revised.json) · [验证](evidence/fundamental-second.json) · [复核](evidence/fundamental-validation.json) · [追加对照](evidence/fundamental-extended.json) · [单组测试](evidence/fundamental-qualification.json)

**最高 93/94 音，修订版整曲通过 0/40 场。** 24 场配对测试中，修订版通过 2,169/2,256 音，原策略通过 2,054 音。按首要失误原因统计，基频偏弱从 114 音降至 52 音。每场独立取弓，试四根空弦各半秒，再连拉 96 秒。验收使用原始 24 kHz 录音，基频能量占比门槛为 38%，每音至少 95% 的持续窗须同时满足声学要求。仍须通过起收音、揉弦和整曲机械检查。首演无复练、分支或回退。

各行从第十一阶段修订版指向本轮候选。首批用于后续开发，第二、三批在冻结修订策略后运行，第四批是看到第二批结果后追加的独立测试。每批 8 个场景。

| 版本与场景 | 通过音数 / 752 | 基频偏弱 | 连锁失误 | 分散失误 | 三音全过 / 736 | 机械通过 / 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A · 69000–69007 | 663 → 714 | 65 → 18 | 17 → 3 | 57 → 32 | 502 → 626 | 8 → 2 |
| B · 70000–70007 | 683 → 722 | 43 → 20 | 11 → 4 | 50 → 22 | 548 → 653 | 6 → 8 |
| B · 71000–71007 | 678 → 729 | 41 → 14 | 23 → 4 | 36 → 16 | 554 → 673 | 7 → 8 |
| B · 72000–72007 | 693 → 718 | 30 → 18 | 9 → 3 | 43 → 28 | 573 → 638 | 7 → 7 |

**怎样看失误。** 一个失误音之后的两音内再次失误，记一个连锁起点。前后各两音没有其他失误才算分散失误。这两项不能相加当成失误总数。三音窗口每次前进一音，存在重叠。B 版 20 场通过音数提高，2 场持平，2 场下降。185 个谱位由失败变为通过，70 个反向变化。第 53、89 音在 B 版配对测试中全部通过，第 14 音失误由 4 增至 5。第 86 音仍有 6 次失误。72000 的第 40 音指腹卸力一步，该场机械未过。

**动作如何更新。** 68000–68015 上先轮换加速和接触点，再轮换两组各四种候选。共 6,016 个训练音，其中后 3,008 音进入拟合。训练按相同指法、弦位和弓向的连续三音匹配。在线控制器读取最近三音的录音、音偏、稳定窗、握弓滑移、指腹力和弓压峰值。它综合当前音、后两音的失误风险与基频余量，调整压力、加速和距琴桥的位置。速度按毫秒时钟补偿，每个谱位与原策略的终点差小于 10⁻⁹ 米。控制器只读取已发生的声音，未来只读取乐谱和计划动作。

**换弦与弓内补救。** A 版六场在第 71 或 80 音卸力。复现初版八场录音与动作，比较 5 类手势各 6 种握弓方案，共 240 次。另在 135 个开发起点比较 6 种弓内补救，共 810 次。B 版在 240 毫秒复查长音的基频，若基频已回升或握弓余量不足则放弃干预。24 场中触发 59 次。固定实际历史，分别移除声音或手部相似度，动作选择改变 42 和 12 次。仅保留新排序器上一音的历史会改变 11 次。这些是决策差异，无法单独证明每种信号对整曲的因果贡献。

**额外单组测试。** 73000–73015 只运行 B 版，13 场拉完，11 场通过机械检查，3 场取弓碰架。全部计入整曲分母，未并入配对比较。70005、71003、71007、73012 均为 93/94，分别只差第 25、3、14、30 音。其中 71007 的第 14 音未过音准，其余三场的失误主因均为基频偏弱。新策略仍须显式启用。机械检查覆盖仿真碰撞体和关节，不涉及逐帧网页网格检查。

**回归与复现。** Windows 上运行 272 项测试，22 项新增测试通过，16 条旧失败记录与第十二阶段相同，涉及历史录音浮点复现、取弓、握弓和姿态。使用完整仓库、Python 3.12、锁定依赖、LF 换行和 Bash。在副本与新目录中运行，生成试听页需要 FFmpeg。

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

### 第十二阶段 · 一次减压会把失误推到下一弓吗？

[训练记录](evidence/coordination-training.json) · [初版策略](evidence/coordination-policy.json) · [首轮](evidence/coordination.json) · [独立验证](evidence/coordination-confirm.json) · [握力保护](evidence/coordination-guard.json) · [筛选策略](evidence/coordination-screen.json) · [最终验证](evidence/coordination-final.json)

**24 场新策略首演中，最高 91/94 音，整曲达标 0 场。** 所有场景均从随机弓架独立取弓，试四根空弦各 0.5 秒，随后连续拉 96 秒。首演中没有复练、复制或回退。验收仍要求逐音通过并满足整曲机械检查。新控制器保留为可选实验。每行箭头由同场景第十一阶段修订版指向候选策略。

| 场景与版本 | 通过音数 / 564 | 连续三音全过 / 552 | 连锁失误 | 指腹卸力步数 | 候选最佳 / 94 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 64000–64005 · A | 521 → 514 | 436 → 419 | 6 → 8 | 0 → 1 | 89 |
| 65000–65005 · A | 508 → 520 | 395 → 431 | 7 → 7 | 0 → 0 | 90 |
| 66000–66005 · B | 513 → 508 | 413 → 405 | 10 → 12 | 0 → 0 | 91 |
| 67000–67005 · C | 513 → 503 | 422 → 386 | 14 → 11 | 2 → 0 | 86 |

连续三音从每个可用的谱位开始，窗口重叠。某音失败且紧接的两音中至少一音失败，记一次连锁失误。分散的失误也会打断连续通过的片段。C 版虽少了 3 次连锁失误，三音全过的片段也少了 36 个。第 11–13 音全过的场次从 3 增至 4，但全曲基频偏弱的音从 25 增至 39。仅看连锁失误容易误判整曲表现。

**怎样选动作。** 从前两批第十一阶段实验找出 16 段反复出错的乐句。在 63000–63013 的 224 个相同起点上各比较 4 种起弓与持续弓压方案，训练分支共 896 次。每次都继续演奏至最后一次改动后的第二音。握弓检查后保留 211 组。按整场留出选择参数。在线控制只读取最近最多 4 音的录音指标、滑移、最低指腹力和峰值弓压，匹配当前及后续谱面与计划动作，比较 3–5 音的收益、失误及整段通过情况。每一弓都按新反馈修正幅度，握弓余量不足时取消后续方案。

**为什么保留失败结果。** A 版两批使用同一冻结策略。B 版收紧后续退步风险限制，在指腹余量低的换向长音中维持小指支撑。64001 单独复测从 82 音升至 89 音，第 79 音最低指腹力恢复至 0.364 N。该场原对照为 90 音，复测不计入表格。C 版沿用握力保护，对两个初版批次中各有至少 4 次复演、都获益且都无新增失败的动作放宽单个后续音的预测风险限制。仅两类动作入选，实际匹配依据为乐谱和手势。最终独立场景为 67000–67005，前三批已用于开发或诊断。

**事后复演。** [首轮](evidence/coordination-probe.json) · [独立验证](evidence/coordination-probe-confirm.json) · [握力保护](evidence/coordination-probe-guard.json) · [最终验证](evidence/coordination-probe-final.json)。复现原演奏的边界状态、指令和原始 PCM，再撤销一次决策并让后续反馈照常工作。前两批共 70 次局部对照中，4 次救回当前音却丢失后续音。片段可能重叠，不能把局部收益相加当成整曲收益。最终验证 558 个相邻边界连续，包含取弓共检查 2,354,200 步，最大滑移 1.875 mm，最低指腹力 0.100 N。机械检查针对仿真碰撞体和关节，未逐帧检查网页网格。

**最终检查。** C 版 16 次局部复演仅救回 1 音，新增 7 次失误。固定已有反馈、只取消声音匹配时有 4 次动作选择改变，只取消手部匹配时为 0 次。手部信号仍用于直接调节力度和取消高风险动作。这次结果不足以证明手部相似度匹配有效。全量回归运行 250 项，新增 17 项全部通过，16 条失败记录与第十一阶段一致，涉及历史浮点数据、取弓、握弓及姿态复现。

**复现。** 使用 Python 3.12、锁定的依赖、LF 换行、Bash 和新目录。以下命令会重新生成训练和验证记录，在副本中执行。导出带声音的页面需要 FFmpeg。不同机器的数值差异可能影响精确复演。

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

### 第十一阶段 · 一弓之内能救回弱音吗？

[配对训练](evidence/traction-training.json) · [冻结策略](evidence/traction-policy.json) · [初版对照](evidence/traction.json) · [独立验证](evidence/traction-confirm.json) · [第 11 音复演](evidence/traction-probe.json)

**修订版在六个新场景中多通过 4 音，稳定窗增加 109 个，整曲仍为 0/6。** 两轮分别对照同场景的第十阶段策略。每组都独立取弓，试四根空弦各 0.5 秒，再连续演奏 96 秒。首演中没有分支、回退或复练。仍要求 94 音及整曲机械检查全部通过。每行的箭头均从该轮对照组指向实验组。

| 场景与版本 | 通过音数（共 564） | 稳定窗（共 15,276） | 实验组最好一场 | 指腹卸力步数 | 整曲达标 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 61000–61005 初版 | 512 → 513 | 14,538 → 14,449 | 91/94 | 0 → 1 | 0/6 → 0/6 |
| 62000–62005 修订版 | 509 → 513 | 14,310 → 14,419 | 88/94 | 0 → 0 | 0/6 → 0/6 |

**从听到弱音到调压。** 在 60000–60007 的 109 个起弓状态上，各比较 8 个动作。共 872 次训练分支，每次核对前 200 ms 的录音和最终弓程。演奏时保留三音规划。起弓 200 ms 后，用已听到的基频占比、弦位、计划触弦点和握弓余量判断是否短暂卸压，调整弓速及触弦点。弓速先增后减或先减后增，保持总行程。280–440 ms 每 20 ms 复核一次，单次调压最多 0.012 N，滑移达到 1.5 mm 时暂停微调。

**换弦前先调整握力。** 初版在 61005 第 31 音刚开始就出现了一步指腹卸力。修订版缩小了纠音范围，并在满足握力和换向条件的长音末尾用 74 ms 逐渐过渡到下一弓的握力。单独复测 61005 从 80 音升到 87 音，第 31 音最低指腹力为 0.419 N。该复测不计入两轮成绩。

**独立验证。** 4 场提高，62005 从 81 音升到 88 音，62000 和 62002 各退步 4 音。按谱位统计，33 音恢复、29 音退步。修订版触发 31 次弓内调整和 90 次调压，仍有 26 音基频偏弱、22 音音色不稳、2 音音偏超限、1 音节奏不合格。逐音核对原始录音、反馈指令和 558 个相邻音边界的运动与声学状态。含取弓共检查 2,359,800 步，最大滑移 1.949 mm，最低指腹力 0.119 N。机械检查覆盖仿真碰撞体和关节，未逐帧检查网页模型。新策略需显式启用 `--traction` 和修订开关 `--settle`。

**第 11 音为何退步？** 正式验证结束后，六场前 13 音的波形与边界状态均精确复现。分别从第 10 或 11 音开头复制状态，只在该音取消跨音调压、弓内纠音或两者，再按原策略拉两音。单独停用第 11 音的弓内纠音未救回 4 次退步中的任何一次。取消该音起弓前的减压救回了 62002、62003 的第 11 音，但 62002 的第 13 音又失去了基频。后续研究应同时检查相邻音的得失。以上分支仅用于事后诊断。

**复现。** 使用 Python 3.12、项目锁定的依赖和 Bash，保留文件的 LF 换行。以下命令使用新目录。沿用冻结策略时跳过会改写训练记录和策略的前两行。导出带声音的页面需要 FFmpeg。Windows 本次完整回归运行 233 项，新增 10 项通过，保留 16 条改动前已存在的失败记录，涉及历史录音的浮点差异以及取弓、握弓和姿态复现。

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

### 第十阶段 · 上一弓怎样影响下一音？

[三音训练记录](evidence/phrase-training.json) · [冻结策略](evidence/phrase-policy.json) · [整曲对照](evidence/phrase.json)

**零复练首演最高 89/94 音，0/6 场整曲达标。** 在 59000–59005 六个新场景中，两组各自从随机弓架取弓，用同一套避碰规划，各做四次独立的 0.5 秒空弦测量。每场正式演奏连续 96 秒。验收要求 94 音的音准、音色、节奏、揉弦和握弓全部合格，整曲还要通过机械检查。

| 策略 | 通过音数 | 完成演奏 | 整曲达标 | 指腹卸力步数 |
| --- | ---: | ---: | ---: | ---: |
| 第九阶段修订版加弓架避碰 | 504/564 | 6/6 | 0/6 | 0 |
| 跨音反馈 | 509/564 | 6/6 | 0/6 | 0 |

**净增 5 音，但持续发声仍有退步。** 5 场的通过音数提高，59003 从 90 音降至 80 音。稳定分析窗从 14,418/15,276 降至 14,261/15,276。新策略剩下 38 音基频偏弱、16 音音色不稳、1 音音偏超限。第 57 音在 4 场失败。跨音策略目前只通过 `--phrase` 启用，原策略仍可独立使用。

**如何学习。** 在 58000–58005 六个开发场景中，从 18 个容易失误的位置各取相同的起始状态，对照原弓压、减压和加压。只改变第一弓，连拉三音。108 组中有两组的前序握弓不安全，保留原记录，另外 106 组用于估计动作收益。按场景轮流留出选择参数，重叠窗口的分数只用于训练。

**演奏时如何选择。** 读取最近最多三音的稳定窗比例、基频占比、音偏、弓根滑移、最低指腹力和峰值弓压。用当前音与后两音的琴谱和原计划匹配训练样本，比较三音累计收益。只执行当下这一弓，收音后重新判断。无足够依据或握弓余量不足时沿用原动作。演奏中没有仿真分支、重试或未来录音。原有 20 ms 听音控制仍然生效。

**影响延续了多久。** 33 次调压中，11 音恢复、4 音新增失误。按最近一次调整划分，随后两音内恢复 4 音、新增失误 7 音，更远的位置恢复 28 音、新增失误 27 音。这是同一谱位的对照，无法将后续变化归因于某一次调压。使用同一实测历史重算，分别去掉声音匹配、手部匹配或只看本音时，动作选择有 16、5、18 次不同。这些重算只比较选择，不代表重新演奏的成绩。

**连续性检查。** 跨音组核对 558 个相邻音边界的关节与手部状态、四弦波形缓冲区和琴体滤波状态。含取弓共检查 2,355,600 个仿真步，44 个关节最小限位余量 0.512°，最大滑移 1.889 mm，最低指腹力 0.0965 N。机械检查覆盖 MuJoCo 碰撞体、关节限位与弯曲方向，未逐帧检查网页模型。

运行 `python -m tools.phrase_report --html run_x.html` 可查看无声对照页。完整复现需 FFmpeg 和新的输出目录。前两条命令用于重新生成仓库中的训练记录与策略，可直接使用冻结文件跳过。最后一条命令从原始 WAV 复核听音、评分、跨音决策及行程，并导出带试听的对照页。

```bash
python -m tools.phrase_fit --out run_x/training --jobs 4
python -m tools.phrase_fit --from-runs run_x/training
shared="--mode debut --clear-rack --profile evidence/adaptation-profile.json --policy evidence/selection-policy.json --tone evidence/resonance-policy.json --debut evidence/debut-revised.json --first 59000 --count 6 --jobs 4"
python -m tools.field_audit $shared --out run_x/control
python -m tools.field_audit $shared --phrase evidence/phrase-policy.json --out run_x/debut
python -m tools.phrase_report --root run_x --report run_x/results.json --sound --html run_x/comparison.html
```

### 第九阶段 · 换一把弓，能直接拉完整曲吗？

[第一批首演](evidence/debut.json) · [起弓筛选](evidence/debut-training.json) · [修订策略](evidence/debut-revised.json) · [独立复核](evidence/debut-confirm.json) · [弓架避碰补测](evidence/debut-clearance.json)

**还不能稳定做到。** 每个场景都重新扫描并抓取随机摆放的弓。正式演奏前，每根空弦各试 0.5 秒，四次测量都从同一份取弓后状态独立开始。两种策略得到相同的四次测量。演奏中不重试、不预演下一音，也不读取场景编号或扰动时刻。验收仍要求连续 96 秒、94 音全部通过。

| 场景 | 策略 | 通过音数 | 完成演奏 | 整曲通过 | 指腹卸力步数 |
| --- | --- | ---: | ---: | ---: | ---: |
| 57000–57005 | 第八阶段加防滑保护 | 506/564 | 6/6 | 0/6 | 3 |
| 57000–57005 | 第一版 | 494/564 | 6/6 | 0/6 | 6 |
| 58000–58005 | 第八阶段加防滑保护 | 418/564 | 5/6 | 0/6 | 1 |
| 58000–58005 | 修订版 | 416/564 | 5/6 | 0/6 | 0 |

**第一版为什么退步？** 用 56000–56005 的失误找出 25 类起弓动作。在简化的弦振动模型里，针对每个弓压和触弦点组合模拟 16 组扰动，比较第 300 ms 附近的基频、音高、电平和相干性。24 组候选进入整曲试验，结果只有 476/564 音通过，六场都出现握弓问题。按实际演奏反馈只留下 4 条调整规则，同时加入收弓时提前握紧和揉弦纠偏。换到第一批新场景后，28 音恢复，40 音新增失误。短时声学预测无法保证整段稳定，前一弓还会改变后续手和弦的状态。

**第二批独立复核。** 将第一批纳入开发，固定原起弓触弦位置，只在重复失误时迁移至少两个场景成功演奏过的弓压。对于反复失握的换弦动作，适当延长转腕时间。新一批恢复 25 音，新增失误 27 音。修订版拉完整曲的五场共检查 1,958,800 个物理步，44 个关节最小限位余量 0.512°，弓根最大滑移 1.794 mm。仍有 31 音基频偏弱、22 音音色不稳、2 音音偏超限、1 音节奏失误。保留原策略为对照，实验结果没有证明修订版能提高首演通过率。

**碰撞与补测。** 58003 两次首演都在 2.7615 秒发生右前臂与托座碰撞，仿真立即中断。独立重跑验证了中断前两个音的判定与碰撞记录，剩余 92 音仍计入分母。补测根据扫描结果沿整曲预测前臂与弓架的间距，搜索肘部姿态和触弦位置。四种转动上限分别测试一次，均避开碰撞并拉完 94 音，但每次都发生过指腹卸力。四次分别通过 82、79、77、75 音。优先按握弓安全、再按通过音数选择试听。选中方案通过 77/94 音，指腹卸力 2 步，最小规划间距 5.96 mm。这是同场景补测，未替换首演。 机械检查覆盖 MuJoCo 碰撞体、关节限位及屈伸方向，未逐帧核验网页渲染网格。

仅生成无声对照页可运行 `python -m tools.debut_report --revised --html run_ix.html`。完整复现需要 FFmpeg 和全新的输出目录。命令按仓库内冻结记录核验策略，补测单独生成报告。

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

### 第八阶段 · 能在一弓之内救回一个音吗？

[逐音对照](evidence/resonance.json) · [分支试验](evidence/resonance-training.json) · [冻结策略](evidence/resonance-policy.json) · [实时纠音](monobow/resonance.py) · [揉弦纠偏](monobow/intonation.py)

**40 次实时纠音，直接救回 13 音，误伤 1 音。** 每次触发后，从本音开始前的同一仿真状态再拉一次，只关闭这次纠音。两次的前 200 ms 录音和运动记录必须一致，原有音高和音量反馈照常运行。其余 4 音两次都通过，22 音两次都失败。对照结果只用于分析。

机器人在 55000–55005 的前 35 音中找到 33 次基频偏弱的机会，每次用 MuJoCo 试 9 种动作。只有至少两个场景受益、没有破坏原本合格的音且未出现机械失误的方案才能入选。最终只学到了 G、D 两弦的方案。长度至少一秒的音拉到 200 ms 时，若最近 40 ms 的音量、音高和相干性可靠，且基频占比分别低于 33% 或 35%，机器人就短暂减压，移动触弦点并成对调速，保持本音总行程。验收的基频门槛仍为 38%。

**冻结后在 56000–56005 测试。** 同一场景共用相同的随机弓架、材料条件和四次试弓读数。下表全部按 6 × 94 音计，未进入正式演奏的场景也计入分母。

| 策略 | 首演通过音数 | 首演整曲 | 复练后通过音数 | 复练后整曲 |
| --- | ---: | ---: | ---: | ---: |
| 第七阶段 | 504/564 | 0/6 | 376/564 | 4/6 |
| 弓内实时纠音 | 510/564 | 0/6 | 376/564 | 4/6 |

整曲首演的对应位置有 37 音恢复通过，31 音新增失误，净增 6 音。前序动作会改变下一音开始时的手和弦状态，因此这个差值与单音对照不同。两种策略都通过验收的 4 组中，复练试奏共 468 → 446 次，包含每音第一次试奏。每音最多试 32 次，复练成功后重新取弓，连续演奏 96 秒。

**另做的补充实验使用了这批失误，单独统计。**

- 首演增加防滑保护。当 200 ms 内弓根滑移达到 1.5 mm，取消本次纠音。共取消 6 次，通过 513/564 音，握弓失误由 4 音变为 2 音。滑移达到 2 mm 或任何指腹卸力仍判失败。
- 复练时从测得的音偏中扣除预期揉弦。场景 56005 的第 30 音在补充复练后，音偏 P95 由首演的 19.67 降到 10.51 音分，仍有 5.75 Hz 揉弦。场景 56003 的第 54 音曾在换弦后 2.5 ms 卸力。机器人把握力调整提前到第 53 音收弓前 74 ms，两个音连起来重新验证，随后通过整曲。
- 揉弦纠偏加收弓准备共通过 6/6 组，计 658 次试奏。通过的整曲共核验 2,355,800 步，44 个关节最小限位余量 0.512°，最大弓根滑移 1.8868 mm，允许接触处最大重叠 0.0264 mm。检查覆盖 MuJoCo 碰撞几何，网页网格未逐帧验证。

从仓库记录生成无声对照页。点「救回」或「误干预」对比两条基频曲线，点「复练中断」查看失败候选。

```bash
python -m tools.resonance_report evidence/resonance.json --html MonoBow-Resonance.html
```

<details>
<summary>重新拟合策略、运行完整对照并生成带声音的交互页</summary>

在 Bash 中使用新的输出目录。首行读取已存的 297 次候选试验。要用 MuJoCo 重跑开发集，将首行的 `--training evidence/resonance-training.json` 换为 `--simulate run_training --jobs 4`。嵌入整曲试听需要支持 libmp3lame 的 FFmpeg。单音试听使用原始 WAV。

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

### 第七阶段 · 换了琴弓，哪些动作值得沿用？

[逐音对照](evidence/selection.json) · [冻结策略](evidence/selection-policy.json) · [动作选择](monobow/selective.py) · [独立重载](evidence/selection-reloaded.json)

**这次改善最明显的是换弦失误后的恢复。** 在场景 55003，第 48 音的听觉稳定窗达到 25/25，指腹却在 2 ms 时卸力。机器人回到第 47 音，提前调整握力和五指分力，再把两音连起来验证。两音各计两次试奏。原策略在第 48 音用尽了 32 次机会。

| 方案 | 首演通过音数 | 复练后通过音数 | 复练后整曲通过 | 共同通过的 4 组中，额外试奏次数 |
| --- | ---: | ---: | ---: | ---: |
| 第六阶段策略 | 491/564 | 376/564 | 4/6 | 147 |
| 选择性迁移与跨音纠错 | 492/564 | 564/564 | 6/6 | 102 |

**首演仍有瓶颈。** 用第六阶段的六组配对记录学习何时修正指位、弓压或换弦支撑，再冻结策略。在 55000–55005 六个场景中，新旧策略在每个场景下的随机取弓条件和四次空弦读数都相同。共采纳了 24 次读数中的 20 次。选择器只能看到计划动作、预计入弓姿态和读数，不能读取场景编号或未来结果。两种策略首演整曲均为 0/6。其中 2 组的通过音数增加，4 组减少。合计恢复 42 音，新增 41 个失误。在首演动作发生变化的 88 个音中，18 音恢复、13 音退步。持续运动时，前序调整也会影响后续音。

**复练结果的适用范围。** 看到原策略在 55000、55003 两组中断后，我们才加入跨音纠错。每音仍最多试 32 次，全部候选计入对应音符。在双方均通过的四组中，试奏总数从 523 次降至 478 次。扣除每音首次尝试后，额外试奏减少了 30.6%。其中 55002 一组就节省了 33 次。中断场景未进入正式演奏，计划音数仍计入分母。新策略六组共试奏 734 次，单音最多 13 次。六组验收都一次取弓成功，随后连续演奏 96 秒。还需用另一批环境评估复练策略的泛化能力。

**机械与重载复核。** 六次验收共检查 2,358,400 个仿真步（含取弓），44 个关节的最小限位余量 0.512°，最大弓根滑移 1.8698 mm，指腹卸力 0 步。允许接触处最大软接触重叠为 0.0271 mm。检查覆盖 MuJoCo 碰撞几何，未核验网页渲染网格。分别重载这六份技能，不再试弓或复练，重新取弓后的逐音动作与反馈记录和录音样本均与对应验收一致。

用仓库记录生成无声对照页。点击「复练中断」查看第 48 音，点选下方候选比较握弓、滑移与声音反馈。

```bash
python -m tools.selection_report evidence/selection.json --html MonoBow-Selection.html
```

<details>
<summary>重新拟合、验证原始录音、生成可试听的对照页并重载技能</summary>

使用新的输出目录。嵌入音频需要支持 libmp3lame 的 FFmpeg。最后两步要求六组均已通过验收并保存技能。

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

### 第六阶段 · 换了琴弓，四次试弓能改善首演吗？

[逐音对照](evidence/adaptation.json) · [冻结的动作库](evidence/adaptation-profile.json) · [动作筛选](evidence/adaptation-training.json) · [试弓筛选](evidence/adaptation-calibration.json) · [迁移策略](monobow/adapt.py)

在同一份《欢乐颂》琴谱上，机器人用前一阶段 30 组记录找出常见失误，再从其中 3 组环境里筛选能跨环境复用的动作和试弓参数。冻结策略后，用未参与开发的 54000–54005 六组仿真做配对测试。每组改变弓架位置和朝向、弓重和重心、松香摩擦、弓毛接触刚度、弦张力与测距噪声，演奏中还会出现一次短时张力扰动。

| 演奏方式 | 通过音数 | 通过率 | 逐音音偏 P95 的中位数（音分） | 整曲通过 |
| --- | ---: | ---: | ---: | ---: |
| 直接复用原动作 | 437/564 | 77.5% | 3.48 | 0/6 |
| 共享动作库与在线反馈 | 481/564 | 85.3% | 2.99 | 0/6 |
| 加上试弓校准，直接首演 | 492/564 | 87.2% | 1.46 | 0/6 |
| 校准、复练后重新取弓验收 | 564/564 | 100.0% | 1.40 | 6/6 |

**试弓本身的效果看中间两行。** 从取弓后的同一状态分出四次独立仿真，每根空弦各拉 0.5 秒。24 次读数中采纳 21 次，其他保留原指位。只对按弦音修正目标落点。加入校准后，43 音恢复通过、32 音新增失误，净变化 +11 音。音偏统计只包含能测出音高的音，逐音通过率的分母包含计划内所有音。

**首演和复练分开验收。** 首演中有 4 个物理步出现指腹卸力，握弓失稳仍会否决整曲。复练在仿真分支上共试奏 747 次（含每音第一次尝试），每音最多 32 次。正式验收重新取弓，连续演奏 96 秒，中间不重置。用原始 24 kHz 录音重新评分，对迁移策略逐步检查 44 个关节的限位、屈曲方向与接触。结果只覆盖这首曲子和这些仿真环境。

**看一次握弓失误。** 点击「定位握弓修正」跳到场景 54003 第 80 音。首演时声音稳定窗达到 25/25，右手指腹却有一个物理步卸力。复练前十次都没握稳，第十一次放慢转腕、调整支撑后才通过。六组验收的最大弓根滑移小于 1.858 mm，44 个关节的最小限位余量为 0.512°。检查覆盖 MuJoCo 模型，不涵盖网页渲染网格。

[独立重载复核](evidence/adaptation-reloaded.json) 覆盖全部 6 组。第 29 音和第 61 音的入弓位置只差约 3.6 mm，旧记忆按厘米取整，两个场景重载后选错弓压。新记忆保留毫米级弓位和反馈控制方式，不保存曲谱序号。重新载入各场景已验收的动作库，无需再次校准或复练，重新取弓后所有逐音记录和录音样本均与上次验收一致。这检验了相同环境下的记忆复现能力。

用仓库中的记录生成无音频对照页。选择场景和「试弓前后」，点击「下个差异」可查看同一位置的四次判定。

```bash
python -m tools.adaptation_report evidence/adaptation.json --html MonoBow-Adaptation.html
```

<details>
<summary>重新训练、复核录音和生成带声音的对照页</summary>

可选的重新训练会写入新目录。要使用新动作库，请把下方两处配置文件路径都改为 `run_ensemble/frozen.json`。

```bash
python -m tools.ensemble --out run_ensemble
python -m tools.probe_fit --out run_ensemble/calibration.json
python -m tools.probe_fit --profile run_ensemble/profile.json --calibration run_ensemble/calibration.json --out run_ensemble/frozen.json
```

以下命令使用随仓库提供的冻结策略，各轮输出目录需尚未创建。最后一步逐音核对原始 WAV，使用带 libmp3lame 的 FFmpeg 嵌入试听音轨。切换策略时保留播放进度。

```bash
python -m tools.field_audit --mode direct --first 54000 --count 6 --jobs 4 --out run_holdout/direct
for policy in uncalibrated adapt refine; do
  python -m tools.field_audit --mode "$policy" --profile evidence/adaptation-profile.json --first 54000 --count 6 --jobs 4 --out "run_holdout/$policy"
done
python -m tools.adaptation_report run_holdout --profile evidence/adaptation-profile.json --out run_holdout/report.json --html MonoBow-Adaptation.html --sound run_holdout
```

独立复演会在新进程中按场景读取各自的技能库，核对录音样本、逐音动作、反馈、接触和关节检查结果。

```bash
python -m tools.field_audit --mode retained --memory run_holdout/refine --first 54000 --count 6 --jobs 4 --out run_holdout/retained
python -m tools.reload_audit run_holdout --out run_holdout/reloaded.json
```

</details>

### 第五阶段 · 换一把琴弓，还能拉准吗？

[听复练后的整曲](docs/media/field.wav) · [30 组对照](evidence/field.json) · [原条件下的记忆复现](evidence/field-recall.json) · [复练记录](evidence/field-practice.json) · [重载后的逐音复核](evidence/field-retained.json)

**先听第 71 音。** 在场景 53000 中，琴弦张力在第 71.05 秒开始短时变化，最大相当于降调 18 音分。从完全相同的起弓状态单独重拉这一个音，关闭听觉纠偏时只有 18/25 个稳定窗通过，音偏 P95 为 17.32 音分。开启后，机器人在 240 ms 听出偏低，先把左手落点移动 1.58 mm，再做两次调整。最终 25/25 个窗通过，音偏 P95 降到 10.50 音分。下面的命令可用现有数据在本地生成交互页。打开后点「定位纠偏音」，再按播放键。

```bash
python -m tools.field_report evidence/field.json --recording docs/media/field.wav --html MonoBow-Field.html
```

- **记住什么**　按音高、时值、弓位和上一个动作检索经验。保留动作、声音特征、失败原因与修复策略的成败次数。记忆不保存小节号、音符序号或仿真快照。原条件下仅靠检索就能还原第四阶段 94 音，录音逐采样一致。
- **怎样练习**　先听声音、检查握弓，再从演奏前的状态分支试错，每音最多 32 次。换弦之初就失去指腹接触时，尝试提前一音改变握力，两个音必须在同一分支一起通过。场景 53000 经 143 次试奏后，从重新取弓开始连续演奏，再从磁盘加载技能独立复演。两次都通过 94/94 音，录音逐采样一致。复演中 11 个音触发 14 次调整，2,546/2,546 个稳定窗通过，弓根最大滑移 1.978 mm。按 4 kHz 检查取弓和演奏的 391,800 个物理步，44 个关节的限位与屈曲方向通过检查。
- **怎样听**　每 20 ms 收取一段已发出的声音，用最近 40 ms 估计音高和电平。左手修正落点，右手可调弓速。揉弦时先听完整的调制周期。每个有干预的音另从相同起点关闭纠偏复测，分支不参与连续演奏或选动作。
- **泛化边界**　30 组配对试验使用相同的布局及扰动。30/30 首次取弓成功，含一次补扫。直接复用原动作的 30 组都拉完了整曲，通过 2,092/2,820 音。加入减速卸压再起弓的试验策略有 27 组拉完了整曲，通过 1,839/2,820 音。两组整曲全通过均为 **0/30**。在两者都执行的音符中，287 个由失败转为通过，484 个由通过转为失败。按首要失败原因统计，基频能量不足从 492 音降到 104 音，节奏失误却从 27 音增加到 486 音。前面的操作也会改变后续状态。原始失败均保留，未执行的音不计为通过。
- **安全复测**　试验策略在场景 53004、53010、53012 触发肩部碰撞保护。禁用急刹，在匀速段用等量加减速保持原定弓程，按每音实际起点重算可用行程。这 3 组均拉完了 94 音，但仍有声音或握弓失误。场景 53000 参与策略开发，复练成绩单列。物理关节检查不涵盖网页渲染网格。

随机化覆盖静止弓架平移和转角、弓重 ±3%、弓杆与弓根间的质量分配、松香摩擦系数、弓毛接触刚度 ±5%、四根弦各自的张力 ±0.6%，以及上限 10–40 μm 的测距噪声。每次整曲加入一次持续 0.46 秒的张力扰动。弓毛松紧用接触刚度近似，扫描仍使用已知尺寸。在线反馈使用仿真时钟，未测实机延迟。

如需重新运行仿真，以下命令从第四阶段记录生成技能库，分别运行配对试验、复练和重载。仅 `feedback` 会启用已知可能引发碰撞的实验动作，限仿真对照使用。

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

### 第四阶段 · 从随机摆放的琴弓到完整演奏《欢乐颂》

[演奏画面](docs/media/recital-stage.jpg) · [听完整演奏](docs/media/recital.wav) · [随机取弓测试](evidence/random-racks.json) · [逐音学习记录](evidence/recital.json) · [关节与指腹复核](evidence/recital-pads.json) · [网页模型检查](evidence/recital-geometry.json)

打开生成的 `MonoBow-Recital.html`，点击「最终演奏」。机器人用 2.40 秒找到并拿起琴弓，随后连续演奏 96 秒。切回「学习过程」可查看每次试奏的声音和动作，点击「自主取弓」可重看扫描和抓取。

- **找弓**　弓架沿三个轴随机平移，范围分别为 ±30、±40、±20 mm，平面内随机旋转 ±35°。这次的偏移为 (−29.26, +27.83, +6.39) mm，转角为 +23.75°。控制器从两个视角的深度读数估计弓根位置和朝向，比较 12 种姿态，从 3 种可行姿态中选出一种，首次抓取成功。
- **重新学琴**　保留已学会的取弓技能，清空演奏记忆。经过 22 次校音探测和 376 次试奏，272 次声音未达标，另有 10 次声音达标但动作未通过。第 54 音换弦时，小指在 2.5 ms 就卸了力，下一次把增握时间从 12 ms 缩短到 2 ms。接近滑移上限时优先试用原弦，收尾长音则根据实测音偏收窄揉弦。
- **整曲验收**　固定选出的动作，连续拉完 24 小节，换弦 42 次。**94/94 音、2,546/2,546 个稳定窗、6/6 个揉弦长音通过**。逐音音偏 P95 最高为 13.28 音分，上限为 15。独立复算与录音的 2,304,000 个采样点逐一吻合。
- **机械复核**　取弓与演奏共 393,600 个物理步，44 个关节均在限位内，最小余量 0.512°。双肘和手指屈曲方向正常。演奏期间右手五指始终受力，单指最低 0.193 N，弓根最大滑移 1.815 mm，上限为 2 mm。允许接触处的最大数值重叠约 0.0232 mm，阈值为 0.060 mm。
- **网页模型**　逐帧检查取弓的 144 帧和练习、演奏的 61,035 帧，纳入左手指节和指腹。除装配连接与指定接触面外，受检网格未发现相交。272 次听觉判错均有触肩、后缩、回弹和复位。

整曲只验证了上述一个随机布局。另外 12 个独立布局均首次取弓成功，未在这 12 个布局上跑整曲。仿真假定弓架静止、弓根和托架尺寸已知、深度读数无噪声。保留 `--random-rack` 并省略后面的数字即可抽取新布局，程序会打印并保存种子。

```bash
python -m monobow.transfer --pickup evidence/acquisition.json --random-rack 20270101 --seed 17 --out run_random
python -m tools.orientation_audit evidence/acquisition.json --random-seeds 20270102 12 --out random-racks.json
python -m tools.pad_audit run_random/lesson.json run_random/performance.wav --mechanics --out recital-pads.json
npm ci --prefix tools
node tools/arm_audit.cjs run_random/MonoBow-Recital.html > recital-geometry.json
```

### 第四阶段 · 辨认琴弓朝向，选择抓取姿态

[取弓画面](docs/media/orient-scan.jpg) · [演奏画面](docs/media/orient-stage.jpg) · [方向与取弓测试](evidence/orientation.json) · [逐音结果](evidence/orient.json) · [指腹复核](evidence/orient-pads.json) · [网格检查](evidence/orient-geometry.json) · [上一版取弓](docs/media/seek-scan.jpg)

打开 `MonoBow-Orient.html`，点击「自主取弓」。琴弓和弓架在同一平面内转过 25°，右侧显示测得的朝向、可行姿态数以及选中的肘部角度、侧移和握力。机器人在 2.35 秒内完成取弓，经 28 次试奏后，连续拉完《欢乐颂》开篇四小节。**15/15 音、433/433 个稳定窗通过**，独立复核的 384,000 个音频采样点全部一致。

- **朝向识别**　[扫描器](monobow/depth.py)拟合弓根的两条长边，在两端查找弓杆，区分相差 180° 的摆放。绕一圈每隔 5° 检查一次，同时随机平移弓架，72/72 个朝向都识别正确。
- **姿态选择**　[规划器](monobow/orient.py)沿用上一轮学习的取弓参数，根据关节余量、动作幅度和前臂间隙比较 12 种组合。如果全部不可行，再在相邻肘部转角之间细分 9 种。−35° 时第二轮才找到解。弓架新增两对短挡块，防止琴弓在握紧前滑落。琴弓仍是无驱动、无焊接的自由刚体。
- **离架复核**　7 个固定角度和 12 个随机角度与位置的组合中，18 个首次成功，1 个在离架后碰回托架。模拟器丢弃这次尝试，调整握力重新试握后成功，最终 **19/19**。耗时 1.90–2.65 秒为成功动作时长，不含试错。

已验证的抓取模式限制在平面内 ±35°，超出范围时在伸手前停止。使用已知弓根、托架尺寸和理想深度读数。早期的 25° 测试只演奏开篇四小节，下一节的 94 音整曲记录使用未旋转的弓架。

```bash
python -m tools.orientation_audit evidence/acquisition.json --out orientation.json
python -m monobow.transfer --pickup evidence/acquisition.json --rack-yaw-deg 25 --rack-offset-mm 0 0 0 --score monobow/ode-opening.json --memory evidence/seek.json --seed 17 --out run_orient
python -m tools.pad_audit run_orient/lesson.json run_orient/performance.wav
npm ci --prefix tools
node tools/arm_audit.cjs run_orient/MonoBow-Orient.html
```

### 第四阶段 · 先找弓，再学取弓

[取弓特写](docs/media/seek-rest.jpg) · [演奏全景](docs/media/seek-stage.jpg) · [训练记录](evidence/acquisition.json) · [未见位置测试](evidence/acquisition-test.json) · [边界测试](evidence/acquisition-corners.json) · [逐音复核](evidence/seek.json) · [五指受力](evidence/seek-pads.json) · [网格检查](evidence/seek-geometry.json)

打开 `MonoBow-Seek.html`，点「自主取弓」。右侧显示手腕到弓根的距离、实际轨迹和弓架承重。点第 1 轮和第 2 轮可以查看脱手和碰撞原因，再对比第 7 轮的取弓参数。画面回放的是入选动作。取弓后，右侧自动切回频谱和逐音反馈。

- **找弓**　[深度扫描器](monobow/depth.py)通过距离读数识别弓根和弓杆。控制器拿不到场景偏移量和物体编号。手腕从同一待机位出发，[接近动作](monobow/seek.py)由实测目标、学习参数和手腕跟踪误差实时生成。看不见弓就停，手腕受阻就减速，五指连续受力 60 ms 才能起弓。
- **取弓**　[启发式学习器](monobow/acquire.py)在 3 个位置用 8 轮调整横向对齐时机、提弓高度、握力和速度。第 3 轮首次全部取起，第 7 轮综合代价最低。冻结参数后，另外 **12/12** 个位置都成功，用时 1.80–1.90 秒，离架后最大偏移 0.581 mm 以内。
- **避障**　起弓前，根据测到的弓根位置和已知的托座形状，预测前臂与托座之间的间隙。预计不足 3 mm 时，逐步增加提弓高度。8 个边界角点中有 2 个需要多抬 20 mm，最终 **8/8** 取弓成功。在三轴负边界关闭预测可复现碰撞，开启后仿真实测最小间隙为 3.53 mm。碰撞检测始终以 4 kHz 运行。
- **演奏**　另换一个位置，机器人用 1.85 秒取弓，迁移 48 个无序运弓动作，试奏 188 次后连续演奏《欢乐颂》96 秒。**94/94 音通过，2545/2546 个稳定窗通过**。五指在演奏的 384,000 个物理步内始终受力。111 帧取弓及 28,380 帧试奏和演奏的受检网格未发现意外相交。

目前假设弓根尺寸已知、琴弓沿固定方向平放在静止弓架上，使用标定好的无噪声仿真深度读数。测试范围为各轴平移 ±30、±40、±20 mm。12 个随机位置和 8 个边界角点只验证取弓，另选一个位置验证整曲。姿态识别和动作生成遵循几何规则，学习的是上述四个控制参数。

```bash
python -m monobow.acquire --out run_acquire --seed 17
python -m monobow.transfer --pickup run_acquire/skill.json --memory evidence/pickup.json --seed 17 --out run_seek
python -m tools.pad_audit run_seek/lesson.json run_seek/performance.wav
npm ci --prefix tools
node tools/arm_audit.cjs run_seek/MonoBow-Seek.html
```

也可单独写 `--pickup` 现场训练。用 `--rack-offset-mm X Y Z` 指定测试场景。下方的 `--fixed-pickup` 只用于复现旧实验。

### 第四阶段 · 固定弓架基线与左臂换把

[固定弓架全景](docs/media/pickup-stage.jpg)

[取弓特写](docs/media/pickup-rest.jpg) · [听完整《欢乐颂》 · 01:36](docs/media/pickup.wav) · [逐次试奏](evidence/pickup.json) · [逐采样复核](evidence/pickup-pads.json) · [网格检查](evidence/pickup-geometry.json) · [电机对照实验](evidence/pickup-ablation.json) · [上版全景](docs/media/steady-stage.jpg)

打开 `MonoBow-Pickup.html`，点「取弓」。[右手](monobow/pickup.py)从距弓根握持点 54 毫米处接近，约 0.42 秒时五指都开始受力，约 0.50 秒后弓架不再承重。若五指未能握稳，控制器会中止提弓。1.6 秒后，机器人沿用取弓结束时的物理状态起奏。[左掌](monobow/reach.py)直接连在手腕上，肩、肘、腕的 7 个关节完成约 50 毫米的换把。双臂和琴弓没有滑台驱动或焊接约束。

**在「学习过程」中选择第 63 音。** 从 G 弦换到 A 弦时，第一次有 73 步指腹失压，录音通过 17/25 个稳定窗。第二次握稳了，但基频不够突出，0/25 通过。第三次保留握力和指间分配，把目标弓压从 0.110 N 提到 0.154 N，25/25 通过。[学习器](monobow/transfer.py)根据换弦角度、实际握持和听音结果选择重试方式。

| 种子 17 | 试奏 | 听音失误 | 换弦 | 失压步数 | 4 kHz 最大偏移 | 峰值弓压 | 连续复演 | 稳定窗 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 指间起步，辅助换把 | 228 | 130 | 26 | 0 | 1.3807 mm | 0.704 N | 94/94 | 2546/2546 |
| 弓架起步，左臂换把 | 191 | 91 | 28 | 0 | 1.6483 mm | 0.972 N | 94/94 | 2546/2546 |

本轮从上一版迁移 51 个无序动作，另做 22 次耳测标定，每音最多试奏 32 次。两版的初始经验不同。新版本的偏移和峰值弓压都更接近限值，仍分别低于 2 毫米和 1 N。连续演奏的 384,000 步中单指最低受力 0.119 N，独立复演的 2,304,000 个录音采样与原始录音逐一相同。

检查了 96 帧取弓和 28,290 帧练习与复演画面，受检网格未发现意外相交或关节反弯。允许接触处的最大压入为 0.0264 毫米，限值为 0.06 毫米。取弓后张开右手，30 毫秒内琴弓下落 4.22 毫米。分别关闭左肩、肘、腕电机，左掌在同样时间内移动 6.12、0.60、1.40 毫米。

**实验边界**　弓架位置已知，接近、合指和提弓使用预设轨迹、逆运动学与接触检查。MuJoCo 模拟三个支承面，支架立柱和连杆只做画面网格检查。学习针对逐音演奏，尚未训练机器人寻找任意位置的琴弓。

```bash
python -m monobow.transfer --fixed-pickup --memory evidence/steady.json --seed 17 --out run_pickup
python -m tools.free_audit --pickup
python -m tools.pad_audit run_pickup/lesson.json run_pickup/performance.wav
npm ci --prefix tools
node tools/arm_audit.cjs run_pickup/MonoBow-Pickup.html
```

### 第四阶段 · 换弦时，五指都能稳住琴弓吗？

[看第 79、80 音的失误和重试 · 00:12.15](docs/media/steady.mp4) · [听完整《欢乐颂》 · 01:36](docs/media/steady.wav) · [换弦增握特写](docs/media/steady-brace.jpg) · [逐次试奏](evidence/steady.json) · [上版 4 kHz 复核](evidence/free-pads.json) · [网格检查](evidence/steady-geometry.json)

**看第 80 音。** 第一次试奏听音合格，但有 5 个仿真步出现手指失压。机器人没有挨鞭，仍然重试了一次。它保留了 A 弦和左手 4 指的指法，换弦时短暂加强右手握力。第二次五指始终受力，25 个稳定窗全部通过。

[握弓控制器](monobow/steady.py)每 0.25 毫秒检查一次五指。只要有一指失压，或弓根偏移达到 2 毫米，这次动作就不能入选。学习器可以让小指分担更多负荷、调整弓弦接触点，或利用起弓前的余量将换弦时间延长最多 12%。额外握力在 160 毫秒内撤去。最终有 31 个音用到了短时增握。

| 同一琴谱、种子 17 | 试奏次数 | 听音失误 | 换弦次数 | 失压步数（4 kHz） | 最大偏移（1 kHz） | 峰值弓压 | 连续复演 | 稳定窗 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [自由弓](docs/media/free-stage.jpg) | 201 | 104 | 36 | 24 | 1.9765 mm | 0.967 N | 94/94 | 2546/2546 |
| 五指持续受力 | 228 | 130 | 26 | 0 | 1.3806 mm | 0.704 N | 94/94 | 2546/2546 |

两次训练都从相同的 60 个迁移动作出发，耳测标定 22 次，每音最多试奏 32 次。新版多试了 27 次，最大偏移减少约 30%。在 96 秒连续复演的 384,000 个仿真步中，单指最低受力为 0.283 N，按 4 kHz 记录的最大偏移为 1.3807 毫米。上版按同样频率重新仿真，录音逐采样一致。

训练与复演共检查 35,871 帧，受检网格未发现意外相交或关节反弯。物理接触允许微量压入，实测最大为 0.0304 毫米，限值仍为 0.06 毫米。仿真从预置在右手指间的 31 克琴弓开始，肩肘腕仍采用逆运动学控制，左手仍有移把机构。

用浏览器打开生成的 `MonoBow-Steady.html`，切到「学习过程」，在琴谱中选择第 80 音，点「握弓」查看五指特写。在下方的试奏列表中对比两次握弓。最后一条命令需要录制依赖，可加 `--full` 录制完整演奏。

```bash
python -m monobow.transfer --steady --memory evidence/grip.json --seed 17 --out run_steady
python -m tools.pad_audit evidence/free.json docs/media/free.wav --out run_steady/baseline.json
npm ci --prefix tools
node tools/arm_audit.cjs run_steady/MonoBow-Steady.html
python -m tools.dashboard_film run_steady/MonoBow-Steady.html run_steady/frames --fps 20
```

### 第四阶段 · 撤掉导轨，右手能握住琴弓吗？

[看失误、重试与演奏片段 · 00:20](docs/media/free.mp4) · [听完整《欢乐颂》 · 01:36](docs/media/free.wav) · [握弓特写](docs/media/free-close.jpg) · [触肩反馈](docs/media/free-reaction.jpg) · [逐次试奏](evidence/free.json) · [网格复核](evidence/free-geometry.json) · [电机对照实验](evidence/free-ablation.json)

**先让机器人松手。** 稳定握弓时，琴弓在 30 毫秒内只移动了 0.002 毫米。张开手指后，五个指腹全部脱离弓根，琴弓下落 4.23 毫米。单独关闭手指、腕、肘、肩电机，同样时间内琴弓分别移动 1.33、2.28、0.97 和 3.36 毫米。

[自由琴弓模型](monobow/freebow.py)移除了运弓滑台和四个导轨驱动。琴弓有六个自由度，受重力、指腹接触力和琴弦作用力影响。机器人用右手 10 个指关节和肩、肘、腕共 7 个轴带动琴弓。弓根滑移时，控制器根据仿真测量值微调腕高和指姿。学习器听取录音，比较握力、指间分配、指法、弓速、触弦位置和节奏。底层控制仍使用逆运动学。31 克刚性琴弓从预弯的手指之间起步，初始不接触指腹，五指在重力下合拢。尚未模拟从桌面取弓，左手仍有移把机构。

**听第 6 音。** 视频开头这次 G4 只有 13/25 个稳定窗通过。机器人受击后从 3 指换成 2 指，移动左手，把目标握力从 5.55 N 降到 4.80 N，同时调整起弓时机，重试通过了全部 25 个窗。第 91 音另有一次试奏听音合格，仍因弓压和偏移双双超限被淘汰。

| 种子 | 迁移动作 | 耳测标定 | 试奏次数 | 听音失误 | 换弦次数 | 连续复演 | 稳定窗 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 17 | 60 | 22 | 201 | 104 | 36 | 94/94 | 2546/2546 |

最终演奏从初始状态连续执行选定动作 96 秒，保留底层反馈，途中不重试，结束后重新读取 WAV 逐音验收。384,000 个物理步中，弓压峰值 0.967 N，最低对握力 2.977 N，允许接触处的最大重叠量为 0.0304 mm（限值 0.060 mm）。按 1 kHz 采样，五指同时受力的采样点有 95,995/96,000 个。第 63 和 80 音共出现 5 个无名指或小指卸力的采样点，拇指与对侧手指始终保持对握。弓根在第 93 音偏移最大，达到 **1.9765 mm**，接近 2 mm 的淘汰线。右肘屈曲范围为 44.3° 至 117.4°。网格检查覆盖练习、独立仿真的受击回弹与最终演奏，共 30,780 帧。对指定部件做了 23,854,500 次配对检查，未发现意外相交、穿地或关节反弯。右腕与握弓手连接点的最大回放误差为 0.070 mm。104 次听音失误均触发触肩、侧倾、回弹和复位。

按快速开始安装依赖后，使用新目录运行。离线打开 `MonoBow-Free.html`，选择「握弓」查看特写。最后一条命令在 Linux 上用 Chromium、EGL 和 FFmpeg 录制重试过程和完整演奏。去掉 `--full` 可录制短片。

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

### 第四阶段 · 有导轨的技能迁移对照

[听导轨版《欢乐颂》 · 01:36](docs/media/grip.wav) · [握弓特写](docs/media/grip-close.jpg) · [触肩后的侧倾](docs/media/grip-reaction.jpg) · [逐次试奏](evidence/grip.json) · [网格复核](evidence/grip-geometry.json)

**先听第一音。** 机器人从上一版《欢乐颂》带来 58 个独立运弓动作。右手改成接触握弓后，沿用的第一弓没有一个稳定窗通过。保持左手、弓速和起收弓指令不变，将目标握力从 4.80 N 调到 5.55 N，食指分配从 28% 调到 24.5%，第二次就通过了全部 25 个窗。点击网页中的「握弓」可跟随弓根，逐指查看法向力。

**再练一段新谱。** 从新版连续演奏中提取 60 个去重动作，只保留目标频率、听音分数和动作参数。打乱原曲的先后顺序也能得到同一个动作库。机器人按音高和时值检索，每次都从新曲当前的物理状态重新试奏。[原创四小节《跳进练习》](monobow/intervals.json)有两个不同时值的 B4，原谱里没有这个音。两次都需要靠听音调整。

| 同一套验收条件 | 试奏次数 | 听音失误 | 连续复演 | 稳定窗 | 弓压峰值 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 《欢乐颂》重新练习 | 209 | 110 | 94/94 | 2546/2546 | 0.883 N |
| [新谱从零开始](evidence/intervals-cold.json) · [录音](docs/media/intervals-cold.wav) | 108 | 91 | 16/16 | 416/416 | 0.498 N |
| [新谱带动作库](evidence/intervals-warm.json) · [录音](docs/media/intervals-warm.wav) | 44 | 28 | 16/16 | 416/416 | 0.749 N |

两组新谱实验均使用种子 17，每音最多 32 个候选。试奏次数不含相同的 26 次耳测标定、未能执行的逆运动学提案和最后一遍复演。带动作库时，6 个音直接选用了迁移动作，试奏少了 64 次（59.3%）。峰值弓压有所上升，仍低于 1 N。这是单首短谱、单个种子的结果。三个录音都由冻结动作从初始状态连续演奏，再逐音读取 WAV 验收。

**物理边界。** [右手模型](monobow/grip.py)取消右腕与弓根间的焊接约束，五指各有两个主动关节。运弓仍有导轨辅助，左腕保留与移把机构的连接。按 4 kHz 检查指腹接触、单指峰值和弓压，按 1 kHz 检查弓根相对腕部的偏移。《欢乐颂》四弦共换弦 29 次，6 个长音的揉弦均通过。384,000 个物理步中最低对握力 1.264 N，单指峰值 9.084 N，最大相对偏移 0.678 mm。演奏模型允许接触处的最大重叠为 0.0251 mm，限值 0.060 mm。

**触肩与回弹。** 听音失败才触发一次挥鞭。收弓后的静音段由[独立的双轴腰部模型](monobow/recoil.py)计算。鞭梢用 72 g 等效质量近似，按蓄力时长设定入射速度。琴、手臂和躯干共用一组惯量，腰部响应不进入听音评分。该模型没有求解整条软鞭或演奏时的全身平衡。《欢乐颂》练习和演奏共检查 31,275 帧，所检部件未发现意外相交或穿地。110 次听音失误都对应一次触肩、侧倾、回弹和复位，受击时琴弓最小离地间隙为 19.0 mm。检查范围见[检查脚本](tools/arm_audit.cjs)。

按快速开始安装依赖后运行。各输出目录中的 `MonoBow-Grip.html` 可离线切换「学习过程」和「最终演奏」。重新运行时请使用新目录。

```bash
python -m monobow.transfer --out run_grip --memory evidence/dual-v2.json --seed 17
python -m monobow.transfer --out run_cold --score monobow/intervals.json --seed 17
python -m monobow.transfer --out run_warm --score monobow/intervals.json --memory run_grip/skills.json --seed 17
npm ci --prefix tools
node tools/arm_audit.cjs run_grip/MonoBow-Grip.html
python -m tools.screenshots run_grip/MonoBow-Grip.html
```

### 第三阶段 · 让弓轻一点落在弦上

[看第 31 音的纠错与演奏片段 · 00:12.00](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual-v2.mp4) · [听完整的 96 秒演奏](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual-v2.wav) · [练习和复演记录](evidence/dual-v2.json) · [同一套动作的对照实验](evidence/landing-comparison.json) · [逐帧网格检查](evidence/dual-v2-geometry.json)

先听短片开头。第 31 音的基频不够清晰，收弓判定失误后响起鞭声。机器人重新调整弓速和触弦位置，让新音从前一个音的余响中分离出来。第 316 次试奏通过。后半段切到连续演奏的第 74–82 秒。拖动网页上的弓压曲线，或点「定位峰值」，可以回看当前音已播放部分的最大受力时刻。练习曲线采样率为 100 Hz，入选前的峰值复核和整曲演奏使用 4 kHz。

| 双臂侧视 | 按弦特写 |
| :---: | :---: |
| [![双臂协同运弓和移把](docs/media/dual-v2-side.jpg)](docs/media/dual-v2-side.jpg) | [![左手按弦与抬指](docs/media/dual-v2-fingers.jpg)](docs/media/dual-v2-fingers.jpg) |

[琴桥特写](docs/media/dual-v2.jpg) · [拇指托琴](docs/media/dual-v2-thumb.jpg) · [触肩瞬间](docs/media/dual-v2-wide.jpg) · [受击后侧倾](docs/media/dual-v2-reaction.jpg)

**回看挥鞭**　听音判错后，点「回看挥鞭」可从收弓看到回望、触肩、侧倾、回弹和复位。按住 Shift 点击可停在触肩瞬间。琴桥或手指特写会暂时切到全景，复位后恢复原视角。腰部回弹是由触肩事件触发的回放动画，双臂和手指保持仿真记录的相对姿态。它不参与听音评分。

**怎样减轻冲击**　弓毛靠近弦时，控制器根据与弦面的间隙和相对速度减速，再逐渐加压。用同一套动作切换控制器，峰值降到 0.535 N，却只剩 52 个音通过。机器人重新练习了 693 次，其中 334 次听音失败。第 70 音有一个动作通过听音，但峰值达到 1.311 N，超过本次仿真的 1 N 选用上限。学习器只收到是否超限的判断，随后将加速提前 5 ms，保持运弓行程，25/25 个稳定窗全部通过。这个上限只用于筛选仿真动作。

| 同一份练习谱，4 kHz 复核 | 弓压峰值 | 超过 1 N 的物理步数 | 通过音符 |
| --- | ---: | ---: | ---: |
| 原控制器与原动作 | 4.124 N | 135 | 94/94 |
| 新控制器与原动作 | 0.535 N | 0 | 52/94 |
| 新控制器与重新学习的动作 | 0.914 N | 0 | 94/94 |

**整曲复核**　冻结动作后从初始状态连续拉完 96 秒，四根弦均有使用，共换弦 31 次。按原有标准，2,546/2,546 个稳定窗和 6 个长音的揉弦全部通过。384,000 个物理步中，腕部连接的最大位移误差小于 0.0063 mm，允许接触处的最大重叠为 0.0238 mm，上限仍为 0.060 mm。另按每秒 60 帧检查练习和演奏，共 87,405 帧，左前臂与手掌轴线夹角为 13.4°–18.1°。未发现肘部和四根按弦手指反弯，检查范围内未发现双臂外壳穿入周围部件或地面。检查范围与模型简化条件见下文。

**底座与离地间隙**　底座加高量从 104 mm 减至 65 mm，双臂、琴和弓的尺寸保持不变。按回放场景的比例，整曲演奏时琴弓最低处距地面 28.5 mm，练习中受击侧倾和回弹时最小间隙为 14.1 mm。这些数值来自逐帧网格检查，仅适用于这份回放。

安装依赖后运行以下命令。打开 `run_dual/MonoBow-Dual.html` 可查看整轮练习和最终演奏。第二条命令单独复测旧动作，最后两条检查回放网格。

```bash
python -m monobow.dual --out run_dual --seed 17
python -m tools.landing_audit --out landing-comparison.json
npm ci --prefix tools
node tools/arm_audit.cjs run_dual/MonoBow-Dual.html
```

### 第三阶段 · 双臂协奏（上一版）

[看练习和演奏片段 · 00:15.85](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual-v1.mp4) · [听完整的 96 秒演奏](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dual.wav) · [试奏与复核记录](evidence/dual.json) · [双臂模型](monobow/arms.py) · [网页网格检查](tools/arm_audit.cjs) · [逐帧检查记录](evidence/dual-geometry.json)

先听第一个音。机器人第一次起弓没能拉出足够清晰的基频，等收弓评分后才挨鞭。它随后调整动作，第二次通过。短片后半段是同一轮学习后连续演奏的第 74–86 秒，保留网页原有的乐谱、频谱和关节读数。

| 双臂侧视 | 指尖按弦 |
| :---: | :---: |
| [![侧面看右臂运弓和左臂托琴](docs/media/dual-v1-side.jpg)](docs/media/dual-v1-side.jpg) | [![按弦和抬指特写](docs/media/dual-v1-fingers.jpg)](docs/media/dual-v1-fingers.jpg) |

[查看拇指支撑](docs/media/dual-v1-thumb.jpg) · [查看练习失误反馈](docs/media/dual-v1-wide.jpg)

**重新学习**　机器人拿到同一份未标指法的 24 小节练习谱。695 次候选试奏中有 381 次未通过。全曲换弦 38 次。第 61 音在 G 弦上连续失败，换到 D 弦后又校准了起收弓，第 18 次才通过。最后冻结 94 个动作，从新建的仿真状态连续演奏。按原录音标准复核，94/94 音通过，稳定窗 2,545/2,546，6 个两拍长音的揉弦全部合格。第 27 音有 1 个稳定窗未过，24/25 仍满足每音至少 95% 的原标准。

**关节与接触**　每条手臂有 3 个肩轴、1 个肘轴和 3 个腕轴。14 个限矩驱动器与左手 20 个主动关节、琴弓和四根弦一起求解。384,000 个物理子步中，右肘屈曲 40.1°–117.8°，左肘屈曲 87.7°–99.1°，腕部连接最大位移误差 0.0060 mm。允许接触处的最大重叠为 0.0276 mm，原上限为 0.060 mm。带载时弓压中位数为 0.145 N。当时按 1 kHz 记录的峰值为第 76 音的 4.03 N。上方对照实验以 4 kHz 复测，在第 74 音测到更高的峰值。

**回放检查**　按每秒 60 帧检查练习和最终演奏，共 92,712 帧。左前臂与手掌轴线的夹角为 13.4°–18.1°。没有发现肘部或按弦四指反弯，也没有发现双臂外壳穿入周围部件或地面。检查排除了装配时本来就要嵌合的关节和接口。

**模型范围**　琴颈固定，模型按重力已补偿处理。导轨分担持弓和移把负载，右手固定握弓。学习器根据声音选择演奏动作，关节控制器把动作转换成力矩受限的跟踪目标。网页每秒采样 100 次，显示实测关节姿态。仿真使用简化碰撞体，另用网页三角网格检查手臂外壳与周围部件。挥鞭是评分后的回放反馈。

按快速开始安装依赖后，运行以下命令。打开 `run_dual_v1/MonoBow-Dual.html` 可以比较试奏或播放整曲。后两条命令用于检查回放网格。

```bash
python -m monobow.dual --legacy --out run_dual_v1 --seed 17
npm ci --prefix tools
node tools/arm_audit.cjs run_dual_v1/MonoBow-Dual.html
```

### 第三阶段 · 五指灵巧手（上一版）

[查看五指版完整界面](docs/media/dex.jpg)

[看左手换指与抬指 · 00:12](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex-hand.mp4) · [完整原声](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex.wav) · [逐次试奏与接触记录](evidence/dex.json) · [物理模型](monobow/dexterous.py)

| 指尖按弦 | 拇指支撑 |
| :---: | :---: |
| [![中指按住 D 弦奏出 A4](docs/media/dex-fingers.jpg)](docs/media/dex-fingers.jpg) | [![拇指指腹从下方贴住琴颈](docs/media/dex-thumb.jpg)](docs/media/dex-thumb.jpg) |

第 20 小节的同一瞬间，左图是中指按 D 弦，右图是拇指托住琴颈。按弦力为 2.65 N，拇指支撑力为 2.94 N。

短片取自演奏的第 74–86 秒，按原速播放。「琴桥」视角可以同时看见双手。切到「指尖」后，先看小指按 D 弦，再看中指从 A 弦换到 D 弦，最后食指落在 E 弦上。绿色灯环指示正在受力的手指。

[旧版完整演示 · 02:19.90](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex.mp4) · [早期手型对比 · 00:12](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/dex-compare.mp4)　这两段视频保留了改造手掌之前的实验。当前指法见上方短片和录音。

连续演奏时，琴谱逐音跟随全部 94 个音。底栏同步显示按弦力、拇指支撑力和移把距离。[全屏看挥鞭瞬间](docs/media/dex-wide.jpg)可以看到完整的话筒支架。在播放器中切到「琴桥」，可以近看拱形面板、F 形音孔和琴身边缘的镶线。

这次用同一份 24 小节《欢乐颂》练习谱重新学习分弓。22 次听音标定后，机器人试听了 362 个候选动作，其中 104 次未通过。冻结所选动作，从初始状态连续复演 96 秒，再从 WAV 逐音验收。94 个音、2,546 个持续段音窗、6 个两拍长音的揉弦全部通过。食指到小指分别负责 32、22、10、30 个音。这次选出的指法覆盖 G、D、A、E 四弦，换弦 42 次，没有使用空弦。

手掌从琴颈背面伸出。每根手指的伸展限位由对应掌骨的倾角决定，手指横向张开换弦时也不会向手背反折。四指长短不同，空闲时指尖向指板弯曲，在弦上方错落悬停。选中的手指对准目标弦后用指腹按下。每指有四个限扭转动关节和一个弹性指腹。控制器先给出关节目标，再由 MuJoCo 解算实际运动。拇指在琴颈下方施力，控制环使用按弦力和琴颈反力调整预紧，手腕可被动升降。指弦接触的位置、弦下沉量和指板反力进入四路声学波导。学习器只接收声音分析结果。网页用实测坐标回放，不用音符生成姿势。

**仿真边界**　琴颈固定，手腕沿琴颈移动，重力已补偿。网页通过逆运动学调整肘部位置，让前臂顺着手掌方向延伸。肘部未参与接触仿真。碰撞采用简化几何体，按弦区每根弦用一个法向自由度近似。模型没有模拟整琴平衡、指腹切向摩擦或多指和弦。38.4 万个子步中拇指支撑力为 2.12–2.95 N，最大软接触重叠为 21.52 µm，原门槛为 60 µm。测试另行覆盖了四根手指与四根琴弦的 16 种组合。

运行五指版。打开 `run_dex/MonoBow-Dexterous.html`，在「学习回放」和「最终演奏」之间切换。点「指尖」观察换弦，点「拇指」查看琴颈支撑。

```sh
python -m monobow.dex --out run_dex --seed 17
python -m unittest tests.test_dexterous -v
```

### 第三阶段 · 同一份谱，两种弓法

[![《欢乐颂》乐句版，同一弓内的换指、同步琴谱、实测频谱和小节进度](docs/media/concert.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/concert.mp4)

**先听前两小节，00:08 再听一遍。** A 版每个音重新起弓。B 版从头拉完 96 秒，第二个音过渡到第三个音时，右手继续拉，左手换指。第一次新音晚了 60 ms，机器人根据录音提前换指 20 ms，重试后偏差降到 40 ms。

种子 17 下，机器人试听了 90 次两小节乐句，39 次通过。它从每组中选出一条可行路线，保留 16 处同弓换音。换弦从 38 次减到 19 次，相邻音的平均电平差从 2.78 降到 1.64 dB。最差单音的音偏 P95 从 12.34 升至 12.42 音分。

**两套检查分开看。** B 版按原分弓规则为 78/94。16 处连弓没有新起弓，单独检查前后音高的时刻、声音连续性、弓速和接触。按实际弓法复核为 94/94，稳定窗 2,546/2,546，6 个两拍长音全部通过揉弦复检。每次练习若有错误，整句拉完后挥鞭一次。正式演奏保留仿真原声。

[乐句版原声](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/concert.wav) · [分弓版原声](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.wav) · [听音与规划](monobow/phrasing.py) · [乐句搜索](monobow/ensemble.py) · [全部试听](evidence/concert-search.json) · [复演记录](evidence/concert.json) · [实验方法与限制](CONCERT.md)

### 第三阶段 · 只给琴谱

[![机器人按谱演奏《欢乐颂》，显示手指、实触琴弦、弓角、移把和录音频谱](docs/media/solo.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.mp4)

**从第一拍开始听。** 机器人先用 22 弓测出四根弦的音高和按弦位置的关系。给定音高和时值后，它可以在同一拍起点换指、换弦、移动手掌、改变弓向和起收时刻，也可以比较直音与揉弦。第 30 音 D4，空弦和按弦都能拉准，最终入选的是 G 弦四指加揉弦。

种子 17 共试听 381 弓，其中 138 弓未通过。冻结动作后，机器人从零状态连续拉完 96 秒，94/94 音和 2,546/2,546 个稳定窗全部通过。和下方旧版相比，起音平均绝对偏差从 14.47 ms 降到 3.19 ms，收音从 21.91 ms 降到 4.04 ms。换弦从 23 次增至 38 次，最差单音的音偏 P95 从 11.77 增至 12.34 音分。

[完整原声](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/solo.wav) · [学习器](monobow/explore.py) · [训练和复验](monobow/solo.py) · [试弓记录](evidence/solo.json) · [关闭揉弦偏好的对照](evidence/solo-control.json) · [结果与边界](SOLO.md)

谱面没有表情标记。评分仍带有人设定的节奏目标、对规律揉弦的偏好和动作代价。关闭揉弦奖励后，6 个两拍长音中只有 1 个通过揉弦复检。实验采用简化的 MuJoCo 机构，尚未在真实机器人上验证。

### 第三阶段 · 四弦演奏《欢乐颂》（上一版）

[![第 30 音，机器人换到 G 弦，移动左手并揉弦，右侧频谱显示实测波动](docs/media/ode.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/ode.mp4)

**从 00:06.70 开始看第 30 个音。** 机器人拉响 D 空弦，音高只偏了 −0.34 音分。但乐谱要求揉弦，听音器没有测到稳定波动。它调整弓角，换到按着的 G 弦，再根据听到的音偏把左手从 44.0 mm 移到 51.6 mm，最后回到 50.6 mm。第四弓，音准和揉弦一起通过。

**00:20.75 开始完整演奏。** 这份 D 大调独奏练习取自贝多芬第九交响曲第四乐章的欢乐主题。展开重复段后共 24 小节，最后 8 小节升高一个八度。种子 17 共练习 132 弓，失败 38 次。冻结动作后连续演奏 96 秒，换弦 23 次，3 次移入高把位再返回。94/94 音通过，6 个长音都测到 5.25 Hz 揉弦，最差单音的音偏 P95 为 11.77 音分。

[听完整演奏](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/ode.wav) · [指尖特写](docs/media/shift.jpg) · [四弦模型](monobow/violin.py) · [谱面与学习器](monobow/ode.py) · [逐音记录](evidence/ode.json) · [复现与验收](ODE.md) · [1864 年版总谱](https://imslp.org/wiki/Symphony_No.9_(Beethoven,_Ludwig_van))

指法范围、长音揉弦要求和分弓节奏由练习规则给定。学习器从声音中修正弓角、移把距离、指位、运弓和揉弦速度与幅度。MuJoCo 求解接触，四路数字波导共同发声。画面中的双臂用逆运动学跟随实测轨迹。结果限于这套简化仿真，尚未在实机上验证。

### 第一阶段 · 听辨一根空弦

[![单弦实验室，07 号机器人练琴，顶部显示同步乐谱，右侧显示频谱，下方显示 40 轮学习曲线及启发式策略](docs/media/learning.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4)

视频每轮选一弓，保留原速和原声。想看机器人如何跨过及格线，可以从 **01:05** 开始。**02:16** 进入得分最高的第 32 轮。

**第 16 轮**，标准工况下的音高已经接近 440 Hz。100 个检测窗里有 94 个合格，离过关只差一个。机器人停弓、回头，旁边的机械臂挥了一鞭。**第 17 轮**，三组训练工况首次全部通过，机械臂没有动。**第 18 轮**，高弦位又失败了，鞭子再次落下。

**下一弓怎么拉？** MuJoCo 计算弓毛与琴弦的接触，数字波导模型把摩擦和振动转成琴声。听音器从波形中测量音准、周期性、基频能量占比和音量变化。学习器根据这些测量值调整弓压、弓速、距桥位置、起弓时间和起弓压力倍率。

每组动作都要在三种工况下各试一弓，三弓都通过才算该轮达标。学习器保留迄今表现最好的动作，再决定是沿着有效方向继续调整、微调某个参数，还是探索新的范围。挥鞭用来呈现听音失败的结果，鞭声不参与学习。

| 琴桥特写 · 运弓 | 第 16 轮 · 判定失败后触肩 |
| --- | --- |
| ![琴弓与琴桥之间的距离及弓毛接触位置](docs/media/bridge.jpg) | ![第 16 轮标准工况，鞭梢碰到机器人的肩盖，稳定窗为 94/100](docs/media/contact.jpg) |

### 第二阶段 · 双手配合拉《小星星》

[![《小星星》交互琴谱、左右手接触数据与逐音训练记录](docs/media/twinkle.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.mp4)

[看练习片段和完整演奏](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.mp4) · [听 48 秒连续仿真原声](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/twinkle.wav) · [指尖特写](docs/media/fingertips.jpg) · [乐谱](monobow/twinkle.json) · [全部 187 次试奏](evidence/twinkle.json)

第一个 E5 听起来仍然像空弦，只有 440.36 Hz。机器人把指力从 0.45 N 增至 1.30 N，音高升到 645.78 Hz。它把落点从距弦枕 105.0 mm 移到 109.4 mm，再调整右手运弓，增强基频。换到 F♯5 时，同一根手指沿用了刚学到的力度。

**从 00:33.15 开始听完整演奏。** 种子 17 的单练失败了 17 次。前三遍连奏分别停在第 20、27、39 音，都是 C♯5。第四遍 42/42 个音通过，稳定窗为 1,347/1,350。短片选取部分失误，交互回放保留全部 20 次挥鞭，每次都发生在声音判定失败之后。

四根线性机械指与琴弓在同一个 MuJoCo 模型中运行，每指有移位、下压、指腹弹性和局部琴弦位移四个自由度。学习器只依据琴声修正动作。简化接触模型的适用范围见[模型与验收](TWINKLE.md)。旋律取自[1896 年公版乐谱](https://commons.wikimedia.org/wiki/File:Song-stories-for-the-kindergarten_1896_twinkle-twinkle-little-star_sheet-music.gif)，移调至 A 大调。

### 对照实验 · 理想截弦的《回汐》

[![《回汐》的五线谱、指位、实测频谱和逐音训练记录](docs/media/melody.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/melody.mp4)

[观看学习过程](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/melody.mp4) · [听最后一遍演奏，16 秒原声](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/etude.wav) · [乐谱](monobow/etude.json) · [逐音记录](evidence/melody.json)

第 8 个音 C5，单练时 75 个稳定窗全部通过。接在两拍的 B4 后面，同一套动作只过了 70 个窗。机器人停弓，机械臂挥鞭。学习器保留指位，把弓压从 0.107 调到 0.114 N，距琴桥从 55.8 调到 61.9 mm。**从 00:45.25 开始听第二遍**，14 个音连续通过，450/450 个窗稳定。

这首原创练习曲有 4 小节，速度为每分钟 60 拍。第一阶段学到的运弓作为起点。逐音试奏失败 6 次，第一次连奏失败 1 次，第二次连奏没有失败。每次失败都在听完当前音后触发一次挥鞭。连奏从第一拍运行到最后一拍，沿用同一份 MuJoCo 状态和弦振动历史。这个早期对照实验采用理想截弦点，可用 `--ideal` 复现。

### 快速开始

在安装了 **Python 3.12** 的电脑上执行以下命令。首次运行会编译部分数值计算代码。无需 API 密钥、模型权重或外部音频素材。

```bash
git clone https://github.com/fanchou/MonoBow.git
cd MonoBow
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m monobow.studio
```

Windows PowerShell 请把激活环境的命令换成 `.\.venv\Scripts\Activate.ps1`。

运行完整的乐句实验。打开 `run_concert/MonoBow-Concert.html`，点「最终演奏」听 B 版，点 A / B 在同一拍切换。「听整句」重播所在的两小节。「乐句练习」展示每次重试和录音反馈。

```bash
python -m monobow.concert --out run_concert --seed 17 --rounds 2
```

也可以单独运行逐音分弓版。用浏览器打开 `run_solo/MonoBow-Solo.html`，点「最终演奏」听整曲，点「学习过程」查看同一音的候选。★ 表示这一音最终选用的动作。

```bash
python -m monobow.solo --out run_solo --seed 17
```

复现上一版四弦实验。打开 `run_ode/MonoBow-Ode.html`，点「最终演奏」听整曲，点「学习过程」比较同一个音的多次试弓。四弦面板显示实际受弓的弦、弓角、左手移把和最近一次长音的揉弦测量值。

```bash
python -m monobow.ode --out run_ode --seed 17
```

第二阶段默认以四指接触模型学习《小星星》，无需先训练第一阶段。输出目录需为新目录。

```bash
python -m monobow.melody --out run_melody --seed 17
```

打开 `run_melody/MonoBow-Melody.html`。点「最终演奏」听全曲。点「学习过程」看每次试错，点音符或下方记录跳转，点对比卡片单独试听。可用 `--score` 传入另一份同格式 JSON。详见[逐音学习与验收](TWINKLE.md)。

第一阶段用支持 WebGL 2 的浏览器打开 **`MonoBow-Studio.html`**，先调低音量。程序从仓库保存的动作参数重新仿真 40 轮，页面可以离线播放。默认包含学习回放和扰动验证。需要第三个「失败重试」标签时，运行下方完整实验。

- **逐弓反馈** 默认按训练顺序播放全部 120 弓。听完一弓，失败就挥鞭一次，通过就等待、点头。跳到第 10 轮，看同一个动作在三种工况下依次通过、失败、通过。
- **每轮一弓** 与上方视频一致。优先播放失败中得分最低的一弓，三弓都通过时播放其中得分最低的一弓。种子 17 的 40 轮中有 9 轮通过，31 轮触发击打。
- **顶部乐谱** 的 12 个音符标出同一弓长音的进度。点击音符或拖动，动作、琴声和频谱会一起跳转。选中乐谱后，左右键逐格移动，Home 和 End 跳到起弓和收弓。点「乐谱」可收起或展开。
- **拖动频谱** 可定位到任意时刻，机器人和声音随之切换。频谱右上角显示最近一个完整分析窗的音高与累计稳定窗数。选中频谱时，左右键移动 20 毫秒，按住 Shift 可移动 100 毫秒。
- 点击学习曲线选轮次，点击曲线下的小格选具体的一弓。画面、声谱、弓压、速度和策略统计同步切换。空格播放或暂停，左右键切换试弓，±1 帧按钮精确定位。点击「收弓」查看判定，失败后点「听挥鞭」试听破空声、脆响和肩壳余振。

### 看机器人从第一弓学起

```bash
python -m monobow.live --studio --out run_live --seed 17 --attempts 40
```

浏览器收到第一轮后点播放。每轮仿真完成后，新录音和轨迹按顺序加入队列。训练结束后可打开 `run_live/MonoBow.html` 离线回放。`--studio` 会额外保存同一页面为 `MonoBow-Studio.html`。再次训练请换用新目录。

![40 轮逐弓判定，每十轮击打数依次为 28、15、10、9](docs/media/feedback.jpg)

默认模式下，每个小格代表一弓，绿色代表通过，橙色代表失败，灰色代表尚未判定。同样是 120 弓，[种子 17](evidence/feedback.json) 触发 62 次击打，[种子 29](evidence/feedback-seed29.json) 触发 46 次。[核对两次训练的判定与触肩记录](ACCEPTANCE.md#听音与击打)。

图中的柱子表示每轮综合分，阶梯线记录当前最优动作。可以先听第 1 轮，再跳到第 17 和 32 轮，最后打开扰动验证的 B17。即使 100 个窗口都合格，整段音量波动过大仍然会失败。

### 结果与边界

| 实验 | 种子 17 的结果 |
| --- | --- |
| 40 轮学习，每轮 3 组工况 | 第 17 轮首次全部达标，第 32 轮综合分最高 |
| 第 32 轮，标准工况，持续 2 秒 | 基频中位数 439.98 Hz，100/100 个稳定窗，电平标准差 0.204 dB |
| 另行筛选的策略，196 组扰动 | 首弓通过 185 组，第二弓新增 9 组，第三弓新增 2 组 |
| 其中最后 64 组独立确认 | 首弓 61/64，最多三弓 64/64 |

第一阶段使用四轴机构和一根预先调到 A4 的空弦。页面将仿真的弓程映射到双臂机器人，另外三根弦仅用于显示。听音结果决定是否挥鞭，失准程度影响反应时间。挥鞭和受击由程序动画呈现，拟音在评分后混入。当前结果仅覆盖仿真，尚未在实机上验证。

<details>
<summary><strong>复现完整实验，并在一个页面里对比失败和重试录音</strong></summary>

```bash
python -m monobow.train --out run_demo --seed 17 --attempts 40
python -m monobow.robust run_demo
python tools/audit.py run_demo --robust
python -m monobow.build run_demo --out run_demo/MonoBow.html
python -m monobow.studio run_demo --lab --out run_demo/Studio.html
```

打开 `run_demo/Studio.html`，在「失败重试」选「扩展 B · 18」。听同一工况下的三次动作，稳定窗由 89 变为 86，再达到 100。策略在复测前已经冻结，每次失败才允许换动作。

</details>

### 代码与贡献

| 想了解什么 | 从这里开始 |
| --- | --- |
| 接触力如何变成琴声 | [四轴机构](monobow/physics.py) · [琴弦波导](monobow/string.py) |
| 下一弓如何选择 | [听音评分](monobow/listener.py) · [启发式学习](monobow/learner.py) · [重试策略](monobow/robust.py) |
| 怎样制作三维演示和音效 | [分镜与视频导出](STUDIO.md) · [程序拟音](monobow/foley.py) |
| 如何复现实验 | [训练与对照实验](docs/EXPERIMENTS.md) · [验收报告](ACCEPTANCE.md) · [原始指标](evidence/) |

欢迎提交 [Issue](https://github.com/fanchou/MonoBow/issues) 或 Pull Request。请附上操作系统、Python 版本、随机种子、运行命令和异常轮次。修改算法时请保留失败样本，使用相同预算和评分门槛比较结果。提交前运行 `python -m unittest discover -v`，安装 Node.js 后可一并运行三维场景测试。

### 参考来源

- [@Trinkle23897 关于 Heuristic Learning 的讨论](https://x.com/Trinkle23897/status/2138156935421755597) 启发了本项目根据试验反馈选择和调整运弓策略的做法。
- [@0xfflock 分享的机器人练琴视频](https://x.com/0xfflock/status/2138420825946759246) 是摄影棚构图、停弓回望、挥鞭节奏和通过后等待动作的视觉参考。左手的轮廓和收指姿势参考了 00:09–00:11 的特写。关节尺寸、控制方式和指法由本项目独立实现。

### 许可证

© 2026 Fan Zhou · [MIT](LICENSE)。允许使用、修改、分发和商用，请保留版权及许可声明。随附的 [Three.js](monobow/web/vendor/THREE-LICENSE.txt) 保留原许可。以上外部帖子和视频的权利归各自权利人，未包含在本项目的 MIT 授权中。

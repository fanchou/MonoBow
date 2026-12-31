<div align="center">

# MonoBow

**让机器人听着自己拉出来的声音，学会拉稳一根琴弦。**

简体中文 · [English](README.en.md)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square)](pyproject.toml)
[![MuJoCo 4.2.0](https://img.shields.io/badge/MuJoCo-4.2.0-087F73?style=flat-square)](monobow/arm.xml)
[![MIT License](https://img.shields.io/badge/License-MIT-253441?style=flat-square)](LICENSE)

[演示视频 · 22 秒](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4) · [试听音轨](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/studio.mp3) · [运行演示](#快速开始) · [实验结果](ACCEPTANCE.md) · [参考来源](#参考来源)

[![07 号机器人完成 A 弦练习，辅助机械臂静止，谱面显示通过](docs/media/studio.jpg)](https://raw.githubusercontent.com/fanchou/MonoBow/main/docs/media/preview.mp4)

</div>

第 16 轮，机器人拉出了接近 440 Hz 的声音。100 个检测窗里有 94 个合格，离过关只差一个。它停弓、转头，旁边的机械臂挥了一鞭。第 17 轮，三组训练工况首次全部通过。

**机器人如何知道下一弓该怎么拉？** 每一轮，MuJoCo 求解弓弦接触，琴弦模型把摩擦和振动变成声音。听音器从波形测量音准、周期性和音量变化。学习器只读这份听音结果，调整弓压、弓速、距桥位置、起弓时间和起弓压力倍率。

| 琴桥特写 · 运弓 | 第 16 轮 · 判定失败后触肩 |
| --- | --- |
| ![琴弓与琴桥之间的距离及弓毛接触位置](docs/media/bridge.jpg) | ![第 837 帧，鞭梢碰到机器人的肩盖，稳定率为 94%](docs/media/contact.jpg) |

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

用支持 WebGL 2 的桌面浏览器打开生成的 **`MonoBow-Studio.html`**。程序会根据仓库中保存的动作参数重新仿真四次试弓。页面可离线播放，先调低音量。

- 在前三段点击 **试听挥鞭与触肩**。先听鞭身破空、鞭梢脆响，再听肩壳受击和金属支架的余振。第四段通过，机械臂保持静止。
- 用空格播放或暂停，左右方向键逐帧查看。切到琴桥机位，拖动旋转，双击复位。
- 试试 `python -m monobow.studio --trials 32 16 17 --out replay.html`。三次完整试弓换了顺序，只有中间一次触发挥鞭。

### 看机器人从第一弓学起

```bash
python -m monobow.live --out run_live --seed 17 --attempts 40
```

浏览器会随每次试弓更新频谱、动作参数和学习曲线。结束后打开 `run_live/MonoBow.html` 可以逐轮回听。再次训练请换用新目录。

![单弦实验室的第 32 轮，展示四轴机构、439.98 Hz 频谱、40 轮得分和策略统计](docs/media/learning.jpg)

图中的柱子表示每轮得分，阶梯线记录当前最优动作。可以先听第 1 轮，再跳到第 17 和 32 轮，最后打开扰动验证的 B17。即使 100 个窗口都合格，整段音量波动过大仍然会失败。

### 结果与边界

| 实验 | 种子 17 的结果 |
| --- | --- |
| 40 轮学习，每轮 3 组工况 | 第 17 轮首次全部达标，第 32 轮综合分最高 |
| 第 32 轮，标准工况，持续 2 秒 | 439.98 Hz，100/100 个稳定窗，电平标准差 0.204 dB |
| 另行筛选的策略，196 组扰动 | 首弓通过 185 组，第二弓新增 9 组，第三弓新增 2 组 |
| 其中最后 64 组独立确认 | 首弓 61/64，最多三弓 64/64 |

空弦已调到 A4。实验室中的四轴机构负责单弦发声。摄影棚把弓程映射到双臂机器人，另外三根弦仅用于显示。头部反应、挥鞭和触肩属于编排动画，拟音在评分完成后混入。当前结果仅覆盖仿真，尚未在实机上验证。

<details>
<summary><strong>复现完整实验，并在一个页面里对比失败和重试录音</strong></summary>

```bash
python -m monobow.train --out run_demo --seed 17 --attempts 40
python -m monobow.robust run_demo
python tools/audit.py run_demo --robust
python -m monobow.build run_demo --out run_demo/MonoBow.html
python -m monobow.studio run_demo --lab --out run_demo/Studio.html
```

打开 `run_demo/Studio.html`，在「扰动复测」选「扩展 B · 18」。听同一工况下的三次动作，稳定窗由 89 变为 86，再达到 100。策略在复测前已经冻结，每次失败才允许换动作。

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
- [@0xfflock 分享的机器人练琴视频](https://x.com/0xfflock/status/2138420825946759246) 是摄影棚构图、停弓回望、挥鞭节奏和通过后等待动作的视觉参考。

### 许可证

© 2026 Fan Zhou · [MIT](LICENSE)。允许使用、修改、分发和商用，请保留版权及许可声明。随附的 [Three.js](monobow/web/vendor/THREE-LICENSE.txt) 保留原许可。以上外部帖子和视频的权利归各自权利人，未包含在本项目的 MIT 授权中。

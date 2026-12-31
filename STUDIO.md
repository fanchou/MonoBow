# 07 号练习室

默认播放训练中的每一弓。每次收弓，只依据这一弓的声音决定是否挥鞭。选择「每轮一弓」可按学习器的整轮验收标准快速回顾。切换机位、暂停、重放都不会影响训练。

[查看网格和仿真验收](ACCEPTANCE.md)。从完整训练目录运行 `python -m monobow.robust run` 后，再按下文使用 `--lab` 打包，「失败重试」会列出首弓失败的全部工况，可以在同一场景中逐弓比较。

## 参考来源

[启发式学习的讨论 · @Trinkle23897](https://x.com/Trinkle23897/status/2138156935421755597) 为学习策略提供了思路。[机器人练琴视频 · @0xfflock](https://x.com/0xfflock/status/2138420825946759246) 为构图、挥鞭和停顿节奏提供了参考。场景、琴声和拟音由本项目程序生成。外部原帖与视频保留各自权利。

## 如何观看

- 默认单页同时显示 07 号机器人、频谱、学习曲线、运弓参数和策略奖励。按空格播放或暂停，左右键切换试弓，±1 帧按钮按 1/60 秒步进。切到 0.25 倍速可以看清扬鞭、触肩与回弹。
- 点击柱子切换训练轮次，点击曲线下方每个小格精确选择一弓。切换右侧工况会同步更新录音、姿态、听音结果和参数。频谱游标只覆盖原始的 2.5 秒琴声，收弓后停在末端，时间条继续到反应结束。暂停选中试弓时可预览整弓测量值，播放时随进度显示判定与动作。
- 点击或拖动右侧频谱定位到 0 至 2.5 秒之间的任意位置。播放中松手后从该处继续，暂停时松手会保留当前位置。频谱获得焦点后，左右键移动 20 毫秒，Shift 加左右键移动 100 毫秒，Home 和 End 分别跳到起弓和收弓。右上角标注最近一个完整分析窗的音高与累计稳定窗数，整弓统计仍保留在频谱下方。
- 切换全景、侧面、琴桥、指尖或自动分镜。拖动旋转，滚轮缩放，双击复位。点「乐谱」显示进度，点「全屏」放大左侧场景。WebGL 不可用时退回二维机构示意，此时无法展示立体触肩。
- 「扰动验证」显示冻结动作的网格和随机验证数据。完成扰动复测后，「失败重试」可在同一扰动下逐弓比较。切回「学习回放」时保留离开的轮次、工况与播放位置。

## 反馈方式与判定时序

默认命令读取保存的动作参数，重新仿真整场训练。若已生成训练目录，可传入目录名直接读取录音和轨迹。要观察一次新训练，加上 `live --studio`。

```bash
python -m monobow.studio
python -m monobow.live --studio --out run_live --seed 17 --attempts 40
```

默认跟随最新一轮，点播放即可按顺序回听。每完成一轮，服务器按原始顺序追加标准、低弦位、高弦位三次录音。训练可以比播放快。播放赶上进度时会等新结果。页面只在本机提供服务，训练结束后保存 `run_live/MonoBow-Studio.html` 和 `run_live/MonoBow.html`，按 Ctrl+C 关闭服务。

| 播放方式 | 命令行选项 | 种子 17 的记录 | 判定依据 |
| --- | --- | --- | --- |
| 逐弓反馈 | `--mode bows` | 120 弓，62 次击打 | 每一弓独立判定，按原顺序完整播放 |
| 每轮一弓 | `--mode rounds` | 40 轮，31 次击打 | 整轮须 3/3 通过。有失败就播放得分最低的失败录音，全过则播放得分最低的通过录音 |
| 只听标准工况 | `--mode standard` | 40 弓，20 次击打 | 仅检查每轮的标准工况 |

默认实验室可以在三种方式间切换。手动切换工况时会回到逐弓模式。传入 `--stage-only` 可单独打包摄影棚。嵌入影片时会锁定对应时间线。传入 `--trials` 可以指定顺序、重复或选择部分轮次，单独使用时默认只听标准工况。

```bash
python -m monobow.studio --trials 10 --mode bows --out compare.html
python -m monobow.studio --trials 32 16 17 --out replay.html
python -m monobow.studio --mode rounds --wav rounds.wav --out rounds.html
```

听音器分析整段 2.5 秒的试弓，沿用[训练门槛](monobow/listener.py)。收弓前仅显示测得的音偏。失败时，机器人在 0.1 秒后转头。程序根据稳定窗缺口、音偏和音量波动计算延迟，从收弓到触肩需要 0.80 至 1.10 秒。误差越大，停顿越短。通过时机械臂保持静止，机器人回望半秒再确认通过、点头。

例如第 16 轮标准工况的稳定窗为 94/100，差一个才过线，收弓后 1.10 秒触肩。第 17 轮三次都通过。第 18 轮高弦位的稳定窗为 0/100，收弓后 0.80 秒触肩。[全部判定和触肩帧](evidence/feedback.json) 均从听音结果生成。

## 如何读谱面

谱面左侧为真实轮次和工况，STD、LOW、HIGH 分别表示标准、低弦位、高弦位。每次播放一弓，谱面上的十二个符号标记这次运弓的进度。右侧数值来自听音器，尚无可信周期时显示横线。收弓后红色百分比为稳定窗比例，绿勾代表通过。三个小记号按工况排列，逐弓播放时只揭示已经判定的结果。

学习曲线下方的小格可以跳转。绿色代表通过，橙色代表失败，灰色代表尚未判定。触肩瞬间才增加击打数。倒退、逐帧和切换模式时，统计会根据当前播放位置重新计算。

## 听清挥鞭和触肩

听到失败或点击「收弓」查看判定后，点「听挥鞭」。播放从扬鞭开始，到触肩后 0.6 秒暂停。该按钮仅出现在失败片段。左侧时间按钮仍用于逐帧定位。

连播时，Web Audio 会预先安排下一弓的起点。切到单次、改变速度或切换工况时会撤销原先安排。试听只覆盖本次挥鞭，暂停后恢复仍会在原定的触肩后 0.6 秒停下。

[foley.py](monobow/foley.py) 先用逐渐向高频移动的气流声表现加速。鞭梢在触肩前约 36 至 39 毫秒发出脆响。触肩帧开始混入表面拍击、空腔共振和金属支架的短促颤动，随后是室内早期反射。反应更快时，挥动和破空声的持续时间也会缩短。所有时间以同一个触肩帧为基准。音效属于合成拟音，参数没有经过实物标定。

```bash
python -m monobow.studio --wav studio.wav --out Studio.html
```

导出的 WAV、MP4 和独立摄影棚使用同一混音。实验室用同一时间线播放原始试弓和独立的反馈尾声。已有影片不会自动更新，使用 `--film` 时请按下文重新渲染并编码。实验室里仍保存未加入拟音的试弓录音。

## 场景和训练如何对齐

- [听音与动作](monobow/feedback.py) 先核对原始 PCM 哈希。新训练保留浮点信号，先校验它与 WAV 一致再重新评分。旧记录可使用 16 位 WAV 重新评分，极接近阈值的录音可能受到量化影响。`tools/feedback_audit.py` 会比较训练原判和重评分，出现差异时报告失败。每弓只播放一次完整录音，拟音在评分后混入。
- `monobow/web/sculpt.js` 生成机器人外壳、镜头、关节、线缆、指节、弓、四弦小提琴、辅助机械臂、话筒悬架和底座。全部几何由代码创建，场景未嵌入参考帧或参考音轨。
- `monobow/web/director.js` 将仿真记录中沿弓方向的位置归一化为画面行程，收弓后抬起复位。臂长固定，双臂用逆运动学跟随弓根和琴颈，弓毛按距桥位置和落弓间隙跟随 A 弦。鞭绳使用样条引导和中心线总长度约束，鞭梢沿肩盖外侧接近。摄影棚采用程序化木纹、柔光高光、接触暗部、深度阴影和地面标线。
- `monobow/web/score.js` 在网页和编码时使用同一套五线谱绘图。自动机位在收弓前切回全景，同时展示演奏者和辅助臂。每次滑动时间条都从时间直接计算姿态，无须从开头积分。
- 训练模型仍是四轴运弓机构加一根发声弦。三根附加琴弦仅参与显示。头部、手指、辅助臂、闪避和复位由程序动画呈现。鞭梢与肩部的视觉接触没有求解碰撞力，指尖没有改变音高。影片不能用于验证双臂动力学或证明实机演奏能力。

## 从训练目录重新生成

安装主项目依赖后，在根目录运行下列命令。已有 `run/MonoBow.html` 时可以跳过第一步。两种入口都可以独立生成实验室页面，无须安装影片工具。

```bash
python -m monobow.build run --out run/MonoBow.html
python -m monobow.studio run --lab --out run/MonoBow-Studio.html
python -m unittest discover -v
python tools/audit.py run
```

完整影片渲染在 Linux EGL 环境验证。使用 Node.js、FFmpeg、Python 3.12 和下列依赖。无独立显卡时可使用 Mesa llvmpipe。渲染器按帧断点续跑，修改模型、帧率、分辨率或镜头后应换用空的帧目录。多次运行请保持渲染和编码的帧率一致。

```bash
python -m pip install -r tools/studio-requirements.txt
python -m playwright install chromium
python tools/studio_film.py run run_frames --width 960 --fps 20 --samples 1 --mode rounds
python tools/studio_encode.py run run_frames run/rounds.mp4 --fps 20 --mode rounds
python -m monobow.studio run --lab --mode rounds --film run/rounds.mp4 --wav run/rounds.wav --out run/rounds.html
```

`tools/links.cjs` 从同一 Three.js 场景导出刚体网格和逐帧矩阵，`tools/studio_film.py` 使用共享着色器离屏渲染，`tools/studio_encode.py` 绘制谱面并合成音轨。使用已安装的 Chromium 时，可将 `--exe` 加到编码命令中并指定路径。三个步骤中的 `--mode`、`--trials` 必须一致。要导出每一弓，可同时去掉三处 `--mode rounds`。20 fps 与 60 fps 均能呈现触肩帧。

编码时会写入同名的 `.timeline.json`。内嵌影片前需保留这份文件，程序会核对影片、录音和事件。旧影片需重新生成。

## 首页截图和视频预览

首页采用种子 17 的实际 Chromium 页面截图。视频使用「每轮一弓」时间线，40 轮原速回放共 175.5 秒，另有 3 秒结果和来源。片中每轮结束才揭示分数，第 17 轮首次全部通过，第 32 轮综合分最高。片尾列出第 32 轮标准工况的结果，右侧保留最后一弓的读数。项目地址和两条参考来源也保存在视频元数据中。

上面的命令导出三维场景与谱面。首页的仪表盘版本另行合成了学习曲线、频谱、参数和逐轮说明。下列命令更新截图与试听音轨，截图建议安装中文字体，可传入 `--exe` 指定浏览器路径。

```bash
python tools/screenshots.py run/MonoBow-Studio.html
ffmpeg -i run/rounds.wav -i run/rounds.mp4 -map 0:a -map_metadata 1 -c:a libmp3lame -b:a 80k docs/media/studio.mp3
```

已有仪表盘母版时，用以下命令生成首页的 720p 预览，保留音轨和章节。

```bash
ffmpeg -i MonoBow-40-Rounds-Lab.mp4 -map 0:v:0 -map 0:a:0 -map_metadata 0 -map_chapters 0 -vf scale=1280:720:flags=lanczos -c:v libx264 -preset veryfast -crf 26 -g 100 -force_key_frames chapters -c:a copy -movflags +faststart docs/media/preview.mp4
```

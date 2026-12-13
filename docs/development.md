# KrystallizeD Audio 5.1 开发与构建

[项目首页](../README.md) · [Windows 使用说明](windows.md) · [示例快速上手](../examples/README.md)

以下命令都在仓库根目录运行。首次使用请按[项目首页](../README.md#怎样从源码运行)安装 Python 依赖，运行 `python tools/fetch_models.py` 下载并校验两个 [节拍检测文件](../krystallized/models/README.md)。重复运行只补齐缺失或校验失败的文件。可用 `python tools/fetch_models.py --check` 离线检查。

## 组件与经典场景

运行 `python tools/showreel.py build/Showreel.mp4` 可生成三景混剪样片。

![工作区](images/studio5.png)

### 组件预设一览

| 组件 | 预设数 | 样式举例 |
| --- | ---: | --- |
| 频谱 | 12 | 星轨、霓虹山脉、钛白音柱 |
| 波形 | 8 | 潮汐丝带、裂空电弧、双生引力 |
| 液态光环 | 8 | 液态白银、琉璃冰川、流动霓虹 |
| 曲目封面 | 8 | 留声圆片、铂金唱盘、光学取景器 |
| 文字 | 12 | 曲名、演出者、自定义文字、动态 BPM |
| 图片与标志 | 8 | 透明标志、宽幅照片、荧光头像 |
| 播放进度 | 8 | 游标时间轴、刻度尺、星环倒计时 |
| 几何图形 | 10 | 毛玻璃底板、渐变光盘、取景框 |
| 粒子 | 8 | 浮光星尘、超越光速、北境飘雪 |
| 光效 | 8 | 深海柔光、水平炫光、极地光幕 |
| 背景 | 25 | 极光之夜、霓虹公路、晚霞山谷、浅海波光、日环食、自选视频 |

### 哪些参数可以做动画？

「霓虹飞驰」「雾谷来信」「蓝色星冕」由普通图层组成，分别演示饱和度、亮度和镜头推近的动画。在「场景参数 → 风格」点参数旁的菱形记录第一帧，移到另一个时间调整该参数即可记录下一帧。

模板的 `fx.scene_keys` 按参数保存轨道。下面的例子在前半首逐渐恢复亮度，在 30% 处从起音切到同步，在 70% 处开始按响度连续响应。

```json
{
  "brightness": [[0, 0.4], [0.5, 1.0]],
  "beat_source": [[0, "auto"], [0.3, "sync"], [0.7, "audio"]]
}
```

每个点为 `[歌曲进度, 参数值]`。进度在 0–1 之间严格递增，首尾保持。数值轨道平滑插值，模式轨道在到达关键帧时切换，上一种模式的包络在此截断。可用数值见 [SCENE_RANGES](../krystallized/effects.py)。`--brightness`、`--contrast`、`--saturation`、`--response` 可设为 0–2，默认 1。显式指定命令行值只覆盖对应参数的轨道。

### 经典场景

| [棱镜](../examples/prism.json) | [电弧](../examples/voltage.json) | [月蚀](../examples/eclipse.json) |
| --- | --- | --- |
| ![棱镜](images/prism.png) | ![电弧](images/voltage.png) | ![月蚀](images/eclipse.png) |
| 玻璃横幅、放射光束、分层波峰 | 双电光波形、彩边宽柱、深空粒子 | 液态银环、折射光谱、点阵峰值 |

| [糖心 · 蜜桃粉](../examples/sugar.json) | [赤夜 · 绯红黑](../examples/noir.json) |
| --- | --- |
| ![糖心](images/sugar.png) | ![赤夜](images/noir.png) |
| 兔子相框、薄荷渐变圆柱与爱心星尘 | 旋转刻度、红色扫描光与斜切频谱 |

五套主题的片头默认 3.6 秒，最长为视频时长的四分之一。「片头时长」设为 0 可直接进入主画面。月蚀的银环属于「波形」图层，赤夜的旋转刻度属于「曲线网格」图层。切到环形频谱后，封面移至中央。经典场景兼容旧版的[柱状](../examples/bars.json)和[环形](../examples/ring.json)布局。

桌面编辑器读取第 1 至 4 版模板，将旧主题转换为保留原始绘制方式的可编辑图层。桌面保存的第 4 版布局包含图层、关键帧、节拍判定、响度响应曲线和触发音符。含 5.0 新字段的模板请使用 5.0 或更高版本打开。旧模板中的每拍和下拍分别映射到同步的 `1/4` 和 `bar`，已选 MIDI 的模板转为触发模式。

拖入布局 JSON 会保留当前音频、封面和曲目信息。分享时请同时提供外部图片和视频，跨盘符的素材会记录绝对路径。速度、起音标记增删和鼓轨偏移另存于节拍图。更换设备时，有独立鼓轨的工程还需导入对应音频。

渲染器直接加载[随附字体](../krystallized/fonts/README.md)。标题过长会自动缩小，仍放不下时显示省略号。中文与中英混排标题使用 Noto Sans SC 或 Noto Serif SC。

### 5.1 模板库与交换格式

[模板库](../krystallized/template_library.py)使用主编辑器的 PySide6 页面。缩略图按当前歌曲和时间生成，共用单线程预览队列。编辑模板继续调用原有草稿、应用、取消和撤销流程。没有第二个编辑器进程，Windows 发行版无需 Tk。完整的源码自检仍包含旧界面的 Tk 测试。

- [模板包](../krystallized/template_pack.py)使用 KrysForge 格式 1，包含 `manifest.json`、`template.json`、可选的 `preview.png` 与 `assets/`。支持只含一份布局 JSON 和素材的普通 ZIP。清单声明最低应用版本 5.1.0。模板引用仅解析包内相对路径。
- 读取时依次检查文件清单、大小、模板、素材。压缩包上限 128 MiB，展开上限 256 MiB，单文件 64 MiB，最多 400 项。布局 JSON 上限 8 MB，预览文件上限 8 MiB、1600 万像素，图片素材上限 4000 万像素。导出前移除本地字体和 MIDI 来源名，写出后复读校验。安装时同名另存，最后写入 JSON，失败时只清理本次创建的文件。
- 分区调色使用 `fx.cover_grade`、`fx.background_grade`、`fx.motion_grade`。RGB、亮度、对比度、饱和度取 0–2，色相取 −180 至 180 度。全画面调色与场景关键帧合成，混剪在转场后调色一次。字体路径存为 `title_font`、`artist_font`，文件缺失时使用主题字体。未启用的字段不写入 JSON。
- 发布脚本以「雾谷来信」生成 `examples/Mist.krystpack.zip`，用程序合成的音频制作预览。回归覆盖见[交换格式](../tests/test_template_pack.py)、[模板库](../tests/test_library51.py)、[调色渲染](../tests/test_color_grade.py)和[界面](../tests/test_appearance.py)。

感谢 RtTriangleQwQ 的 [KrysForge 与整合代码](https://github.com/Alexinprison/KrystallizeD-Audio/pull/1)。5.1 使用其 MIT 授权的调色思路与部分实现，保留模板包互通能力，使用项目原生 Qt 控件。

## 开发与批量导出

以下操作面向源码用户。日常使用 Windows 版请直接打开发布目录中的启动器。源码环境要求 Python 3.10 以上，推荐 3.12。将下列命令中的 `python` 换成虚拟环境的 Python 路径即可。

```powershell
python -m pip install -r requirements.txt
python tools/fetch_models.py
python -m krystallized
```

### 怎样在命令行复现四种模式？

`preview` 保存 PNG，`--at` 指定秒数。前两条命令可复现上方糖心和赤夜的预览图，示例音频没有内嵌封面。导入自带封面的音乐或指定 `--cover` 时，主题相框显示该封面。

```powershell
python -m krystallized preview examples/Afterglow.wav build/sugar.png --template examples/sugar.json --artist "KrystallizeD Audio" --at 4.52
python -m krystallized preview examples/Afterglow.wav build/noir.png --template examples/noir.json --artist "KrystallizeD Audio" --at 4.52
python -m krystallized preview examples/Afterglow.wav build/bar.png --theme sugar --beat-source sync --bpm 120 --beats-per-bar 6 --beat-unit 8 --sync-division bar --at 3.04
python -m krystallized preview krystallized/assets/Untitled.mp3 build/audio.png --theme noir --beat-source audio --audio-source drums --drum-track krystallized/assets/drum.mp3 --drum-offset -1 --push-smoothing 0.08 --at 6.05
python -m krystallized preview krystallized/assets/Untitled.mp3 build/trigger.png --template examples/free.json --midi examples/Camera.mid --push-attack 0.025 --push-sustain 0.045 --push-decay 0.18 --at 6.46
```

| 目标 | 命令行设置 |
| --- | --- |
| 跟随原曲起音 | `--beat-source auto`。新场景默认自动，加载模板时沿用其中的判定方式和模式关键帧。 |
| 按速度循环 | `--beat-source sync`。用 `--sync-division` 选择 `1/1`、`1/2`、`1/4`（默认）、`1/8`、`1/16`、`1/32` 或 `bar`。 |
| 连续跟随响度 | `--beat-source audio --audio-source drums` 优先读取独立鼓轨，缺少时回退原曲。`--audio-source mix` 始终读取原曲。用 `--push-threshold -24` 设置 −24 dBFS 阈值，用 `--template` 载入自定义曲线。 |
| 按音符力度触发 | `--midi 文件.mid` 读取音符并默认启用触发模式。兼容别名 `--camera-midi`。用 `--beat-source trigger` 可直接使用模板里的音符。 |
| 改变全局响应 | `--response 0.7` 将节拍响应调到 70%。`--shake` 控制抖动幅度，`--shake-period` 控制抖动间隔，`--push` 单独控制推近。 |

- `--bpm 127.5 --first-beat 0.16` 指定速度和第一拍的秒数。变速时改用 `--tempo-map 节拍图.json`，每段首拍重新起算。手填 BPM 只改网格和速度读数，按网格触发需选同步模式。`--beat-offset -25` 将歌曲节拍和起音提前 25 毫秒。
- 拍号默认 4/4。`--beats-per-bar` 设置分子，范围 2–12。`--beat-unit` 设置分母，可选 2、4、8、16。以 120 BPM、6/8 拍为例，`bar` 每 1.5 秒一次，`1/1` 仍是四个四分音符，每 2 秒一次。
- `--drum-track Drums.wav` 导入已准备好的鼓轨，`--drum-offset 18` 让鼓轨延后 18 毫秒。独立鼓轨只参与分析，导出的音轨始终取自原曲。默认频谱跟随原曲，可在编辑器中另选鼓轨。
- MIDI 默认保留文件自身时间。添加 `--midi-follow` 会将文件的四分音符位置换算至当前歌曲网格，包含分段变速、首拍与全局偏移。`--midi-offset -25` 另将触发提前 25 毫秒，范围 ±60,000 毫秒。`--drum-offset` 只影响鼓轨。
- 如加载含旧鼓点的 [DrumSketch.json](../examples/DrumSketch.json)，底鼓、军鼓和踩镲转为 MIDI 音高 36、38、42，原有力度随之转换。显式传入的 `--midi` 优先。要在歌曲中途才开始使用导入的音符，可保留模板的模式关键帧，省略固定的 `--beat-source`。

### 怎样导出视频？

```powershell
python -m krystallized export krystallized/assets/Untitled.mp3 build/remix.mp4 --template examples/Remix.json --beat-source auto --drum-track krystallized/assets/drum.mp3 --drum-offset -1 --bpm 150 --first-beat 0.027 --profile final --audio aac
python -m krystallized export krystallized/assets/Untitled.mp3 build/single.mp4 --theme voltage --profile final --audio aac
python -m krystallized export examples/Afterglow.wav build/crop.mp4 --background-video build/single.mp4 --background-fit fill --background-focus 0.4 0.5 --background-zoom 1.3 --beat-source audio --push-smoothing 0.08
python -m krystallized export krystallized/assets/Untitled.mp3 build/medley.mp4 --medley --profile final --audio aac
python -m krystallized export examples/Afterglow.wav build/custom.mp4 --template examples/prism.json --title "暮色余晖" --artist "KrystallizeD Audio"
```

- `--background-image PATH` 或 `--background-video PATH` 替换背景。用 `--background-fit fill|fit` 选择铺满裁剪或完整显示，`--background-focus X Y` 指定水平和竖直位置，范围 0–1，默认居中。`--background-zoom` 为 1–4 倍。自由模板优先替换最上方可见背景层。视频只取画面，以歌曲时间定位并循环播放。
- `--template 文件.json` 可使用自由或经典布局。`python tools/remix.py` 会重建 `examples/free.json` 和 `examples/Remix.json`。
- `gui [音频文件]` 启动桌面编辑器。`demo` 可生成 8 秒的合成音乐。命令行可用 `--safe-area-debug` 主动将辅助线绘制到画面上。
- `export` 生成 H.264、yuv420p、CRF 18、faststart 的 MP4。默认 `--profile draft` 为 720p30，`--profile final` 为 1080p60。音轨可选 `--audio auto|aac|alac`。写入已有文件需显式传入 `--force`。
- `--seconds N` 截取前 N 秒。存在场景或图层关键帧时先分析整首，保留原有动画时序。没有关键帧时命令行只分析片段，相对能量、节拍和切点可能与桌面端的全曲分析略有不同。
- `--theme prism|voltage|eclipse|sugar|noir|legacy` 选择场景，`--mode bars|ring` 选择频谱样式，`--palette dusk|lagoon|ember|candy|crimson` 选择配色。`--title`、`--artist` 和 `--cover` 覆盖曲目信息和封面。
- `--medley` 以自动混剪方式预览或导出，使用预设布局。单景模式下，`--impact`、`--dispersion`、`--depth` 和 `--director` 依次控制冲击、色散、空间纵深和段落变化，范围 0 到 1。`--opener` 以秒计，范围 0 到 5。
- 使用 `python -m krystallized export --help` 查看完整参数。下表为常用单景选项。

| 参数 | 含义 |
| --- | --- |
| `--layout left\|center`、`--font modern\|classic` | 对齐方式和标题字体 |
| `--intensity low\|medium\|high`、`--background gradient\|cover\|image\|video` | 整体强度和背景来源。指定媒体文件时自动选择对应模式 |
| `--lights`、`--drift`、`--vignette`、`--grid`、`--particles` | 光斑、漂移、暗角、曲线网格、星尘 |
| `--shake`、`--push`、`--blur` | 平滑镜头抖动、推近和短曝光。运动模糊取样于镜头轨迹，静止时无效果 |
| `--bloom`、`--grain`、`--hue`、`--flash` | 高光泛光、颗粒、节拍色相偏移与低强度闪光 |
| `--cover-motion`、`--bass-scale`、`--peaks`、`--trails` | 封面微旋与位移、低频缩放、峰值标记和拖尾 |
| `--text-rise`、`--text-scale`、`--tracking` | 淡入时上移、标题节拍缩放和副标题字距 |
| `--edge-style outline\|shadow`、`--text-edge` | 单层边缘样式和强度，关闭用 `--text-edge 0` |
| `--text-gradient`、`--text-glow` | 标题渐变和标题局部辉光 |

时间参数以秒计。保持线和拖尾分别由 `--peaks 0` 和 `--trails 0` 关闭。

| 参数 | 棱镜默认值 | 范围与作用 |
| --- | ---: | --- |
| `--intro` / `--outro` | 0.8 / 1.5 | 0–1.5 / 0–2，0 关闭对应过渡 |
| `--typewriter` | 0 | 0–1.5，逐字显示总时长 |
| `--decay` | 0.26 | 0.08–1.2，节拍触发后的回弹时长 |
| `--push-smoothing` | 0.05 | 0–1，电平曲线输出平滑时间，0 即时跟随 |
| `--push-attack` | 0 | 0–2，自动、同步和触发模式从事件到峰值的时长 |
| `--push-sustain` | 0 | 0–3，到达峰值后的停留时间 |
| `--push-decay` | 跟随 `--decay` | 0.02–5，节拍包络从峰值回落的时长 |
| `--hold` / `--trail-time` | 0.24 / 0.18 | 0.04–1.5 / 0.04–0.75，峰值停留与拖尾记忆 |
| `--drift-period` | 24 | 6–120，光斑基础周期，低频越强漂移越快 |
| `--shake-period` | 0.16 | 0.08–0.6，平滑随机位移的控制点间隔 |
| `--grain-period` | 0.05 | 0.016–0.5，颗粒纹理更新间隔 |
| `--shutter` | 0.022 | 0.001–0.08，运动模糊曝光时间 |

## 构建 Windows 便携目录

在安装了项目依赖的 Python 3.12 环境中使用 pip 和 uv 构建。构建机需要网络获取 Windows 运行库和编译器。若未安装对应版本的 Zig，构建脚本会在项目的 `build/` 下临时安装。程序用户无需安装这些工具。

```powershell
python tools/fetch_models.py
python tools/build_windows.py
```

默认产物在 `dist/KrystallizeD Audio 5.1/`，其中的启动器只负责调用当前目录的 `runtime/pythonw.exe`，参数直接传给 `app/launch.py`。在 Windows 或 Linux 上均可构建。若要指定输出位置，请给出新的文件夹路径。已存在的非空目录会保留。程序、模型与运行库都直接从发布文件夹加载。

构建时，脚本为 `krystallized/assets/` 中的原曲和鼓轨生成可校验的分析缓存，并用这两轨和 `examples/Remix.json` 自动渲染 `Freestyle.mp4`。样片采用默认的自动模式，标有「独立鼓组」的图层读取配套鼓轨。已有对应的样片时，可以加 `--sample-video 文件路径` 直接复用。成片仅进入发布目录。

构建脚本从 [Windows 使用说明](windows.md) 和[示例快速上手](../examples/README.md)生成两份便携版 Markdown，自动改写图片和样片链接。只更新文档可运行 `python tools/build_windows.py --readme-only "dist/KrystallizeD Audio 5.1"`。源码中的 `scripts/run.bat` 和 `scripts/verify.bat` 留给开发与自检使用。

程序使用 PySide6 / Qt、OpenCV、Pillow、NumPy、sounddevice、ONNX Runtime 与 imageio-ffmpeg。模型来源、校验值和授权见[离线模型说明](../krystallized/models/README.md)。相关许可随包附带，另见 [Qt LGPL](../tools/Qt-LGPL-3.txt)、[FFmpeg GPL](../tools/FFmpeg-GPL-3.txt) 及[字体授权](../krystallized/fonts/README.md)。可通过源代码重建并替换依赖。糖心和赤夜的默认封面由 [artwork.py](../krystallized/artwork.py) 在本地绘制。原有两幅幻想插画由图像生成工具创作，示例曲目《ToiletCard》、配套鼓轨和内嵌封面由项目维护者提供，代码的 MIT 许可不涵盖这些媒体。

Linux 和 macOS 可在虚拟环境安装相同依赖后运行 `python -m krystallized`。Linux 图形会话可能还需 Qt 平台插件对应的系统库、PortAudio 和中文字体。无图形环境可使用批量导出和 PNG 预览。仅完整旧版兼容测试还需 Tk。macOS 未做实机验证。

## 如何自检和发布？

运行 `python scripts/verify.py` 执行完整测试。Windows 也可运行 `scripts\verify.bat`。在没有桌面的 Ubuntu 环境中，先装好 Python 的 Tk 支持，再运行以下命令。

```sh
sudo apt-get update
sudo apt-get install -y xvfb xauth fonts-noto-cjk libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libportaudio2
xvfb-run -a python scripts/verify.py
```

[GitHub Actions](../.github/workflows/test.yml) 在 Windows 和 Linux 上分别自检。发布前同步 `pyproject.toml`、`krystallized/__init__.py` 和各处 Markdown 的版本与下载链接。若存在 `docs/releases/版本号.md`，工作流会把它追加到发布说明。推送与程序版本一致的标签（如 `v5.1.0`）后，两端测试都通过才会构建便携文件夹，并将 ZIP 和对应的 SHA-256 文件上传到 GitHub Releases。普通分支和拉取请求仅执行自检。

节拍检测文件使用独立的 [models-v1](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/models-v1) 发布。更新模型前需单独核对权重的再分发许可。当前仅提供 `beat_this_small0.onnx` 和 `logmel.onnx`，附带校验清单和许可。不要将自备模型提交到 Git、Git LFS 或 Release。

构建时按清单复制资源。压缩后，工作流用 `python tools/build_windows.py --check-zip "dist/KrystallizeD-Audio-5.1.0-Windows-x64.zip"` 核对模型目录、文件路径、大小、SHA-256 和节拍模型许可，防止旧权重或其他自备模型混入便携版。

## 音轨与分析

程序调用 FFmpeg 读取源音频，支持 MP3、WAV、FLAC、M4A、AAC、OGG、Opus、AIFF、WMA 等，具体解码能力取决于 FFmpeg 构建。分析使用 24 kHz 单声道副本，每 2 秒分块处理，采用 2048 点 Hann 窗 FFT，每秒提取 60 组特征。包括波形、64 个频带、相对 RMS 能量、频谱质心、12 维色度、起音强度、节拍和带衰减的脉冲。节拍识别结合 Beat This! 的拍点和小节首拍估计、局部起音、频谱通量与自相关。长歌分窗推理并抛弃重叠边缘，随后在每秒 240 组能量数据上定位瞬态。慢速切分、弱拍和自由速度仍可能误判，也可能检测到一半或两倍速度。

### 节拍信号怎样进入渲染器？

1. 导入后自动分析歌曲，将拍点、下拍、起音和绝对响度分别保存。自动模式采用原曲起音及其强度。节拍图的 `onset_add`、`onset_remove` 按未加全局偏移的歌曲秒数保存，编辑标记无需重新扫描音频。
2. 同步模式和 MIDI 编辑器共用 [BeatGrid](../krystallized/beat_grid.py)。手动分段以每段首拍为原点，自动模式根据相邻拍点插值。速度读数只在前后都有稳定拍距时切换，翻页通常持续 320 ms，显示动画不改变触发时刻。
3. 音频模式按每秒 60 组 RMS 电平连续映射幅度。阈值使用绝对 dBFS，曲线在阈值处从零开始，最多 32 个控制点，按电平线性插值后做可调的指数平滑。该模式直接使用曲线输出，跳过起势、保持和回落包络。
4. 触发模式读取标准 MIDI 格式 0 或 1，最大 16 MiB，最多 10 万个音符。默认按速度事件将 tick 换算为秒，未标速度时按 120 BPM。SMPTE 文件保持自身时间码。模板的 `fx.midi_events` 记录 `[起点秒数, 音高, 力度, 时长秒数]`，无需源文件。非零力度除以 127 得到单音峰值，和弦取最大力度。
5. [BeatProgram](../krystallized/response.py) 按播放时间取值。自动、同步和触发模式在重叠时取包络最大值。结果乘以场景的节拍响应，最高为 1。图层的「重拍」读取此值，其他选项如低频、下拍、起音和独立鼓组仍有独立来源。导出、拖动和运动模糊子帧都按相同时间轴采样。

### 镜头抖动在哪里调？

在「场景参数 → 动效 → 镜头抖动」修改幅度和间隔。主题对背景、封面、波形和频谱的合成画面做位移与推近，以镜像边缘补齐画面。标准图层顺序下，文字和进度条最后绘制，保持稳定。自由组合的镜头作用于整幅合成画面。想让背景单独动，可为背景层的水平或垂直位置选择「重拍」来源，关闭全局抖动。

视频背景按实际视频帧时间戳定位，忽略源视频的音轨。为控制内存，4K 等大尺寸输入在解码时等比缩至约 210 万像素以内，超过 100% 的取景放大可能降低清晰度。

成片按时间戳渲染并依序送给 FFmpeg。根据 CPU 数量和封面大小使用 1 至 3 个渲染线程，每个渲染器最多预备一帧。线程共享音频特征，只保留有限的静态图层、工作帧及编码缓冲。编码时重新打开原音频，分析副本和试听重采样均不会写入视频。

| 音轨选项 | 行为 |
| --- | --- |
| 自动保真 | MP3、AAC、ALAC、Opus 直接复制。常规 16/24 位 PCM 和 FLAC 转为 ALAC，沿用源采样率和声道。32 位 PCM、浮点 PCM 和可识别的高于 24 位原生 FLAC 优先复制。其他格式转 AAC。 |
| AAC 兼容 | 使用 AAC，目标码率 320 kb/s，有损。编码器可能按音源参数调整采样率或码率。 |
| ALAC 无损 | 强制转 ALAC，适合最高 24 位整数音源。高位深和浮点音源请用自动模式。 |

复制音频按编码包截断，视频按帧取整，尾部可能有微小时间差。个别高精度音轨需要新版 FFmpeg 和支持相应 MP4 音轨的播放器。若设备播放无声，可改选 AAC 兼容。

## 节拍测试

- `python tools/benchmark_beats.py` 用合成音频对比频谱通量与自相关基线，以及结合离线模型和瞬态校准的完整检测。按 ±50 毫秒一对一匹配，20 段共 560 个标注拍点。4.4 实测基线 F1 为 93.5%，完整检测为 100.0%，匹配拍点的绝对时间误差中位数分别为 7.2 和 1.0 毫秒。
- `python tools/benchmark_beats.py --bpms 72 89 104.3 116 132.3 149 175.2 204 --length 41` 测试另 26 段、1,066 个拍点，基线和完整检测的 F1 分别为 90.8% 和 100.0%。该组包含低速切分与突然变速，两个检测器都支持较慢的主拍、且夹在中间的音符持续较弱时，会抑制倍速误判。
- 以上两组历史统计只衡量合成信号上的拍点，不能视为真实歌曲的下拍或起音准确率。持续串音、弱起、切分与分段首拍见[节奏响应测试](../tests/test_audio_response.py)。命令行导入、模式覆盖和力度传递见 [5.0 命令行测试](../tests/test_cli5.py)。
- `python tools/check_sync.py` 生成 127 → 173 → 113 BPM 的 14 次鼓击，用四种模式控制白色图层的不透明度。5.0 实测中，自动和音频模式的绝对偏差中位数为 4.25 毫秒，最大 8.15 毫秒。同步和触发模式的中位数为 6.90 毫秒，最大 13.71 毫秒。四轮均使用 H.264 1080p60 与 ALAC 编码后解码，PCM 逐样本一致。音频模式关闭平滑，触发模式使用已知鼓击时间。60 fps 的帧间隔约为 16.7 毫秒，此实验不含显示器、蓝牙或音频设备延迟。

## 自检与排障

- 源码目录中运行 `python scripts/verify.py`。自检会短暂打开编辑器，在临时目录生成带中文标签和封面的测试音频，验证拖动、模板存取、分析、取消、音频保真和两档视频的实际解码。任何失败或跳过均视为未通过。Windows 源码自检脚本 `scripts/verify.bat` 会在项目目录生成 `verification.log`，记录系统和程序版本、测试结果和报错。仓库包含对应的 Windows 与 Linux CI 工作流。
- 可选的长视频自检使用 `.\scripts\verify.bat --long`（Windows PowerShell）或 `python scripts/verify.py --long`。它在常规自检通过后生成 10 分钟的示例曲目，以 1080p60 导出环形频谱，再解码全部 36,000 帧，逐秒比对原始双声道 PCM。请为临时文件预留约 2 GB 空间。测试时间取决于 CPU，完成后自动清理。
- 只运行单元测试可用 `python -m unittest discover -s tests -v`。无 FFmpeg 或图形桌面时，对应的集成测试会跳过。
- 找不到 FFmpeg 时，检查启动环境是否已安装 `imageio-ffmpeg`。便携版默认加载 `runtime` 中的 FFmpeg。源码运行时按 `KRYSTALLIZED_FFMPEG` 指定的程序、PATH 中的 `ffmpeg`、Python 包附带程序依次查找。自定义路径应指向可执行文件，例如 PowerShell 中使用 `$env:KRYSTALLIZED_FFMPEG = 'D:\Tools\ffmpeg.exe'`，再运行 `python -m krystallized`。建议使用含 libx264 的 FFmpeg 7 或更高版本。缺少 FFmpeg 时，仍可对整数 PCM WAV 静音预览和生成 PNG，音频标签读取和 MP4 导出需要 FFmpeg。
- 预览无声时检查系统输出设备、sounddevice 和 PortAudio。试听设备不可用不会阻止视频导出。预览播放使用本机时钟，低性能设备可能跳过部分预览帧。
- 视频使用随附字体。若罕见字符缺字，可将 `KRYSTALLIZED_FONT` 指向本机支持所需字符的 TTF/TTC 字体。若编辑器菜单缺字，请检查系统中文字体。
- 如果编码失败，检查可用磁盘空间、写入权限、FFmpeg 的 libx264 支持和音轨选项。Windows 上替换已有文件前请关掉占用该文件的播放器。

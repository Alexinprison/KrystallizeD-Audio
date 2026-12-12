# 开发与构建

[项目首页](../README.md) · [Windows 使用说明](windows.md) · [示例快速上手](../examples/README.md)

以下命令都在仓库根目录运行。首次使用请按[项目首页](../README.md#怎样从源码运行)安装 Python 依赖，运行 `python tools/fetch_models.py` 下载并校验两个 [节拍检测文件](../krystallized/models/README.md)。重复运行只补齐缺失或校验失败的文件。可用 `python tools/fetch_models.py --check` 离线检查。

## 组件与经典场景

运行 `python tools/showreel.py build/Showreel.mp4` 可生成三景混剪样片。

![工作区](images/studio4.png)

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

「霓虹飞驰」「雾谷来信」「蓝色星冕」由普通图层组成，分别演示饱和度、亮度和镜头推近的动画。保存模板后，可以在 `fx.scene_keys` 中查看每条轨道。例如下面的设置让画面从 40% 亮度逐渐恢复到原亮度，在后半首保持不变。

```json
{
  "brightness": [[0, 0.4], [0.5, 1.0]]
}
```

每个点为 `[歌曲进度, 参数值]`。进度在 0–1 之间严格递增，首尾保持，中间平滑插值。可用的参数及范围见 [Effects 与 RANGES](../krystallized/effects.py)。`--brightness`、`--contrast`、`--saturation` 可设为 0–2，1 表示原值。命令行指定固定值只覆盖对应参数的关键帧。

### 经典场景

| [棱镜](../examples/prism.json) | [电弧](../examples/voltage.json) | [月蚀](../examples/eclipse.json) |
| --- | --- | --- |
| ![棱镜](images/prism.png) | ![电弧](images/voltage.png) | ![月蚀](images/eclipse.png) |
| 玻璃横幅、放射光束、分层波峰 | 双电光波形、彩边宽柱、深空粒子 | 液态银环、折射光谱、点阵峰值 |

三套场景的片头默认 3.6 秒，最长为视频时长的四分之一。把「片头时长」设为 0 可直接进入主画面。月蚀的银环属于「波形」图层。选用环形频谱时，三套场景都切换到封面居中的构图。经典场景可打开旧版的[柱状](../examples/bars.json)和[环形](../examples/ring.json)布局，保留原有画面和动画。

桌面编辑器支持读取第 1 至 4 版模板。旧版主题在载入时转为保留原始绘制方式的图层。保存时统一使用第 4 版布局，包含主题图层、关键帧和镜头曲线等扩展字段。请使用 4.4 或更新的编辑器打开这类新文件。可将布局 JSON 拖入窗口，保留当前音频、封面和曲目信息。分享时请同时提供外部图片和视频。跨盘符的素材会记录绝对路径。

渲染器直接加载[随附字体](../krystallized/fonts/README.md)。标题过长会自动缩小，仍放不下时显示省略号。中文与中英混排标题使用 Noto Sans SC 或 Noto Serif SC。

## 开发与批量导出

以下操作面向源码用户。日常使用 Windows 版请直接打开发布目录中的启动器。源码环境要求 Python 3.10 以上，推荐 3.12。将下列命令中的 `python` 换成虚拟环境的 Python 路径即可。

```powershell
python -m pip install -r requirements.txt
python tools/fetch_models.py
python -m krystallized
python -m krystallized preview krystallized/assets/Untitled.mp3 build/frame.png --template examples/free.json --at 6.05
python -m krystallized export krystallized/assets/Untitled.mp3 build/remix.mp4 --template examples/Remix.json --drum-track krystallized/assets/drum.mp3 --drum-offset -1 --bpm 150 --first-beat 0.027 --profile final --audio aac
python -m krystallized preview krystallized/assets/Untitled.mp3 build/drums.png --template examples/Remix.json --tempo-map examples/DrumSketch.json --at 5.5
python -m krystallized preview krystallized/assets/Untitled.mp3 build/trigger.png --template examples/free.json --camera-midi examples/Camera.mid --push 0.85 --push-attack 0.025 --push-sustain 0.045 --push-decay 0.18 --at 6.46
python -m krystallized preview examples/Afterglow.wav build/bar.png --bpm 120 --beats-per-bar 4 --beat-source downbeat --camera-mode downbeat --push 0.7 --at 2.04
python -m krystallized export krystallized/assets/Untitled.mp3 build/single.mp4 --theme voltage --profile final --audio aac
python -m krystallized export examples/Afterglow.wav build/crop.mp4 --background-video build/single.mp4 --background-fit fill --background-focus 0.4 0.5 --background-zoom 1.3 --camera-mode audio --push-smoothing 0.08
python -m krystallized export krystallized/assets/Untitled.mp3 build/medley.mp4 --medley --profile final --audio aac
python -m krystallized export examples/Afterglow.wav build/custom.mp4 --template examples/prism.json --title "暮色余晖" --artist "KrystallizeD Audio"
```

- `--template 文件.json` 可使用自由或经典布局。`--bpm 127.5 --first-beat 0.16` 指定速度和首拍秒数，变速时改用 `--tempo-map 节拍图.json`。用 `--beat-offset -25` 将重拍提前 25 毫秒。手动模式下可用 `--beats-per-bar 3` 指定每小节 3 拍，默认 4，范围 2–12。每个变速段从下拍开始。
- `--beat-source hybrid|beat|downbeat|onset` 分别选择下拍加起音、每拍、仅下拍、仅起音，控制节拍响应和图层的「重拍」信号。图层也能独立选下拍、起音或响度曲线。
- `--drum-track Drums.wav` 导入鼓轨，`--separate-drums fast` 在本机快速分离鼓组。两者选其一。用 `--drum-offset 18` 让鼓轨延后 18 毫秒。使用包含手绘鼓点的节拍图时可直接重建鼓轨。指定其他鼓轨来源会覆盖手绘设置。
- `--camera-mode audio --push-threshold -24 --push 0.65 --push-smoothing 0.08` 按电平连续推近，阈值 −24 dBFS，峰值 65%，平滑时间 80 ms。启用鼓组跟随时读鼓轨，否则读原曲。用 `--template` 载入自定义曲线。
- `--camera-mode downbeat|onset` 选下拍或起音。`--camera-midi examples/Camera.mid` 载入新 MIDI 并切换到 MIDI 推进，`--camera-mode trigger` 可重用模板内的 MIDI 时间。
- `--background-image PATH` 或 `--background-video PATH` 替换背景。用 `--background-fit fill|fit` 选择铺满裁剪或完整显示，`--background-focus X Y` 指定水平和竖直位置，范围 0–1，默认居中。`--background-zoom` 为 1–4 倍。自由模板优先替换最上方可见背景层。视频只取画面，以歌曲时间定位并循环播放。
- `--midi-offset -25` 把镜头触发时间提前 25 毫秒，范围 ±60,000 毫秒。MIDI 独立于歌曲的 `--bpm`、`--beat-offset` 和 `--drum-offset`。同时指定 `--drum-track` 和 `--camera-midi` 时，鼓轨仍可驱动各图层。
- `python tools/remix.py` 可重新生成两个自由布局示例文件。旧版的主题、背景和单景特效开关用于经典布局。
- `gui [音频文件]` 启动桌面编辑器。`demo` 可生成旧版 8 秒示例音乐。运行 `python tools/showreel.py build/Showreel.mp4` 可用启动时的音乐和鼓轨生成完整混剪。
- `preview` 生成 PNG。用 `--at` 指定秒数。命令行可用 `--safe-area-debug` 主动把辅助线绘制到输出上。
- `export` 生成 H.264、yuv420p、CRF 18、faststart 的 MP4。默认 `--profile draft` 为 720p30，`--profile final` 为 1080p60。音轨可选 `--audio auto|aac|alac`。写入已有文件需显式传入 `--force`。
- `--seconds N` 截取前 N 秒。存在场景或图层关键帧时先分析整首，保留原有动画时序。没有关键帧时命令行只分析片段，相对能量、节拍和切点可能与桌面端的全曲分析略有不同。
- `--theme prism|voltage|eclipse|legacy` 选择场景，`--mode bars|ring` 选择频谱样式，`--palette dusk|lagoon|ember` 选择配色。`--title`、`--artist` 和 `--cover` 覆盖曲目信息和封面。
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
| `--push-attack` | 0 | 0–2，下拍、起音或 MIDI 从触发到峰值的时长 |
| `--push-sustain` | 0 | 0–3，到达峰值后的停留时间 |
| `--push-decay` | 跟随 `--decay` | 0.02–5，镜头单独回落时间，不改变其他节拍动效 |
| `--hold` / `--trail-time` | 0.24 / 0.18 | 0.04–1.5 / 0.04–0.75，峰值停留与拖尾记忆 |
| `--drift-period` | 24 | 6–120，光斑基础周期，低频越强漂移越快 |
| `--shake-period` | 0.16 | 0.08–0.6，平滑随机位移的控制点间隔 |
| `--grain-period` | 0.05 | 0.016–0.5，颗粒纹理更新间隔 |
| `--shutter` | 0.022 | 0.001–0.08，运动模糊曝光时间 |

## 怎样使用自备鼓组模型？

导入时的「预分析并分离鼓组」使用快速分离，无需额外模型。命令行的 `preview` 和 `export` 也可指定 `--separate-drums fast`。如需精细模式，请自备来源可信且自己有权使用的兼容模型，放在项目目录外。将第二条命令中的路径换成自己的文件。

```powershell
python -m krystallized preview krystallized/assets/Untitled.mp3 build/fast.png --separate-drums fast --at 6.05
python -m krystallized preview krystallized/assets/Untitled.mp3 build/studio.png --separate-drums studio --drum-model "D:\Models\drums.onnx" --at 6.05
```

精细模式优先使用 `--drum-model`，也可通过环境变量 `KRYSTALLIZED_DRUM_MODEL` 指定文件。未指定时，桌面端提示选择文件，命令行会提示补充路径。快速模式不会读取该变量。

兼容模型应在图中完成短时傅里叶变换，使用 44.1 kHz 双声道音频。输入 `mix` 为 float32，形状为 `[1, 2, 343980]`。输出 `stems` 为 float32，形状为 `[1, 4, 2, 343980]`，第一轨为鼓组。

## 构建 Windows 便携目录

在安装了项目依赖的 Python 3.12 环境中使用 pip 和 uv 构建。构建机需要网络获取 Windows 运行库和编译器。若未安装对应版本的 Zig，构建脚本会在项目的 `build/` 下临时安装。程序用户无需安装这些工具。

```powershell
python tools/fetch_models.py
python tools/build_windows.py
```

默认产物在 `dist/KrystallizeD Audio 4.4/`，其中的启动器只负责调用当前目录的 `runtime/pythonw.exe`，参数直接传给 `app/launch.py`。在 Windows 或 Linux 上均可构建。若要指定输出位置，请给出新的文件夹路径。已存在的非空目录会保留。程序、模型与运行库都直接从发布文件夹加载。

构建时，脚本为 `krystallized/assets/` 中的原曲和鼓轨生成可校验的分析缓存，并用这两轨和 `examples/Remix.json` 自动渲染 `Freestyle.mp4`。已有对应的样片时，可以加 `--sample-video 文件路径` 直接复用。成片仅进入发布目录。

构建脚本从 [Windows 使用说明](windows.md) 和[示例快速上手](../examples/README.md)生成两份便携版 Markdown，自动改写图片和样片链接。只更新文档可运行 `python tools/build_windows.py --readme-only "dist/KrystallizeD Audio 4.4"`。源码中的 `scripts/run.bat` 和 `scripts/verify.bat` 留给开发与自检使用。

程序使用 PySide6 / Qt、OpenCV、Pillow、NumPy、sounddevice、ONNX Runtime 与 imageio-ffmpeg。模型来源、校验值和授权见[离线模型说明](../krystallized/models/README.md)。相关许可随包附带，另见 [Qt LGPL](../tools/Qt-LGPL-3.txt)、[FFmpeg GPL](../tools/FFmpeg-GPL-3.txt) 及[字体授权](../krystallized/fonts/README.md)。可通过源代码重建并替换依赖。内置的两幅幻想插画由图像生成工具创作，示例曲目《ToiletCard》、配套鼓轨和内嵌封面由项目维护者提供，代码的 MIT 许可不涵盖这些媒体。

Linux 和 macOS 可在虚拟环境安装相同依赖后运行 `python -m krystallized`。Linux 图形会话可能还需 Qt 平台插件对应的系统库、PortAudio 和中文字体。无图形环境可使用批量导出和 PNG 预览。仅完整旧版兼容测试还需 Tk。macOS 未做实机验证。

## 如何自检和发布？

运行 `python scripts/verify.py` 执行完整测试。Windows 也可运行 `scripts\verify.bat`。在没有桌面的 Ubuntu 环境中，先装好 Python 的 Tk 支持，再运行以下命令。

```sh
sudo apt-get update
sudo apt-get install -y xvfb xauth fonts-noto-cjk libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libportaudio2
xvfb-run -a python scripts/verify.py
```

[GitHub Actions](../.github/workflows/test.yml) 在 Windows 和 Linux 上分别自检。发布前同步 `pyproject.toml`、`krystallized/__init__.py` 和各处 Markdown 的版本与下载链接。若存在 `docs/releases/版本号.md`，工作流会把它追加到发布说明。推送与程序版本一致的标签（如 `v4.4.0`）后，两端测试都通过才会构建便携文件夹，并将 ZIP 和对应的 SHA-256 文件上传到 GitHub Releases。普通分支和拉取请求仅执行自检。

节拍检测文件使用独立的 [models-v1](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/models-v1) 发布。更新模型前需单独核对权重的再分发许可。当前仅提供 `beat_this_small0.onnx` 和 `logmel.onnx`，附带校验清单和许可。不要将自备模型提交到 Git、Git LFS 或 Release。

构建时按清单复制资源。压缩后，工作流用 `python tools/build_windows.py --check-zip "dist/KrystallizeD-Audio-4.4.0-Windows-x64.zip"` 核对模型目录、文件路径、大小、SHA-256 和节拍模型许可，防止旧权重或其他自备模型混入便携版。

## 音轨与分析

程序调用 FFmpeg 读取源音频，支持 MP3、WAV、FLAC、M4A、AAC、OGG、Opus、AIFF、WMA 等，具体解码能力取决于 FFmpeg 构建。分析使用 24 kHz 单声道副本，每 2 秒分块处理，采用 2048 点 Hann 窗 FFT，每秒提取 60 组特征。包括波形、64 个频带、相对 RMS 能量、频谱质心、12 维色度、起音强度、节拍和带衰减的脉冲。节拍识别结合 Beat This! 的拍点和小节首拍估计、局部起音、频谱通量与自相关。长歌分窗推理并抛弃重叠边缘，随后在每秒 240 组能量数据上定位瞬态。重拍动画补偿了旧版约 45 毫秒的上升时间。慢速切分、弱拍和自由速度仍可能误判，也可能检测到一半或两倍速度。

低频包络取约 30 至 160 Hz 频段的能量，采用较快的上升和较慢的衰减。光斑使用包络积分计算位移。主题模板中的镜头对背景、封面、波形及频谱的合成画面做平滑随机位移与推近，以镜像边缘补齐画面。高亮提取、降采样、高斯模糊和叠加完成后再绘制文字和进度条，避免镜头引起文字抖动或模糊。

节拍、下拍和起音分别保存。默认组合突出下拍，普通拍权重为 0.62，起音最高 0.85，同一时刻取最大值。手绘鼓组可显式指定鼓点力度。手动分段按每段首拍计算拍点，自动分析只在变速前后都有稳定拍距时更新 BPM 读数。翻页通常持续 320 ms，按歌曲时间计算，拖动和并行导出都不改变拍点。

Audio 模式按每秒 60 组 RMS 电平计算曲线输入，单位 dBFS。启用独立鼓轨跟随时读取对齐后的鼓轨。阈值使用绝对电平，不随歌曲的最高电平改变。自定义曲线使用最多 32 个控制点，按 dBFS 线性插值，起点固定为阈值处的零幅度。输出先按电平查曲线，再做可调的指数平滑。「独立鼓组」控制图层缩放时，即使其他动画跟随原曲，仍使用独立鼓轨的电平。

MIDI 模式从标准 MIDI 文件（格式 0 或 1，最大 16 MiB）合并各轨的非零力度 Note On。每个时刻只记录一次，最多 10 万个触发点。按每四分音符的 tick 数和速度事件逐段换算秒数，缺省为 120 BPM。使用 SMPTE 时间码的文件按帧率和每帧的 tick 数换算。加载后仅保留文件名和触发时间，保存模板时写入 `fx.midi_name` 与 `fx.midi_notes`，不依赖源 MIDI 路径。时间参数和 `fx.midi_offset` 在 JSON 中均以秒计。

下拍、起音和 MIDI 按时间求起势、保持与回落的幅度。重叠时取最大值，避免密集音符叠加放大。MIDI 的单次峰值相同，按时间二分查找相邻音符，支持来回拖动、运动模糊子帧和并行渲染。切换到 Audio 时可保留 MIDI 设置。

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
- 这两组统计只衡量合成信号上的拍点，不能当作真实歌曲的下拍或起音准确率。持续串音、弱起、切分、手绘力度和分段首拍另见[节奏响应测试](../tests/test_audio_response.py)。
- `python tools/check_sync.py` 生成 127 → 173 → 113 BPM 的 14 次鼓击，分别用手动 BPM 和独立鼓轨控制白色图层的亮度。以 1080p60 编码后解码，从画面亮度峰值与音频鼓点计算偏差，并逐样本核对音频。两轮误差中位数均约 4.3 毫秒，最大约 8.2 毫秒。60 fps 帧间隔约 16.7 毫秒，此实验不含显示器、蓝牙或音频设备延迟。

## 自检与排障

- 源码目录中运行 `python scripts/verify.py`。自检会短暂打开编辑器，在临时目录生成带中文标签和封面的测试音频，验证拖动、模板存取、分析、取消、音频保真和两档视频的实际解码。任何失败或跳过均视为未通过。Windows 源码自检脚本 `scripts/verify.bat` 会在项目目录生成 `verification.log`，记录系统和程序版本、测试结果和报错。仓库包含对应的 Windows 与 Linux CI 工作流。
- 可选的长视频自检使用 `.\scripts\verify.bat --long`（Windows PowerShell）或 `python scripts/verify.py --long`。它在常规自检通过后生成 10 分钟的示例曲目，以 1080p60 导出环形频谱，再解码全部 36,000 帧，逐秒比对原始双声道 PCM。请为临时文件预留约 2 GB 空间。测试时间取决于 CPU，完成后自动清理。
- 只运行单元测试可用 `python -m unittest discover -s tests -v`。无 FFmpeg 或图形桌面时，对应的集成测试会跳过。
- 找不到 FFmpeg 时，检查启动环境是否已安装 `imageio-ffmpeg`。便携版默认加载 `runtime` 中的 FFmpeg。源码运行时按 `KRYSTALLIZED_FFMPEG` 指定的程序、PATH 中的 `ffmpeg`、Python 包附带程序依次查找。自定义路径应指向可执行文件，例如 PowerShell 中使用 `$env:KRYSTALLIZED_FFMPEG = 'D:\Tools\ffmpeg.exe'`，再运行 `python -m krystallized`。建议使用含 libx264 的 FFmpeg 7 或更高版本。缺少 FFmpeg 时，仍可对整数 PCM WAV 静音预览和生成 PNG，音频标签读取和 MP4 导出需要 FFmpeg。
- 预览无声时检查系统输出设备、sounddevice 和 PortAudio。试听设备不可用不会阻止视频导出。预览播放使用本机时钟，低性能设备可能跳过部分预览帧。
- 视频使用随附字体。若罕见字符缺字，可将 `KRYSTALLIZED_FONT` 指向本机支持所需字符的 TTF/TTC 字体。若编辑器菜单缺字，请检查系统中文字体。
- 如果编码失败，检查可用磁盘空间、写入权限、FFmpeg 的 libx264 支持和音轨选项。Windows 上替换已有文件前请关掉占用该文件的播放器。

# KrystallizeD Audio

一款在本地运行的音乐可视化编辑器。导入歌曲后，可以让频谱、封面、文字和光效随音乐变化，再把画面和原曲一起导出为 MP4。

[**下载 Windows x64 便携版 5.0.0**](https://github.com/Alexinprison/KrystallizeD-Audio/releases/download/v5.0.0/KrystallizeD-Audio-5.0.0-Windows-x64.zip) · [Windows 使用说明](docs/windows.md) · [示例快速上手](examples/README.md) · [命令行与构建](docs/development.md)

| 糖心 · 蜜桃粉 | 赤夜 · 绯红黑 |
| --- | --- |
| ![糖心](docs/images/sugar.png) | ![赤夜](docs/images/noir.png) |

**5.0** 可以在一首歌里切换四种节拍模式。导入时自动分析，直接在波形上改起音，也可以按分段 BPM 对拍、画响度曲线或编辑 MIDI 力度。[查看工作区和缩略导航条](docs/images/studio5.png) · [查看本版变化](docs/releases/5.0.0.md)

## Windows 上怎么下载和启动？

1. 在 [v5.0.0 发布页](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/v5.0.0) 下载 `KrystallizeD-Audio-5.0.0-Windows-x64.zip`。同名 `.sha256` 可以核对下载是否完整。
2. 右键选择「全部解压」，打开 `KrystallizeD Audio 5.0` 文件夹，双击 `KrystallizeD Audio.exe`。
3. 移动或分享时，请保留旁边的 `app`、`runtime` 和 `examples` 文件夹。包内已有 Beat This! 离线节拍检测文件，无需安装 Python 或运行 BAT。

**升级时请解压到新目录。** 5.0 已移除鼓组分离。使用已有鼓轨时，按 `Ctrl+M` 选「导入已有鼓轨…」。画鼓点的操作已移到 MIDI 触发编辑器。请保留原有模板和外部素材，无需复制旧模型。

## 第一次打开可以试什么？

1. 启动后会载入 Mameyudoufu 的《ToiletCard》和独立鼓轨。点「模板库 → 糖心」或「赤夜」，按空格试听。
2. 按 `Ctrl+O` 导入歌曲，预分析会直接开始。打开「场景参数 → 风格 → 节拍判定」，选一个模式。按 `Ctrl+B` 可手填 BPM、首拍、拍号和变速点。
3. 点「编辑模板」，从 11 类组件中选图层，设置位置、样式、音乐响应和关键帧。按 `Ctrl+S` 保存模板。
4. 按 `Ctrl+E`，选择「当前布局」，先用 720p30 试导一段，满意后选择 1080p60。视频里的声音来自原曲。

## 怎样让画面跟准节奏？

| 节拍判定 | 适用场景 | 怎么调 |
| --- | --- | --- |
| **自动**（默认） | 保留切分、鼓花和瞬态 | 波形上的橙色标记是起音。双击补点，右击标记删除。按 `Ctrl+M` 保存节拍图 |
| **同步** | 均匀律动或每小节响应一次 | `1/4` 每个四分音符触发一次，`1/2` 每两个四分音符，`1/1` 每四个四分音符。非 4/4 歌曲可以直接选「每小节」 |
| **音频** | 希望画面持续跟随强弱 | 优先读取鼓轨，无鼓轨时读取原曲。打开[响度响应曲线](docs/images/camera.png)调阈值、控制点和平滑度 |
| **触发** | 指定准确的响应时间和力度 | 在 [MIDI 触发编辑器](docs/images/trigger.png)导入 [Camera.mid](examples/Camera.mid) 或直接画音符。力度 64 约为满幅的一半 |

**切换模式**时，按 `Home`，点击「节拍判定」旁的菱形，再把播放头移到副歌，选另一种模式。播放到[关键帧](docs/images/keyframes.png)时立即切换。拖动波形上方缩略条的两端横向缩放，拖动中间平移。滚轮放大细节，`Ctrl` + 右键拖选放大区间。

## 背景镜头为什么会晃？哪些参数跟拍？

打开[场景参数 → 动效 → 镜头抖动](docs/images/shake.png)。把「镜头抖动」降到 0 可关掉横纵摇动，增大「抖动间隔」能放慢移动。前后缩放由「镜头推近」控制，背景素材自身的漂移需在对应图层调整。

「风格 → 节拍响应」控制镜头、闪光、色相、封面、标题、频谱、波形、网格、粒子和使用「重拍」的图层。图层可选择缩放、不透明度、旋转、水平位置、垂直位置、辉光、增益、宽度或高度。[查看各项响应和独立信号的区别](docs/windows.md#节拍响应具体控制什么)

| 棱镜 | 电弧 | 月蚀 |
| --- | --- | --- |
| ![棱镜](docs/images/prism.png) | ![电弧](docs/images/voltage.png) | ![月蚀](docs/images/eclipse.png) |
| 霓虹飞驰 | 雾谷来信 | 蓝色星冕 |
| ![霓虹飞驰](docs/images/drive.png) | ![雾谷来信](docs/images/valley.png) | ![蓝色星冕](docs/images/orbit.png) |

## 怎么换成自己的视频，给场景做渐变？

- **取景**。解锁背景层，在「外观」中选「导入图片或视频」。拖动调整构图，滚轮缩放。竖屏素材可以选[完整显示](docs/images/crop.png)，两侧用模糊画面填充。视频从歌首静音循环。
- **渐变**。打开「场景参数 → 风格 → 全局调色」，把亮度调到 40%，点击数值旁的[菱形](docs/images/keyframes.png)。把时间轴拖到第 2 秒，再调到 100%，从头播放就能看到渐亮。按 `Ctrl+S` 保存。

## 怎样从源码运行？

准备 Git 和 Python 3.10 以上版本，推荐 Python 3.12。

```sh
git clone https://github.com/Alexinprison/KrystallizeD-Audio.git
cd KrystallizeD-Audio
```

在 Windows 中运行 `scripts\run.bat`，在 Linux 或 macOS 中运行 `./scripts/run.sh`。脚本会在项目目录创建虚拟环境、安装依赖并从 GitHub Releases 下载缺少的节拍文件。已有虚拟环境时，也可以直接运行以下命令。

```sh
python -m pip install -r requirements.txt
python tools/fetch_models.py
python -m krystallized
```

### 怎样离线准备模型？

在联网设备上下载 [models-v1](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/models-v1) 的 `beat_this_small0.onnx` 和 `logmel.onnx`，按原名放入 `krystallized/models/`，运行 `python tools/fetch_models.py --check` 离线核对 [SHA-256](krystallized/models/README.md)。启动脚本会复用校验通过的文件。音频分析在本机完成。

## 仓库里有什么？

| 目录 | 内容 |
| --- | --- |
| [krystallized/](krystallized/) | 编辑器、音频分析、渲染与导出，以及程序使用的素材、字体和模型清单 |
| [examples/](examples/) | 触发 MIDI、画面模板、旧版节拍图和测试音频 |
| [docs/](docs/) | Windows 使用说明、开发文档和界面截图 |
| [scripts/](scripts/) | 从源码启动和执行自检的入口 |
| [tests/](tests/) | 音频、界面、模板、视频和打包回归测试 |
| [tools/](tools/) | 模型下载、Windows 构建、示例生成和节拍评测工具 |

运行 `python scripts/verify.py` 执行完整自检，需要图形桌面和 Tk。生成的成片、构建文件和本地验收记录不随源码提交。

## 许可

项目代码采用 [MIT 许可](LICENSE)。随附的[字体](krystallized/fonts/README.md)、[音频模型](krystallized/models/README.md)及[发行版第三方依赖](docs/development.md#构建-windows-便携目录)各自保留相应许可。示例音乐、独立鼓轨和封面不包含在代码许可内。

### 旧版附带的鼓组分离模型可以转发吗？

本项目的 MIT 许可不涵盖旧版附带的 HTDemucs FT 鼓组分离权重。由于[上游对权重许可的说明](https://github.com/adefossez/demucs#license)未明确授予再分发权，我们已撤下相关下载附件。自 4.3.2 起，发行包不再包含这份权重，程序也不会自动下载它。

部分旧链接仍可能访问 Git LFS 中的历史副本。请勿在未获得授权的情况下转发该权重或包含它的旧版压缩包。分享软件时，请使用[最新发布页](https://github.com/Alexinprison/KrystallizeD-Audio/releases/latest)。

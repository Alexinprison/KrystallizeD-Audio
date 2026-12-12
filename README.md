# KrystallizeD Audio

一款在本地运行的音乐可视化编辑器。导入歌曲后，可以让频谱、封面、文字和光效随音乐变化，再把画面和原曲一起导出为 MP4。

[**下载 Windows x64 便携版 4.3.2**](https://github.com/Alexinprison/KrystallizeD-Audio/releases/download/v4.3.2/KrystallizeD-Audio-4.3.2-Windows-x64.zip) · [Windows 使用说明](docs/windows.md) · [示例快速上手](examples/README.md) · [命令行与构建](docs/development.md)

![KrystallizeD Audio 4.3 工作区](docs/images/studio4.png)

## Windows 上怎么下载和启动？

1. 在 [v4.3.2 发布页](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/v4.3.2) 下载 `KrystallizeD-Audio-4.3.2-Windows-x64.zip`。GitHub 自动生成的 `Source code` 仅供开发使用。
2. 右键选择「全部解压」，打开 `KrystallizeD Audio 4.3.2` 文件夹，双击 `KrystallizeD Audio.exe`。
3. 移动或分享时，请保留旁边的 `app`、`runtime` 和 `examples` 文件夹。包内已有节拍检测所需的两个文件，可离线运行，无需安装 Python 或运行 BAT。

**从旧版升级时，请解压到新文件夹，避免带入旧文件。** 4.3.2 保留离线节拍检测，鼓轨默认使用快速分离。由于鼓组分离权重的再分发授权尚未确认，已撤下 4.3.1 的 Windows 包和独立的鼓组模型附件。旧源码用户请先更新到 4.3.2 或更高版本。

## 第一次打开可以试什么？

- **调画面**。启动后会载入《ToiletCard》和配套的独立鼓轨，从「模板库」选择棱镜、电弧或月蚀。选中图层，在「变换」里调整位置和尺寸，在「音乐」里调整运动幅度。
- **搭模板**。点「编辑模板」增删图层、调整顺序或替换样式。11 类组件共有 102 个预设，支持自定义参数和关键帧。
- **对拍**。导入歌曲时可选择预分析。按 `Ctrl+B` 手填 BPM 或添加分段变速点。按 `Ctrl+M` 分离、导入或手绘鼓轨。
- **导出**。按 `Ctrl+E`，先用 720p30 试导一段，满意后选择 1080p60。鼓轨用于驱动画面，导出音轨沿用原曲。

| 棱镜 | 电弧 | 月蚀 |
| --- | --- | --- |
| ![棱镜](docs/images/prism.png) | ![电弧](docs/images/voltage.png) | ![月蚀](docs/images/eclipse.png) |

## 分离鼓轨还要下载模型吗？

**快速分离无需额外下载。** 导入歌曲时选「预分析并分离鼓组」，或按 `Ctrl+M` 选「快速分离鼓组」。如果人声或旋律也带动了画面，可以改用「导入已有鼓轨」或「手绘鼓组」。

需要精细分离时，按 `Ctrl+M` 选「精细分离鼓组 · 自备模型…」，选择自己有权使用且来源可信的兼容 ONNX 文件。程序不会自动下载鼓组权重。文件要求和命令行用法见[开发说明](docs/development.md#怎样使用自备鼓组模型)。

## 镜头怎么跟鼓点或 MIDI 推进？

按 `Ctrl+M`，打开「镜头推进曲线」。两种模式都可以调峰值、Attack（起势）、Sustain（保持时间）和 Decay（回落），并随模板保存。

- [Audio · 鼓轨](docs/images/camera.png) 是默认模式。镜头跟随鼓声强弱，提升阈值可以滤掉轻微的踩镲。
- [Trigger · MIDI](docs/images/trigger.png) 按 MIDI 音符的起始时间推进。点「选择 MIDI…」，载入 [Camera.mid](examples/Camera.mid)，点「应用」后按 `Home` 和空格试听。示例选取了 40 个落点，无需额外分离鼓组。

默认原曲文件为 [Untitled.mp3](krystallized/assets/Untitled.mp3)，编辑器按文件标签显示 Mameyudoufu 的《ToiletCard》。[drum.mp3](krystallized/assets/drum.mp3) 随启动自动对齐。导出视频保留原曲，MIDI 只控制镜头。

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

在联网设备上下载 [models-v1](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/models-v1) 的 `beat_this_small0.onnx` 和 `logmel.onnx`，按原名放入 `krystallized/models/`，运行 `python tools/fetch_models.py --check` 离线核对 [SHA-256](krystallized/models/README.md)。启动脚本会复用校验通过的文件。音频分析和鼓组分离均在本机完成。

## 仓库里有什么？

| 目录 | 内容 |
| --- | --- |
| [krystallized/](krystallized/) | 编辑器、音频分析、渲染与导出，以及程序使用的素材、字体和模型清单 |
| [examples/](examples/) | 镜头 MIDI、画面模板、手绘节拍图和测试音频 |
| [docs/](docs/) | Windows 使用说明、开发文档和界面截图 |
| [scripts/](scripts/) | 从源码启动和执行自检的入口 |
| [tests/](tests/) | 音频、界面、模板、视频和打包回归测试 |
| [tools/](tools/) | 模型下载、Windows 构建、示例生成和节拍评测工具 |

运行 `python scripts/verify.py` 执行完整自检，需要图形桌面和 Tk。生成的成片、构建文件和本地验收记录不随源码提交。

## 许可

项目代码采用 [MIT 许可](LICENSE)。随附的[字体](krystallized/fonts/README.md)、[音频模型](krystallized/models/README.md)及[发行版第三方依赖](docs/development.md#构建-windows-便携目录)各自保留相应许可。示例音乐、独立鼓轨和封面不包含在代码许可内。

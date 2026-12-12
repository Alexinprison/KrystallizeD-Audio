# KrystallizeD Audio

一款在本地运行的音乐可视化编辑器。导入歌曲后，可以让频谱、封面、文字和光效随音乐变化，再把画面和原曲一起导出为 MP4。

[**下载 Windows x64 便携版 4.4.0**](https://github.com/Alexinprison/KrystallizeD-Audio/releases/download/v4.4.0/KrystallizeD-Audio-4.4.0-Windows-x64.zip) · [Windows 使用说明](docs/windows.md) · [示例快速上手](examples/README.md) · [命令行与构建](docs/development.md)

| 霓虹飞驰 | 雾谷来信 | 蓝色星冕 |
| --- | --- | --- |
| ![霓虹飞驰](docs/images/drive.png) | ![雾谷来信](docs/images/valley.png) | ![蓝色星冕](docs/images/orbit.png) |

**4.4 新增**下拍和起音检测、实时鼓轨电平表、连续缩放曲线、图片与视频取景、场景关键帧和 BPM 翻页。上面三套画面都可以在「模板库」中打开，逐层修改。

## Windows 上怎么下载和启动？

1. 在 [v4.4.0 发布页](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/v4.4.0) 下载 `KrystallizeD-Audio-4.4.0-Windows-x64.zip`。GitHub 自动生成的 `Source code` 仅供开发使用。
2. 右键选择「全部解压」，打开 `KrystallizeD Audio 4.4` 文件夹，双击 `KrystallizeD Audio.exe`。
3. 移动或分享时，请保留旁边的 `app`、`runtime` 和 `examples` 文件夹。包内已有节拍检测所需的两个文件，可离线运行，无需安装 Python 或运行 BAT。

**升级时请解压到新文件夹。** 便携版只附带 Beat This! 节拍检测文件。鼓轨默认使用快速分离，未附带或自动下载鼓组分离权重。旧版用户请勿把原来的模型目录复制到新版本。

## 第一次打开可以试什么？

1. 启动后会载入 Mameyudoufu 的《ToiletCard》和配套鼓轨。按空格试听，点「模板库 → 霓虹飞驰」，看右下角的速度和画面随音乐变化。
2. 想换歌，按 `Ctrl+O` 导入并选择是否预分析。按 `Ctrl+B` 可手填 BPM、每小节拍数和变速点。变速时，预览区的 BPM 和画面上的「节拍读数」像计分板一样翻页。
3. 点「编辑模板」，从 11 类组件、115 个预设中选图层，设置位置、样式、音乐响应和关键帧。按 `Ctrl+S` 保存模板。
4. 按 `Ctrl+E`，选择「当前布局」，先用 720p30 试导一段，满意后选择 1080p60。视频里的声音来自原曲。

| 棱镜 | 电弧 | 月蚀 |
| --- | --- | --- |
| ![棱镜](docs/images/prism.png) | ![电弧](docs/images/voltage.png) | ![月蚀](docs/images/eclipse.png) |

## 分离鼓轨还要下载模型吗？

**快速分离无需额外下载。** 导入歌曲时选「预分析并分离鼓组」，或按 `Ctrl+M` 选「快速分离鼓组」。如果人声或旋律也带动了画面，可以改用「导入已有鼓轨」或「手绘鼓组」。

需要精细分离时，按 `Ctrl+M` 选「精细分离鼓组 · 自备模型…」，选择自己有权使用且来源可信的兼容 ONNX 文件。程序不会自动下载鼓组权重。文件要求和命令行用法见[开发说明](docs/development.md#怎样使用自备鼓组模型)。

## 怎样让画面跟准节奏？

打开「场景参数 → 风格 → 节拍判定」。默认「下拍 + 起音」突出小节第一拍和声音刚响起的瞬间。持续的人声或旋律干扰画面时，先试「仅下拍」。想保留切分和加花，试「仅起音」。需要均匀律动时选「每拍」。用「节拍响应」调强弱。

按 `Ctrl+M` 打开「镜头推进曲线」。镜头和图层可以分别选择跟随的信号。

| 想要的效果 | 怎么设置 |
| --- | --- |
| 鼓声越响，镜头越近 | 选 [Audio · 电平](docs/images/camera.png)。试听鼓轨，按 dBFS 表画曲线。缩放连续跟随曲线输出，「平滑度」从 50 ms 起试 |
| 每小节只推近一次 | 选[下拍](docs/images/downbeat.png)。想响应每个清晰的声音起点，改用「起音」 |
| 指定 40 个落点 | 选 [MIDI](docs/images/trigger.png)，点「选择 MIDI…」，载入 [Camera.mid](examples/Camera.mid)，应用后按 `Home` 和空格 |
| 只让封面跟随鼓轨大小变化 | 导入独立鼓轨，选中封面，在「音乐」中选「独立鼓组」和「缩放」。其他图层可继续跟随原曲 |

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

### 旧版附带的鼓组分离模型可以转发吗？

本项目的 MIT 许可不涵盖旧版附带的 HTDemucs FT 鼓组分离权重。由于[上游对权重许可的说明](https://github.com/adefossez/demucs#license)未明确授予再分发权，我们已撤下相关下载附件。自 4.3.2 起，发行包不再包含这份权重，程序也不会自动下载它。

部分旧链接仍可能访问 Git LFS 中的历史副本。请勿在未获得授权的情况下转发该权重或包含它的旧版压缩包。分享软件时，请使用[最新发布页](https://github.com/Alexinprison/KrystallizeD-Audio/releases/latest)。

# KrystallizeD Audio × KrysForge

一款在本地运行的音频可视化编辑器。导入歌曲后，可以让频谱、封面、文字和光效随音乐变化，再把画面和原曲一起导出为 MP4。

本仓库是在上游 **KrystallizeD Audio 5.0.0** 基础上制作的整合版，加入了模板工坊、主编辑器内嵌模板库、ZIP 模板包、素材裁切、颜色编辑和本地字体。原始编辑器与渲染内核仍然是 KrystallizeD Audio。

- 上游项目：[Alexinprison/KrystallizeD-Audio](https://github.com/Alexinprison/KrystallizeD-Audio)
- 原始 README：[README.upstream.md](README.upstream.md)
- 整合说明：[INTEGRATION.md](INTEGRATION.md)
- 模板工坊说明：[KRYSFORGE.md](KRYSFORGE.md)

![整合版编辑器](docs/integrated-ui.png)

## 新增功能

### 模板库与内嵌工坊

- 顶栏“模板库”不再弹出菜单，而是在主窗口中央打开模板库页。
- 内置模板、景观主题、原生主题和“我的模板”点击即载入。
- “新建空白模板”会在主窗口内直接打开 **KrysForge 模板工坊**，不再新开独立顶层窗口。
- 工坊内的“安装到模板库”可以把当前模板保存到 KrystallizeD 模板目录。
- 返回编辑器时工坊进程保留，再次进入可以继续当前状态。

![模板库](docs/template-library.png)

![内嵌模板工坊](docs/workshop-embedded.png)

### ZIP 模板包

- 在主编辑器或工坊中导入 `.zip` / `.krystpack.zip`。
- 支持 `manifest.json`、`template.json`、`preview.png` 和 `assets/`。
- 兼容没有 manifest 的普通 ZIP。
- 安装后出现在模板库页的“我的模板”中。

### 素材裁切

- **背景**：场景背景、背景图层、图片图层都支持拖动、滚轮缩放、铺满裁剪/完整显示。
- **封面**：选择封面后进入 1:1 裁切窗口，拖动、缩放、三分线、双击居中，输出 1024×1024 封面。
- 背景取景是非破坏式的：只保存适配方式、焦点和缩放参数。
- 封面裁切不覆盖原图，可以用 `Ctrl+Z` 恢复原封面。

![背景裁切](docs/background-crop.png)

![封面裁切](docs/cover-crop.png)

### 颜色编辑

颜色与字体对话框提供三个独立目标：

| 目标 | 作用范围 |
| --- | --- |
| 封面 | 封面图层、主题封面、封面背景 |
| 背景 | 背景图片、视频，以及“封面作为背景” |
| 画面 / 动效 | 最终画面，影响所有图层 |

每个目标都支持：

- 红/绿/蓝通道比例 **0–200%**，可一键仅红/仅绿/仅蓝；
- 亮度、对比度、饱和度 **0–200%**；
- 色相偏移 **-180°～+180°**；
- 右侧数字框可点击手动输入，按回车或移出焦点生效；
- 每项右侧“默认”按钮单独恢复当前项；
- 实时预览、恢复当前目标全部默认值。

调色以参数形式保存，不覆盖原图片/视频。没有使用扩展参数的模板会自动省略这些字段，保持与上游 5.0 的 JSON 外观兼容。

![颜色与本地字体](docs/color-font.png)

### 本地字体

- 曲名、曲师/艺术家可以分别选择电脑上的 `.ttf`、`.otf`、`.ttc` 字体文件。
- 自动扫描系统字体，支持搜索和预览，也可以手动浏览字体文件。
- 字体路径随模板保存；文件不存在时自动回退主题字体。
- 同时接入自由图层排版和原生主题标题。

![字体设置](docs/font-settings.png)

![字体选择](docs/font-picker.png)

## 快速开始（Windows）

要求 Python 3.10+，推荐 3.12/3.13。模板工坊需要带 Tkinter 的 Python（python.org 安装器默认包含）。

```bat
git clone https://github.com/RtTriangleQwQ/KrystallizeD-Audio.git
cd KrystallizeD-Audio
run_integrated.bat
```

`run_integrated.bat` 会调用原版启动脚本，首次运行时创建 `.venv` 并安装 `requirements.txt`。

也可以手动启动：

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m krystallized
```

其他入口：

| 入口 | 用途 |
| --- | --- |
| `run_integrated.bat` | 整合版主编辑器（推荐） |
| `scripts\run.bat` | 原版启动方式 |
| `run_studio.bat` | 独立调试模板工坊（正常使用请从主编辑器“模板库”进入） |
| `run_importer.bat` | 只打开 ZIP 模板包导入器 |

## 使用流程

1. 启动后载入示例歌曲，或按 `Ctrl+O` 导入自己的音频。
2. 点顶栏“模板库”，选择内置模板或打开“我的模板”。
3. 点“新建空白模板”进入内嵌工坊，添加图层、调整参数、保存或安装到模板库。
4. 回到编辑器，在“场景参数”中调整封面、背景、颜色和字体。
5. 按空格试听，点“导出视频”输出 MP4。

常用快捷键：

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+O` | 导入音频 |
| `Ctrl+S` | 保存模板 |
| `Ctrl+Z` / `Ctrl+Y` | 撤销 / 重做 |
| `Ctrl+Shift+T` | 打开内嵌模板工坊 |
| `Ctrl+Shift+I` | 导入 ZIP 模板包 |
| `Ctrl+Shift+B` | 裁切背景 |
| `Ctrl+Shift+C` | 裁切 / 更换封面 |
| `Ctrl+Shift+K` | 颜色与本地字体 |

## 目录结构

```text
krystallized/         原编辑器、布局、渲染、音频分析与界面
krysforge/            KrysForge 模板工坊、ZIP 打包/安装、内嵌支持
krys_integration/     内嵌模板库、工坊页、裁切、颜色/字体整合代码
samples/              示例模板包
examples/             原版示例模板与工程
docs/                 截图、Windows/开发说明、上游 README
scripts/              原版启动与验证脚本
tests/                原版测试
tools/                原版构建、模型下载等工具，以及整合版校验脚本
```

## 模板兼容性

- 基础模板字段与上游 KrystallizeD Audio 5.0 相同，可以直接读取上游模板。
- 调色字段 `cover_grade`、`background_grade`、`motion_grade` 和字体字段
  `title_font`、`artist_font` 是整合版扩展；使用了这些字段的模板需要本整合版读取。
- 未使用扩展功能时，保存的模板不会写入扩展字段。
- 原始 `KrystallizeD-Audio-5.0.0` 源码目录在制作过程中保持未修改。

## 可选：校验原始源码

仓库不包含原始 5.0.0 目录。若本地保留原版，可以执行：

```bat
python tools\verify_original.py --original ..\KrystallizeD-Audio-5.0.0
```

或设置环境变量 `KRYS_ORIGINAL`。该工具只用于确认原始源码没有被整合版改动。

## 开发

```bat
python -m pip install -r requirements.txt
python -m compileall krystallized krysforge krys_integration
python -m unittest discover -s tests
```

更完整的环境、CLI 和构建说明见 [docs/development.md](docs/development.md) 与
[docs/windows.md](docs/windows.md)。

## 许可

本仓库沿用上游 KrystallizeD Audio 的 MIT 代码许可及第三方素材、字体的许可。
`krysforge/` 和 `krys_integration/` 是新增代码，采用 MIT。
示例模板包素材由程序绘制，不含第三方图片。

上游版权与历史说明见 [LICENSE](LICENSE)、[README.upstream.md](README.upstream.md)。





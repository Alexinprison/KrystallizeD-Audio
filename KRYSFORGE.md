# KrysForge 模板工坊

面向 **KrystallizeD Audio** 的模板制作与 ZIP 分发工具。它把原版编辑器的数据模型、
组件预设和渲染内核当作库来用，因此做出来的模板可以直接被 KrystallizeD Audio 读取，
预览画面也与原版一致。

> 整合版：`krysforge/` 与 `krystallized/` 同级，程序会自动识别当前目录；
> 正常入口是主编辑器内的“模板库 → 新建空白模板”，工坊会内嵌在主窗口中。
> `run_studio.bat` / `python -m krysforge` 仅用于独立调试。独立的原版目录未被修改。
> 独立工程说明见 `../KrysTemplateForge/README.md`。

![主界面](docs/krysforge-main.png)

## 入口

| 入口 | 用途 |
| --- | --- |
| **整合版编辑器** `run_integrated.bat` | 原版编辑器；模板库和内嵌工坊都在主窗口内 |
| **模板工坊** `run_studio.bat` / `python -m krysforge` | 独立调试；正常使用请从主编辑器“模板库 → 新建空白模板”进入 |
| **ZIP 导入器** `run_importer.bat` / `python -m krysforge importer` | 只安装 ZIP 模板包，不打开完整工坊 |

安装后的模板会出现在 KrystallizeD Audio 的：

```
%APPDATA%\KrystallizeD Audio\templates
```

打开整合版编辑器，点顶栏“模板库”，在“我的模板”中选择即可。

## 快速开始

### 1. 准备依赖

需要 Python 3.10+（推荐 3.12/3.13）。在联网环境安装：

```bat
python -m pip install -r requirements.txt
```

`run_studio.bat` 会先检查 OpenCV/Tkinter，缺失时自动尝试安装。也可以离线部署：把
`opencv-python-headless` 的 wheel 解压到本目录的 `vendor/` 下，启动时会自动加入
`sys.path`。

### 2. 启动模板工坊

```bat
run_studio.bat
```

或：

```bat
python -m krysforge
```

首次启动会自动找到旁边的 `KrystallizeD-Audio-5.0.0` 源码目录。若目录被移动，
在“设置”里指定，或设置环境变量 `KRYSTALLIZED_SRC`。

### 3. 安装示例模板

“文件 → 导入 ZIP 模板包”，选择 `samples/霓虹脉冲.krystpack.zip`。
勾选“安装到 KrystallizeD Audio”后，打开原版编辑器即可在“我的模板”中找到它。

## 功能

### 模板工坊

- **模板起点**：6 个内置主题（棱镜、电弧、月蚀、糖心、赤夜、经典）+ 星轨合奏 + 空白画布。
- **图层**：11 类组件、80+ 预设；显示/隐藏、锁定、上移/下移、复制、删除、重命名。
- **画布**：原版内核实时预览；拖动移动、八向手柄缩放、Shift 保持比例、
  居中吸附、Ctrl+滚轮缩放、安全区参考线。
- **图层参数**：变换、样式、混合模式、双色、字体/对齐、数量/粗细/平滑/辉光/增益、
  图片/视频素材适配与取景、驱动信号/作用参数/响应幅度。
- **关键帧**：把播放头移到目标时间，一键记录/更新；时间轴显示菱形关键帧，可跳转、删除、清空。
- **场景参数**：主题、频谱模式、调色板、节拍响应、强度、节拍判定、镜头/光效/调色/
  文字/时间参数、背景图或视频、演示曲目信息、BPM 与演示时长。
- **撤销/重做**：80 步快照；拖拽、滑块、输入框都支持。
- **保存/读取**：读取版本 1–4 模板；保存为版本 4；素材以相对路径写入。
- **预览导出**：1920×1080 PNG 快照。
- **ZIP 导入/导出**：校验、预览、安装；可覆盖或自动改名；支持没有 manifest 的普通 ZIP。

### ZIP 导入器

独立的轻量窗口：选择 ZIP → 检查模板信息与预览 → 安装到模板目录。
适合只想安装模板、不想打开完整工坊的场景。

### 原版菜单扩展

`python -m krysforge bridge` 启动原版编辑器，并在内存中包装
`TemplateCommands.template_menu`，在菜单弹出后追加“从 ZIP 模板包导入…”。
**不修改原项目文件**。需要 PySide6（原版本身也依赖它）。

## ZIP 模板包格式

```
manifest.json          元数据（名称、作者、说明、标签、预览、demo 信息）
template.json          KrystallizeD Audio 版本 4 模板
preview.png            预览图（可选）
assets/...             图片/视频素材
```

最小可用包只需要 `template.json` 和它引用的素材；没有 `manifest.json` 时按普通 ZIP 导入，
用模板文件名作为模板名。完整规范见 [docs/ZIP模板包格式.md](docs/ZIP模板包格式.md)。

安全措施：

- 拒绝 `..`、绝对路径、盘符路径、符号链接、加密 ZIP、重复条目；
- 限制单文件 64 MB、总解压 256 MB、条目数 400、ZIP 128 MB；
- 只允许图片/视频素材扩展名；
- 模板中的素材必须位于压缩包内；
- 安装时先校验，失败会清理本次生成的临时文件。

## 命令行

```bat
python -m krysforge doctor                         :: 检查环境
python -m krysforge studio [模板.json]             :: 打开工坊
python -m krysforge importer                       :: 独立 ZIP 导入器
python -m krysforge import 包.zip [--replace]      :: 安装 ZIP
python -m krysforge inspect 包.zip [--json]        :: 查看包信息
python -m krysforge export 模板.json 输出.zip      :: 导出 ZIP
python -m krysforge install 模板.json              :: 安装单个 JSON
python -m krysforge list [--json]                  :: 列出模板
python -m krysforge uninstall 模板名               :: 卸载
python -m krysforge preview 模板.json 预览.png     :: 渲染 PNG
python -m krysforge samples                        :: 重新生成示例包
python -m krysforge bridge [模板.json]             :: 启动原版并加 ZIP 菜单
```

`import --workspace` 会安装到 `%APPDATA%\KrysForge\workspace`，用于只在工坊里查看。

## 快捷键

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+N` / `Ctrl+O` / `Ctrl+S` / `Ctrl+Shift+S` | 新建 / 打开 / 保存 / 另存为 |
| `Ctrl+Z` / `Ctrl+Y` | 撤销 / 重做 |
| `Ctrl+D` / `Delete` | 复制图层 / 删除图层 |
| `Ctrl+L` | 添加图层 |
| `Ctrl+I` / `Ctrl+E` | 导入 ZIP / 导出 ZIP |
| `Space` | 播放 / 暂停 |
| `Esc` | 取消选择 |
| `F5` | 刷新预览 |
| 方向键 | 微调位置（Shift 更细） |
| `Ctrl+滚轮` | 画布缩放 |

## 目录结构

```
KrysTemplateForge/
├─ krysforge/                 主程序包
│  ├─ compat.py               加载原项目数据模型/渲染内核
│  ├─ demo_audio.py           合成节拍分析（预览驱动）
│  ├─ renderer.py             原版 Renderer 会话
│  ├─ model.py                模板文档、撤销、关键帧
│  ├─ pack.py                 ZIP 包读写/校验/安装
│  ├─ samples.py              示例包生成
│  ├─ importer.py             独立 ZIP 导入器
│  ├─ bridge.py               原版菜单扩展（可选）
│  ├─ ui/                     Tkinter 界面
│  └─ assets/thumbs/          内置主题缩略图
├─ krystallized/              原版编辑器（仅少量整合修改）
├─ krys_integration/          整合代码：工坊菜单、ZIP 入口、封面裁切
├─ krysforge/                 模板工坊与 ZIP 工具包
├─ samples/                   示例模板包
├─ docs/                      原版文档与整合版截图
├─ requirements.txt
├─ run_integrated.bat
├─ run_studio.bat
└─ run_importer.bat
```

## 测试

```bat
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

覆盖：原版数据模型往返、ZIP 导出/安装/扫描/卸载、路径穿越与重复条目拦截、
普通 ZIP 兼容、合成节拍、预览渲染、示例模板加载。

校验原项目未被修改：

```bat
python tools/verify_original.py
```

说明见 [INTEGRATION.md](INTEGRATION.md)。

## 设计说明

- **数据模型**：直接使用 `krystallized.layout / composition / effects / catalog`，
  不复制、不改写，保证字段、范围和序列化与 5.0 完全一致。
- **渲染**：用 `krystallized.render.Renderer` + 合成节拍 `Analysis`，
  预览与导出的 PNG 走同一条渲染路径。
- **原生主题**：读取版本 1–3 模板时调用 `catalog.separate()` 转为可编辑自由图层；
  也可在“图层 → 转为自由图层”中手动转换，保留位置与大小。
- **性能**：预览固定 960×540、约 15 fps；参数变化 30–45 ms 防抖；
  场景参数滑块的 BPM/时长重建有 260 ms 防抖。
- **兼容性**：视频素材需要 FFmpeg（与原版要求一致）；极复杂的原生主题仍由主题内核绘制，
  部分主题专属样式不受单个图层参数影响。

## 已知限制

- 预览使用 120 BPM 的合成节拍，不是实际歌曲；在 KrystallizeD 中会跟随真实音频。
- 触发（MIDI）模式需要模板自带 `midi_events`；工坊未提供 MIDI 编辑器。
- 场景级关键帧（`fx.scene_keys`）会原样保留，但不能在工坊中新建。
- 视频预览取对应时间的一帧，需要系统安装 FFmpeg。
- 原版菜单扩展需要 PySide6，并且需要原版编辑器本身可运行。

## 许可与声明

- 本工具的新代码独立存放，不修改 `KrystallizeD-Audio-5.0.0` 中的任何文件。
- 原项目及其字体、音频模型、示例素材遵循各自许可（原项目代码为 MIT）。
- 示例包中的图片由本工具用 Pillow 绘制，不含第三方素材。


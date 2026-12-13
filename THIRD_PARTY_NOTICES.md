# Third-Party Notices / 第三方组件说明

KrystallizeD Audio × KrysForge 2.8.80 的 Windows 便携包包含以下运行时和第三方组件。
完整许可证文本位于便携包的 `runtime/`、`app/krystallized/fonts/` 和
`app/krystallized/models/` 目录中；本文件仅用于汇总。

| 组件 | 版本 | 许可 / 说明 |
| --- | --- | --- |
| KrystallizeD Audio | 5.0.0 基础 | MIT，见根目录 `LICENSE` |
| KrysForge / 整合代码 | 2.8.80 | MIT，见根目录 `LICENSE` |
| CPython | 3.12.13 | Python Software Foundation License，见 `runtime/LICENSE.txt` |
| PySide6 / Qt for Python | 6.11.3 | LGPLv3，见 `runtime/Qt-LGPL-3.txt` |
| Qt 6 运行时 | 6.11.3 | LGPLv3，动态链接；见上述许可证 |
| FFmpeg（imageio-ffmpeg 提供） | 由 imageio-ffmpeg 8.0.2 捆绑 | GPLv3，见 `runtime/FFmpeg-GPL-3.txt` |
| OpenCV | 4.14.0 | Apache License 2.0；许可证位于 `runtime/Lib/site-packages/*.dist-info/` |
| NumPy | 2.5.5 | BSD-3-Clause；许可证位于对应 `*.dist-info/` |
| Pillow | 12.3.0 | HPND；许可证位于对应 `*.dist-info/` |
| ONNX Runtime | 1.32.0 | MIT；许可证和 ThirdPartyNotices 位于 `runtime/Lib/site-packages/onnxruntime/` |
| sounddevice / PortAudio | 0.5.6 | MIT / PortAudio 许可；见对应 `*.dist-info/` |
| Tcl/Tk | 8.6 | BSD 风格许可，随私有 Python 运行时提供 |
| Beat This! 节拍模型 | models-v1 | 见 `app/krystallized/models/beat-this-LICENSE.txt` |
| 内置字体 | 见 `app/krystallized/fonts/` | 各字体 OFL 文本随字体目录提供 |

## FFmpeg / GPL 说明

便携包内的 FFmpeg 可执行文件由 `imageio-ffmpeg` 提供，按 GPLv3 分发。
其许可证文本位于 `runtime/FFmpeg-GPL-3.txt`。分发该二进制时，请同时遵守 GPLv3
关于对应源代码提供的义务；`imageio-ffmpeg` 项目页面和 FFmpeg 官方下载页面提供了
对应版本的源码获取方式。

## Qt / LGPL 说明

PySide6/Qt 以动态链接方式随程序提供，许可证文本位于 `runtime/Qt-LGPL-3.txt`。
用户可以替换运行时中的 Qt 动态库；本程序未修改 Qt 本身。

## 其他

- 示例模板包中的图片由程序绘制，不包含第三方图片。
- 项目根目录 `LICENSE` 为 MIT 文本，适用于 KrystallizeD Audio 原有代码以及
  `krysforge/`、`krys_integration/` 新增代码；第三方组件仍适用各自许可证。
- 如果重新分发本便携包，请保留本文件、`LICENSE` 及上述许可证文本。

版本：2.8.80

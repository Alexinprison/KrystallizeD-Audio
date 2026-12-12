# KrystallizeD Audio 项目维护

- 每次更新时同步修订 `README.md`。延续 3.0 使用说明的问答和操作步骤，用 Markdown 交付。核对版本、菜单、快捷键和示例。Windows 使用说明位于 `<!-- end-windows-guide -->` 之前。
- 使用当前项目根目录集中保存相关文件。临时工作放在 `build/`，发布目录放在 `dist/`，有用的验收记录放在 `verification/<版本>/`。结束后清理本次构建的临时文件和重复包。避免在 home 顶层另放压缩包、安装包、日志或示例。
- Windows 采用便携文件夹。使用 `python tools/build_windows.py` 生成原生启动器、Python 项目、离线模型、运行库、样例和 Markdown。用户双击目录中的 `KrystallizeD Audio.exe` 即可启动，无需手动运行 BAT。仅修订说明时，用 `python tools/build_windows.py --readme-only <发布目录>` 刷新。
- Windows 副本统一放在下载目录的 `KrystallizeD Audio/<版本>/` 下。保留旧版以便回退，不在下载目录顶层散放文件。默认直接交付文件夹，不额外创建 ZIP 或超大的单文件 EXE。

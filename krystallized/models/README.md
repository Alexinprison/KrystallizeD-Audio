# 离线节拍检测与模型许可

Windows 便携版包含下表中的两个文件。音频分析在本机完成，无需上传音频。特征提取使用固定的对数梅尔滤波器，节拍与小节首拍识别使用 Beat This! 的 small0 模型。

| 文件 | SHA-256 |
| --- | --- |
| beat_this_small0.onnx | 53fda6e96afae7f44d898fa5f020272eda967a92839306bf7a3d0898fb8a0d9a |
| logmel.onnx | f5afa499f5a42b05ea89a214561170cd4b76f92d67d3227f7c9833e8d79bbb43 |

[Beat This! 官方说明](https://github.com/CPJKU/beat_this#license)将代码和已发布的模型权重列入 MIT 许可，并提醒使用者按具体用途评估训练数据的版权限制。这里使用 [ONNX 转换版](https://huggingface.co/nilsbc/beat-this-onnx)，随附[版权声明和许可原文](beat-this-LICENSE.txt)。

## 怎样准备源码所需的文件？

在仓库根目录运行 `python tools/fetch_models.py`，从 [models-v1](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/models-v1) 下载缺失或损坏的节拍文件。也可手动将上表中的文件放到本目录，运行 `python tools/fetch_models.py --check` 离线核对文件大小和 SHA-256。

## 鼓轨分离需要另外下载模型吗？

快速分离在本机使用谐波与打击乐分离算法，无需鼓组模型。也可以导入已有鼓轨或手绘鼓点。

精细模式仅在用户指定兼容的本地 ONNX 文件时使用。请确保来源可信且有权使用。由于 [Demucs 作者对权重许可的说明](https://github.com/adefossez/demucs#license)未明确授予该权重的再分发许可，项目不提供或自动下载鼓组分离权重。请将自备文件单独存放在项目和发布目录以外。

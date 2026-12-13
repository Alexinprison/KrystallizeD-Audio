# 离线节拍检测与模型许可

Windows 便携版包含下表中的两个文件。音频分析在本机完成，无需上传音频。特征提取使用固定的对数梅尔滤波器，节拍与小节首拍识别使用 Beat This! 的 small0 模型。

| 文件 | SHA-256 |
| --- | --- |
| beat_this_small0.onnx | 53fda6e96afae7f44d898fa5f020272eda967a92839306bf7a3d0898fb8a0d9a |
| logmel.onnx | f5afa499f5a42b05ea89a214561170cd4b76f92d67d3227f7c9833e8d79bbb43 |

[Beat This! 官方说明](https://github.com/CPJKU/beat_this#license)将代码和已发布的模型权重列入 MIT 许可，并提醒使用者按具体用途评估训练数据的版权限制。这里使用 [ONNX 转换版](https://huggingface.co/nilsbc/beat-this-onnx)，随附[版权声明和许可原文](beat-this-LICENSE.txt)。

## 怎样准备源码所需的文件？

在仓库根目录运行 `python tools/fetch_models.py`，从 [models-v1](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/models-v1) 下载缺失或损坏的节拍文件。也可手动将上表中的文件放到本目录，运行 `python tools/fetch_models.py --check` 离线核对文件大小和 SHA-256。

## 5.0 需要鼓轨模型吗？

不需要。鼓轨通过「鼓轨 → 导入已有鼓轨…」载入，节拍检测文件只用于原曲节奏分析。5.0 已移除分离功能。旧版鼓轨分离权重的再分发许可未得到确认，请勿将它复制到新版本或公开分享。

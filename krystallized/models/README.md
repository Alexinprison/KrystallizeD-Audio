# 离线模型与来源

三个模型通过 ONNX Runtime 在 CPU 上运行。Windows 便携版已内置权重，不会上传音乐或在导入音频时下载文件。

从源码运行时，在仓库根目录执行 `python tools/fetch_models.py`，从 [models-v1](https://github.com/Alexinprison/KrystallizeD-Audio/releases/tag/models-v1) 下载缺失或损坏的文件。也可手动将下表中的文件放到本目录，用 `python tools/fetch_models.py --check` 离线验证文件大小和 SHA-256。

- 节拍与小节首拍使用 [Beat This!](https://github.com/CPJKU/beat_this) 的 [ONNX 转换版](https://huggingface.co/nilsbc/beat-this-onnx)，包括对数梅尔特征和小型单模型。见 [许可文本](beat-this-LICENSE.txt)。
- 精细鼓轨使用 [Demucs](https://github.com/facebookresearch/demucs) 的 [HTDemucs FT drums ONNX](https://huggingface.co/StemSplitio/htdemucs-ft-drums-onnx)，使用半精度权重。见 [许可文本](demucs-LICENSE.txt)。快速分离走谐波与打击乐分离算法。

| 文件 | SHA-256 |
| --- | --- |
| beat_this_small0.onnx | 53fda6e96afae7f44d898fa5f020272eda967a92839306bf7a3d0898fb8a0d9a |
| logmel.onnx | f5afa499f5a42b05ea89a214561170cd4b76f92d67d3227f7c9833e8d79bbb43 |
| htdemucs_ft_drums_fp16weights.onnx | 047764dff888cfb87da917013377d4ec7a134f7419cbe486d9c339aa17975ddd |

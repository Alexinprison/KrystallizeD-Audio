# 示例模板包

| 文件 | 说明 |
| --- | --- |
| `霓虹脉冲.krystpack.zip` | 带 manifest 的完整包：深空渐变、极光射线、霓虹音柱、电弧波形、关键帧标题 |
| `雾谷来信.krystpack.zip` | 带图片素材的完整包：山谷背景 + 题记 + 远山频谱 + 丝带波形 |
| `普通压缩包示例.zip` | 没有 manifest 的普通 ZIP，用于演示兼容导入 |
| `霓虹脉冲.json` | 可直接交给 KrystallizeD Audio 的版本 4 模板 |
| `雾谷底图.jpg` | 由 Pillow 程序绘制的示例背景，可自由使用 |

## 导入

工坊：“文件 → 导入 ZIP 模板包”。
只安装不编辑：`run_importer.bat`。
命令行：

```bat
python -m krysforge import samples\霓虹脉冲.krystpack.zip --replace
```

## 重新生成

```bat
python -m krysforge samples
```

需要 OpenCV；示例图片由 Pillow 现场绘制，不含第三方素材。

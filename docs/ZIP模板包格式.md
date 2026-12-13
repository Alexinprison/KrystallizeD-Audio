# ZIP 模板包格式（v1）

KrysForge 与 KrystallizeD Audio 共用同一份模板 JSON。ZIP 只是在模板 JSON
外面加了一层元数据和素材目录，方便分享、安装和展示预览图。

## 1. 目录结构

```
my-template.krystpack.zip
├─ manifest.json          必需（或省略，按普通 ZIP 兼容导入）
├─ template.json          必需：KrystallizeD Audio 版本 1–4 模板
├─ preview.png            可选：预览图（PNG/JPG/WebP）
└─ assets/                可选：模板引用的图片或视频
   ├─ cover.png
   └─ background.mp4
```

`template.json` 中的 `image` 字段必须使用相对于 ZIP 根目录的路径，例如
`assets/cover.png`。安装时 KrysForge 会把素材复制到模板目录，并改写为
`<模板名>.assets/<文件名>`，再把 JSON 中的路径写成相对路径。

## 2. manifest.json

```json
{
  "format": "krystallized.template.pack",
  "format_version": 1,
  "name": "霓虹脉冲",
  "version": "1.0.0",
  "author": "KrysForge",
  "description": "深空底色、极光射线与霓虹音柱，适合电子与合成器流行。",
  "tags": ["电子", "霓虹", "频谱"],
  "created_with": "KrysForge 1.0.0",
  "created_at": "2026-12-13T20:40:00",
  "template": "template.json",
  "preview": "preview.png",
  "assets": ["assets/cover.png"],
  "app": {
    "name": "KrystallizeD Audio",
    "schema": 4,
    "minimum": "5.0.0"
  },
  "demo": {
    "title": "霓虹脉冲",
    "artist": "KrysForge",
    "bpm": 120,
    "duration": 12
  }
}
```

| 字段 | 必需 | 说明 |
| --- | --- | --- |
| `format` | 否 | 必须是 `krystallized.template.pack`；缺省也接受 |
| `format_version` | 否 | 目前只支持 `1` |
| `name` | 建议 | 模板显示名；同时决定安装后的文件名 |
| `version` | 否 | 模板版本号，默认 `1.0.0` |
| `author` | 否 | 作者 |
| `description` | 否 | 说明，最多 2000 字 |
| `tags` | 否 | 标签数组，最多 12 个 |
| `template` | 是 | 模板 JSON 的相对路径 |
| `preview` | 否 | 预览图相对路径；缺省自动寻找 `preview.png` 等 |
| `assets` | 否 | 素材列表，仅用于展示；实际以模板引用为准 |
| `app.schema` | 否 | 建议 `4` |
| `demo` | 否 | 打开时使用的演示曲目信息 |

名称中的 `<>:"/\|?*` 和控制字符会在安装时替换为 `_`；Windows 保留名
（CON、NUL 等）会自动加前缀。同名模板默认自动改为 `名称 (2)`，勾选“覆盖”时替换。

## 3. 模板 JSON

直接使用 KrystallizeD Audio 保存的版本 1–4 模板：

- 版本 1–3：只有主题和 10 个原生图层，加载后会自动转换为自由图层。
- 版本 4：包含 `composition` 自由图层列表，推荐使用。

KrysForge 保存时写入版本 4，最大 8 MB（与原版限制一致）。

## 4. 普通 ZIP 兼容

没有 `manifest.json` 时，导入器会扫描包内的 `*.json`，按层级从浅到深尝试加载，
选择第一份能通过原版校验的模板；模板文件名作为模板名，其他图片/视频作为素材。

这适合用户直接把自己的模板文件夹压缩成 ZIP：

```
我的模板.zip
├─ 我的模板.json
└─ cover.png
```

只要 JSON 里的素材路径能相对于 ZIP 根目录解析即可。也支持 `assets/` 子目录。

## 5. 校验与限制

| 项目 | 限制 |
| --- | --- |
| ZIP 文件大小 | ≤ 128 MB |
| 解压后总大小 | ≤ 256 MB |
| 单文件 | ≤ 64 MB |
| 条目数 | ≤ 400 |
| 模板 JSON | ≤ 8 MB |
| 素材扩展名 | png/jpg/jpeg/webp/bmp/gif/mp4/mov/m4v/webm/mkv/avi/mpg/mpeg |

拒绝：

- 绝对路径、`..`、盘符、反斜杠穿越；
- 符号链接、加密 ZIP；
- 大小写不敏感的重复条目；
- 引用压缩包外部的素材；
- 无法通过原版 `load_layout` 校验的模板。

安装失败时会清理本次新建的 JSON/素材/预览文件，不会留下半成品。

## 6. 安装结果

```
%APPDATA%\KrystallizeD Audio\templates\
├─ 霓虹脉冲.json
├─ 霓虹脉冲.assets\
│  └─ cover.png
└─ 霓虹脉冲.preview.png
```

原版菜单扫描 `templates/*.json`，因此 `.assets/` 和 `.preview.png` 不会被误认为模板。

## 7. 用命令行生成

```bat
:: 从单个模板 JSON 导出
python -m krysforge export 我的模板.json 我的模板.zip --name "我的模板" --author "我"

:: 查看包信息
python -m krysforge inspect 我的模板.zip

:: 安装
python -m krysforge import 我的模板.zip --replace
```

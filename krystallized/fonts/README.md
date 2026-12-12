# KrystallizeD Audio 随附字体

字体文件与对应授权文本取自 [Google Fonts 的 OFL 目录](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl)。原版 12 个文件均已按该版本的 Git 对象哈希核对。文件内容保持原样，文件名中的 `[wght]` 改为 `-Variable`，每份 `OFL.txt` 增加了相应字体目录前缀。

| 使用位置 | 字体与来源 | 授权文本 |
| --- | --- | --- |
| 现代标题 | [Space Grotesk](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/spacegrotesk) | [SIL OFL 1.1](spacegrotesk-OFL.txt) |
| 现代中文标题、中文副标题 | [Noto Sans SC](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/notosanssc) | [SIL OFL 1.1](notosanssc-OFL.txt) |
| 经典标题 | [Lora](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/lora) | [SIL OFL 1.1](lora-OFL.txt) |
| 经典中文标题 | [Noto Serif SC](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/notoserifsc) | [SIL OFL 1.1](notoserifsc-OFL.txt) |
| 副标题与播放标识 | [Manrope](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/manrope) | [SIL OFL 1.1](manrope-OFL.txt) |
| 时间码 | [IBM Plex Mono Medium](https://github.com/google/fonts/tree/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/ibmplexmono) | [SIL OFL 1.1](ibmplexmono-OFL.txt) |
| 片头 | [Cormorant Garamond Italic](https://github.com/google/fonts/tree/main/ofl/cormorantgaramond) | [SIL OFL 1.1](cormorantgaramond-OFL.txt) |
| 棱镜、电弧标题 | [Orbitron](https://github.com/google/fonts/tree/main/ofl/orbitron) | [SIL OFL 1.1](orbitron-OFL.txt) |
| 艺术家 | [Rajdhani](https://github.com/google/fonts/tree/main/ofl/rajdhani) | [SIL OFL 1.1](rajdhani-OFL.txt) |
| 月蚀标题 | [Great Vibes](https://github.com/google/fonts/tree/main/ofl/greatvibes) | [SIL OFL 1.1](greatvibes-OFL.txt) |

3.0 新增的最后四种字体与授权来自表中各自的 Google Fonts 目录，字体文件内容未改动。

中英文混排时整行使用对应的 Noto 字体，保持基线一致。渲染器直接读取此目录。无需联网或将字体装入系统。需要使用其他字符集时，可将 `KRYSTALLIZED_FONT` 设为本地字体文件路径，用于覆盖曲名和艺术家所用字体。

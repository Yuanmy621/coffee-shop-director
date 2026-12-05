# 素材和工具溯源

| 名称 | 来源 | 用途 |
| --- | --- | --- |
| Veo 3.1 / Google Flow | [Google Flow](https://labs.google/fx/tools/flow) | 首帧和首尾帧图生视频，手动回传或可选浏览器拍摄 |
| FFmpeg / FFprobe | [FFmpeg](https://ffmpeg.org/) | 分镜校验、转场、咖啡原声混合、响度归一化和尾标 |
| Noto Serif SC Regular | Google Fonts，SIL OFL 1.1 | 尾标绘制。字体和许可证随项目分发 |
| Inter、Cormorant Garamond、JetBrains Mono、Noto Serif SC | Fontsource，SIL OFL 1.1 | 自托管界面字体 |
| Lucide | [Lucide](https://lucide.dev/license)，ISC | 界面线性图标 |
| 样例商品照片 | OpenAI 内置图像生成工具 | 工作室主图及可载入的参考首帧，见文末生成提示 |
| 四段本地 Mock 镜头 | 项目脚本对样例照片作 FFmpeg 推拉运镜 | 离线验证预览、重拍、版本和导出 |
| 咖啡配乐与声效 | 授权候选音频或项目本地合成的开发占位文件 | 按实际使用音频标注来源，下载和授权说明见下方 |

演示图片、归一首帧和静帧运镜片段位于 `client/public/demo/`，冰块细节来自倾倒图。可运行 `server/scripts/generate_audio_placeholders.py` 生成一套不依赖下载的占位音轨。真实候选音频的放置位置、原版来源和授权说明集中记录在 [音频素材下载与放置](../server/data/AUDIO_ASSETS_GUIDE.md)。

## 样例图片生成提示

「杯中盐湖」的四张布景照片使用 OpenAI 内置图像生成工具制作，保存在 `client/public/demo/salt-lake-*.jpg`。液纹和盐岸源自《西瓜啵啵》样片，店内柜台和湖畔石台使用同组画面去除商品后生成。上传的饮品以独立前景合成，可替换液纹和岸线两张关键帧。

| 素材 | 画面提示 |
| --- | --- |
| `salt-lake-shop.jpg` | 翡翠绿釉面砖墙、夏日窗光、浅色水磨石柜台。移除参考画面中的饮料、道具及其阴影。 |
| `salt-lake-liquid.jpg` | 俯拍西瓜汁微距，珊瑚红的 S 形反光贯穿画面，两颗半透明啵啵在前景，画面内无杯沿。 |
| `salt-lake-shore.jpg` | 参考液纹构图生成粉色盐湖航拍，白色盐岸沿同一条 S 形曲线展开，岸上有低矮绿植。 |
| `salt-lake-ledge.jpg` | 保留同一片盐湖与浅色石台，移除杯子、水果和投影，为商家原杯留出受光台面。 |

通过 Codex 内置 imagegen 生成两张图片，从第一张裁切得到第三个文件 `product.jpg`。

- `studio.jpg` — `Use case: photorealistic-natural. Create a single wide 3:2 photograph for an editorial campus cafe filmmaking studio website, no layout mockup and no graphic text. Main subject: a single short straight clear tumbler of iced layered coconut matcha latte, lower two-thirds creamy ivory coconut milk, rich green matcha on the upper third, crystalline cubes and realistic beads of condensation. Beautiful irregular green swirls where the layers meet. Perfectly recognizable glass near the horizontal center, only slightly right. On warm honed beige stone and oat linen by a sunlit cafe window, one discreet olive-green leaf shadow, warm sunlight from left and subtle film grain. Straight profile still life, close, quiet premium Japanese specialty cafe photography, leaves mostly via shadows. Show the entire glass with breathing room above and below and no other distracting drinks. Beige, honeyed umber and fresh matcha green. No branding, no watermark, no people, no readable text.`
- `pour.jpg` — `Use case: photorealistic-natural. Vertical 9:16 single close product photograph of a real specialty-cafe iced coconut matcha latte being poured. Graceful fine stream vivid matcha from a spout at the top into a single clear short cylindrical straight tumbler, rich matcha green on top and solid white coconut milk bottom, green whorls and ice. Glass has subtle condensation. Coffee shop tabletop limestone and a hint of a napkin, warm window shadows, olive green and oatmeal, clean premium editorial tabletop macro filmmaking, close but the glass fits fully within frame with 10% space above and below. No hands, no human, no logos, no typography, no watermark. Warm sunlight from left. Camera low 3/4 angle.`

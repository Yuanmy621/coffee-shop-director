# 咖啡音频素材下载与放置

当前曲库包含 11 首候选曲目和 8 类声效。仓库收录候选元数据与本地合成工具。取得实际使用场景所需的授权后，从下表的来源下载对应作品，按固定文件名保存。保留曲目或音效页面、授权条款、获取日期和需随视频发布的署名。

## 生成开发占位音轨

在项目根目录运行以下命令。FFmpeg 会生成独立的柔和合成音乐与咖啡声景。

```sh
python3 server/scripts/generate_audio_placeholders.py
```

命令会逐项打印待放置原版的完整路径。占位文件写到 `server/data/_placeholders/` 下，真实曲目和声效分别放到 `server/data/bgm_catalog/` 与 `server/data/sfx_catalog/`。需要重新合成时可以传 `--force`，原件会保留。通过 `COFFEE_AUDIO_ROOT` 使用独立音频目录时，将同一路径传给脚本的 `--data-dir`。

应用优先使用已放置的真实素材。原版缺失时使用本地占位音轨，试听和导出将其标为本地合成。音频目录接口的 `file_exists` 表示有文件可播放，`original_file_exists` 表示已找到名录对应的原件路径，`availability` 区分 `original`、`placeholder` 和 `missing`。文件存在代表本机放置状态，使用许可按下载来源核对。

## 轻音乐 MP3

| 候选曲目 | 保存到 `server/data/` | 官方来源 |
| --- | --- | --- |
| Affogato · Lukrembo | `bgm_catalog/lukrembo_affogato.mp3` | [Free To Use 曲目页](https://freetouse.com/music/lukrembo/affogato) |
| Boba Tea · Lukrembo | `bgm_catalog/lukrembo_boba_tea.mp3` | [Free To Use 曲目页](https://freetouse.com/music/lukrembo/boba-tea) |
| Marshmallow · Lukrembo | `bgm_catalog/lukrembo_marshmallow.mp3` | [Free To Use 曲目页](https://freetouse.com/music/lukrembo/marshmallow) |
| Lost in a Dream · Michael Ramir C | `bgm_catalog/mixkit_lost_in_a_dream.mp3` | [Mixkit Jazz 曲库](https://mixkit.co/free-stock-music/jazz/) |
| Bossa Antigua · Kevin MacLeod | `bgm_catalog/incompetech_bossa_antigua.mp3` | [Incompetech 曲目页](https://incompetech.com/music/royalty-free/index.html?Search=Search&isrc=USUAN1700069) |
| Soul Jazz · Francisco Alvear | `bgm_catalog/mixkit_soul_jazz.mp3` | [Mixkit Jazz 曲库](https://mixkit.co/free-stock-music/jazz/) |
| Nostalgic Night · Michael Ramir C | `bgm_catalog/mixkit_nostalgic_night.mp3` | [Mixkit Jazz 曲库](https://mixkit.co/free-stock-music/jazz/) |
| Late-Night Decaf · FSM Team &lt;feat. e s c p&gt; | `bgm_catalog/fsm_late_night_decaf.mp3` | [Free Stock Music 曲目页](https://www.free-stock-music.com/fsm-team-escp-late-night-decaf.html) |
| You Got Jazz · Diego Nava | `bgm_catalog/mixkit_you_got_jazz.mp3` | [Mixkit Jazz 曲库](https://mixkit.co/free-stock-music/jazz/) |
| Upbeat Jazz · Francisco Alvear | `bgm_catalog/mixkit_upbeat_jazz.mp3` | [Mixkit Jazz 曲库](https://mixkit.co/free-stock-music/jazz/) |
| Acid Trumpet · Kevin MacLeod | `bgm_catalog/incompetech_acid_trumpet.mp3` | [Incompetech 曲目页](https://incompetech.com/music/royalty-free/index.html?Search=Search&isrc=USUAN1100339) |

- **Free To Use** 的免费许可覆盖符合条款的非商业内容，需要署名。商家新品推广、代品牌发布或投放广告时，使用取得单曲商用许可或有效 Commercial Plan 的版本。原版下载和署名信息见曲目页。 [官方使用政策](https://freetouse.com/usage-policy) [完整许可](https://freetouse.com/license)
- **Mixkit** 的 Stock Music Free License 涵盖商用社交视频和在线广告，曲库页面说明署名可选。与成片结合使用，许可对其他用途还有具体限制。 [Stock Music Free License](https://mixkit.co/license/modal/musicFree/) [曲库与署名说明](https://mixkit.co/free-stock-music/)
- **Incompetech** 两首曲目都在官方页面标为 CC BY 4.0。发布时写入曲名、Kevin MacLeod、曲目来源和许可证链接，并说明已截取和混音。 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- **Late-Night Decaf** 按曲目页面给出的署名模板发布。页面同时列有 FSM Team 与 `< e s c p >`，并单列广告授权，请按最终发布用途核对。 [曲目署名及许可](https://www.free-stock-music.com/fsm-team-escp-late-night-decaf.html)

曲库保留项目需求中给定的 BPM 与高潮切入点。原版在 Incompetech 分别标注 Bossa Antigua 为 70 BPM、Acid Trumpet 为 110 BPM，Late-Night Decaf 的来源标注 67 BPM 和 3/4 拍。导入原版后可用试听滑块按实际鼓点校准切入点。 [Bossa Antigua](https://incompetech.com/music/royalty-free/index.html?Search=Search&isrc=USUAN1700069) [Acid Trumpet](https://incompetech.com/music/royalty-free/index.html?Search=Search&isrc=USUAN1100339) [Late-Night Decaf](https://www.free-stock-music.com/fsm-team-escp-late-night-decaf.html)

## 咖啡声景和转场 WAV

| 声效 | 保存到 `server/data/` | 检索词和起点 |
| --- | --- | --- |
| 冰块落杯清脆撞击 | `sfx_catalog/ice_clink.wav` | Mixkit / Pixabay · `ice cubes glass drop clink` |
| 冰饮或抹茶倾倒 | `sfx_catalog/liquid_pour.wav` | Pixabay / Freesound CC0 · `cold drink pouring glass ice` |
| 意式浓缩萃取 | `sfx_catalog/espresso_extract.wav` | Mixkit / Pixabay · `espresso coffee machine brewing` |
| 蒸汽棒奶泡 | `sfx_catalog/milk_steam.wav` | Pixabay / Freesound CC0 · `coffee milk steamer frothing` |
| 杯子轻放木吧台 | `sfx_catalog/cup_wood_set.wav` | Mixkit / Pixabay · `coffee mug cup placed on wooden table` |
| 气泡微响 | `sfx_catalog/fizz_bubbles.wav` | Pixabay · `sparkling water soda fizz bubbles close up` |
| 低频甩镜风声 | `sfx_catalog/whip_whoosh.wav` | Mixkit · `soft cinematic swoosh transition` |
| 轻咖啡馆氛围 | `sfx_catalog/cafe_ambience.wav` | Pixabay · `quiet coffee shop subtle ambience soft` |

咖啡原声优先选没有清晰人声、音乐或广播的近场素材。在 Freesound 的具体条目页筛选 CC0；Mixkit 与 Pixabay 分别使用各自的许可。需要转换格式时，保全原件和许可记录，再执行以下命令。 [Mixkit Sound Effects](https://mixkit.co/free-sound-effects/) [Mixkit 许可](https://mixkit.co/license/) [Pixabay Sound Effects](https://pixabay.com/sound-effects/) [Pixabay 内容许可](https://pixabay.com/service/license-summary/) [Freesound 许可说明](https://freesound.org/help/faq/)

```sh
ffmpeg -i downloaded-ice-clink.mp3 -c:a pcm_s16le -ar 44100 -ac 2 server/data/sfx_catalog/ice_clink.wav
```

## 尾标字体

FFmpeg 中文尾标使用 `server/assets/fonts/NotoSerifSC.ttf` 的 Noto Serif SC Regular，源字体采用 SIL Open Font License 1.1。同目录附有 `NotoSerifSC-OFL.txt`。 [Noto CJK 上游](https://github.com/notofonts/noto-cjk/tree/985fa52c81c1d6692ccdd82bc3656e8fb932fd89/google-fonts) [Google Fonts 元数据](https://github.com/google/fonts/blob/main/ofl/notoserifsc/METADATA.pb)

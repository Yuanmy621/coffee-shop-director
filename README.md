# 小店导演 · 咖啡短片工作室

面向校园与独立咖啡店的 15–30 秒竖屏短片制作工具。React Studio 提供筹备台、分镜带和剪辑室。单个 FastAPI 进程负责商品素材、分镜、Google Flow 回传，以及咖啡原声、轻音乐和转场声桥的混音导出。

## 本地启动

需要 Python 3.11+、uv、Node.js 22.13+、pnpm 11、FFmpeg 和 FFprobe。FFmpeg 须支持 H.264、AAC、`xfade`、`loudnorm` 与 `overlay`。在根目录 `.env` 中通过 `FFMPEG_BIN` 和 `FFPROBE_BIN` 指定可用的二进制文件。尾标使用项目附带的 Noto Serif SC。

```bash
cp -n .env.example .env
uv sync --project coffee-director-server --locked
pnpm --dir client install --frozen-lockfile
./scripts/check_env.sh
python3 server/scripts/generate_audio_placeholders.py
./scripts/dev.sh
```

打开 [本地工作室](http://127.0.0.1:3000)。Vite 转发 `/api`、`/storage` 和 `/static/audio`，首次访问可使用预置的四镜抹茶演示。只启动后端时，从 `coffee-director-server` 运行 `uv run --locked --no-sync python -m app.main`。默认监听 8000，可在浏览器查看 [FastAPI 文档](http://127.0.0.1:8000/docs)。

## 拍摄和导出

- **准备首帧**。上传照片后可查看画质建议、主体色板和透明抠图，也可修正照片视角与成品状态。在分镜带点击「准备首帧」，同视角素材走原杯锁定，跨视角分镜提供可复制的 Flow 生图指令和两张参考图。回传生成图后，工作室检查 9:16 规格、异常边缘、杯体位移与色差。四张首帧通过规格与边缘检查后即可送拍。
- **Flow 手动回传**是后端默认模式。打开镜头任务包，下载首帧及所需尾帧，在 Flow 中使用包内英文提示词拍摄。将 MP4 拖进对应镜头，或使用任务包文件名放入 `coffee-director-server/storage/flow_inbox/`。也可通过 `FLOW_DOWNLOAD_DIR` 添加监听目录。所需积分以实际页面为准。[Google Flow](https://labs.google/fx/tools/flow)
- **Flow 自动拍摄**需要安装可选依赖 `uv sync --project coffee-director-server --locked --extra flow`。完成专用 Chrome 用户目录的 Flow 登录，在 `.env` 设置 `FLOW_CHROME_PROFILE` 与 `FLOW_PROJECT_URL`。选择自动拍摄会使用该账户积分。遇到登录、验证码、界面变化或超时时，镜头会返回手动任务包。
- **静帧运镜演示（Mock）**使用仓库内的样例图和视频。独立运行 `pnpm --dir client dev` 可离线预览，MP4 合成由 FastAPI 执行。
- **杯中盐湖**可在顶栏「切换风格」或导演侧栏选择。上传一张成品饮料照，点击「拆解 4 镜脚本」和「准备首帧」。工作室把原杯放上店内柜台，从杯中液纹转入粉色盐湖，沿岸展开航拍，最后让原杯出现在湖畔石台。选择本地生成模式即可在工作室制作四镜并导出。也可在第二镜替换液纹与盐湖首尾帧，或切换到 Google Flow 拍摄。
- **剪辑室**提供视频、咖啡原声与声桥、轻音乐三轨。可选择轻音乐高潮切入点、调整配乐和原声比例、控制声桥，并开启末尾 2.5 秒的可编辑尾标。合成保留已选镜头版本，输出 1080 × 1920、30 fps、H.264/AAC 的 MP4 和社媒发布文案。

开发占位音频从 `server/data/_placeholders/` 加载。取得对应授权后，按清单把原版放到 `server/data/bgm_catalog/` 和 `server/data/sfx_catalog/`。程序优先使用原版，导出按实际使用文件标注配乐。 [音频素材下载与放置](server/data/AUDIO_ASSETS_GUIDE.md)

素材基础处理在本机运行。安装 `uv sync --project coffee-director-server --locked --extra cutout` 可用 rembg，未安装或模型不可用时使用 OpenCV GrabCut。`REMBG_MODEL` 支持 `u2net`、`birefnet-general`、`isnet-general-use`。只有同时配置 `GEMINI_VISION_MODEL` 和 `GEMINI_VISION_API_KEY` 才会将缩小的照片发给 Gemini 辅助识别视角；手动标注优先。

## 流水线与接口

镜头模板、提示词、转场和诊断补丁由 [工作室技能库](coffee-director-server/skills/) 提供。提交时以 [接口与数据契约](docs/03-api-and-data-contract.md) 和 [项目 JSON Schema](coffee-director-server/app/studio.schema.json) 为准。

风格选择包括清爽治愈、暖调探店、限时促销、液境共生和杯中盐湖。杯中盐湖复用液境共生的四镜结构，使用专属首尾帧、拍摄指令和本地转场。首帧描述起势、构图和材质，Veo 提示词将相邻镜头的入镜、离镜、视线和原声连成拍摄指令。剪辑室可对单镜执行转场连续性诊断重拍。

| 请求 | 用途 |
| --- | --- |
| `POST /api/projects/{id}/assets/normalize` | 上传并归一商品照 |
| `POST /api/projects/{id}/storyboard/plan` | 生成四镜、提示词、转场与节拍建议 |
| `POST /api/projects/{id}/prepare-keyframes` | 为各镜分配轨道并生成原杯影棚图或跨视角任务包 |
| `POST /api/projects/{id}/shots/{shot_id}/upload-keyframe` | 回传跨视角首帧并体检 |
| `POST /api/projects/{id}/qc-keyframes` | 查看四镜首帧和相邻切点的体检报告 |
| `POST /api/projects/{id}/shots/{shot_id}/auto-align` | 在保留完整杯体的前提下对齐相邻首帧 |
| `PATCH /api/projects/{id}/shots/{shot_id}` | 编辑单镜或选择历史版本 |
| `POST /api/projects/{id}/shots/{shot_id}/generate` | 取得拍摄任务包或启动生成 |
| `POST /api/projects/{id}/shots/{shot_id}/upload-clip` | 回传 MP4 并建立版本 |
| `GET /api/audio/catalog` | 提供配乐、声效、可试听路径及授权信息 |
| `POST /api/projects/{id}/export/render` | 合成 MP4 和发布文案，`?wait=false` 适合异步跟踪 |
| `GET /api/projects/{id}/stream` | 接收快照、素材归一、拍摄和合成进度 |

`FLOW_RUNNER_MODE` 在新拍摄任务开始时读取。可用 `COFFEE_STORAGE_ROOT` 指定项目和媒体目录，或用 `COFFEE_AUDIO_ROOT` 指定单独的音频文件目录。 [交接总览](HANDOVER.md) · [素材与工具溯源](docs/05-asset-provenance.md)

在 `coffee-director-server/` 中运行 `uv run --offline --locked pytest -q`，验证首帧、QC 门禁、跨镜转场及提示词。先按上面的启动步骤安装本地依赖。

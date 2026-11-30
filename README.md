# 小店导演 · 咖啡短片工作室

面向校园与独立咖啡店的 15–30 秒竖屏短片制作工具。React Studio 提供筹备台、分镜带和剪辑室。单个 FastAPI 进程负责商品素材、分镜、Google Flow 回传，以及咖啡原声、轻音乐和转场声桥的混音导出。

## 本地启动

需要 Python 3.11+、uv、Node.js 22.13+、pnpm 11、FFmpeg 和 FFprobe。FFmpeg 须支持 H.264、AAC、`xfade`、`loudnorm` 与 `drawtext`。在根目录 `.env` 中通过 `FFMPEG_BIN` 和 `FFPROBE_BIN` 指定可用的二进制文件。尾标使用项目附带的 Noto Serif SC。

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

- **Flow 手动回传**是后端默认模式。打开镜头任务包，下载首帧及所需尾帧，在 Flow 中使用包内英文提示词拍摄。将 MP4 拖进对应镜头，或使用任务包文件名放入 `coffee-director-server/storage/flow_inbox/`。也可通过 `FLOW_DOWNLOAD_DIR` 添加监听目录。所需积分以实际页面为准。[Google Flow](https://labs.google/fx/tools/flow)
- **Flow 自动拍摄**需要安装可选依赖 `uv sync --project coffee-director-server --locked --extra flow`。完成专用 Chrome 用户目录的 Flow 登录，在 `.env` 设置 `FLOW_CHROME_PROFILE` 与 `FLOW_PROJECT_URL`。选择自动拍摄会使用该账户积分。遇到登录、验证码、界面变化或超时时，镜头会返回手动任务包。
- **静帧运镜演示（Mock）**使用仓库内的样例图和视频。独立运行 `pnpm --dir client dev` 可离线预览，MP4 合成由 FastAPI 执行。
- **剪辑室**提供视频、咖啡原声与声桥、轻音乐三轨。可选择轻音乐高潮切入点、调整配乐和原声比例、控制声桥，并开启末尾 2.5 秒的可编辑尾标。合成保留已选镜头版本，输出 1080 × 1920、30 fps、H.264/AAC 的 MP4 和社媒发布文案。

开发占位音频从 `server/data/_placeholders/` 加载。取得对应授权后，按清单把原版放到 `server/data/bgm_catalog/` 和 `server/data/sfx_catalog/`。程序优先使用原版，导出按实际使用文件标注配乐。 [音频素材下载与放置](server/data/AUDIO_ASSETS_GUIDE.md)

## 流水线与接口

镜头模板、提示词、转场和诊断补丁由 [工作室技能库](coffee-director-server/skills/) 提供。提交时以 [接口与数据契约](docs/03-api-and-data-contract.md) 和 [项目 JSON Schema](coffee-director-server/app/studio.schema.json) 为准。

三种风格各有首帧和 Veo 模板。首帧描述起势、构图和材质，Veo 提示词将相邻镜头的入镜、离镜、视线和咖啡原声连成完整的拍摄指令。商家优惠留在后期尾标。剪辑室可对单镜执行转场连续性诊断重拍。

| 请求 | 用途 |
| --- | --- |
| `POST /api/projects/{id}/assets/normalize` | 上传并归一商品照 |
| `POST /api/projects/{id}/storyboard/plan` | 生成四镜、提示词、转场与节拍建议 |
| `PATCH /api/projects/{id}/shots/{shot_id}` | 编辑单镜或选择历史版本 |
| `POST /api/projects/{id}/shots/{shot_id}/generate` | 取得拍摄任务包或启动生成 |
| `POST /api/projects/{id}/shots/{shot_id}/upload-clip` | 回传 MP4 并建立版本 |
| `GET /api/audio/catalog` | 提供配乐、声效、可试听路径及授权信息 |
| `POST /api/projects/{id}/export/render` | 合成 MP4 和发布文案，`?wait=false` 适合异步跟踪 |
| `GET /api/projects/{id}/stream` | 接收快照、素材归一、拍摄和合成进度 |

`FLOW_RUNNER_MODE` 在新拍摄任务开始时读取。可用 `COFFEE_STORAGE_ROOT` 指定项目和媒体目录，或用 `COFFEE_AUDIO_ROOT` 指定单独的音频文件目录。 [交接总览](HANDOVER.md) · [素材与工具溯源](docs/05-asset-provenance.md)

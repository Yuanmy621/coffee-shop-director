# 03. 接口与数据契约

当前 API 由 `coffee-director-server/app/main.py` 提供。后端使用 snake_case，浏览器通过 `studioProjectProtocol.ts` 映射为 camelCase。运行时的 `GET /api/studio/schema` 与前端导入的静态 JSON Schema 描述同一组模型。 [在线接口](http://127.0.0.1:8000/docs) · [项目 JSON Schema](../coffee-director-server/app/studio.schema.json)

## 领域对象

| 对象 | 核心字段 |
| --- | --- |
| `Project` | `project_id`、商品名、卖点、优惠、风格、目标秒数、`assets`、`shots`、`transitions`、`audio`、`export_jobs`、`state_version` |
| `Asset` | `asset_id`、原图和归一帧 URL、掩码与抠图、RGB/Lab 主色、杯体几何、画质报告及素材档案 |
| `Shot` | 镜号、角色、时长、原声与声效、首尾帧、运镜、`pre_action_pose`、`visual_hook_cue`、双轨首帧状态、提示词和版本历史 |
| `Transition` | 相邻镜头编号、预设、视觉滤镜 `ffmpeg_filter`、`audio_bridge`、视线连续性、`entry_cue` 与 `exit_cue` |
| `ShootPackage` | 项目和镜头、版本号、首尾帧的下载 URL、英文指令、建议拍摄时长、画幅和回传文件名 |
| `ShotRevision` | 版本号、视频地址、实际时长、来源，以及该版本使用的参考图、运镜和提示词 |
| `ExportJob` | 任务 ID、状态、阶段、进度、提示、视频 URL、实际秒数、画面来源、`music_credit` 和社媒文案 |

风格为 `fresh_healing`、`warm_film` 或 `flash_promo`。后端生成模式为 `flow_bridge`、`flow_playwright` 或 `mock`。分镜角色为 `hook`、`detail`、`scene`、`cta`。单镜状态为 `pending`、`generating`、`ready` 或 `error`。导出状态为 `queued`、`rendering`、`ready` 或 `failed`。

## 首帧处理与送拍

- `POST /api/assets/normalize` 也支持单独处理素材。带项目的原有路径会将结果登记到项目。每张照片在 `/storage/assets/{asset_id}/` 保存原图、经温和白平衡处理的透明抠图、原尺寸掩码和竖屏预览。
- `prepare-keyframes` 与首帧回传、自动对齐的响应包含素材、分镜、转场和 `qc`。兼容简写 `/api/shots/{shot_id}/upload-keyframe` 和 `/api/shots/{shot_id}/auto-align`。多个项目镜号重复时需指定 `project_id`。
- 原杯锁定轨返回本地首帧及外扩遮罩。单张素材时，末镜始终使用原杯锁定轨。跨视角轨的占位图仅用于预览，回传正式首帧后才记录 `keyframe_url`。
- 四张正式图需达到 1080 × 1920、可定位杯体且没有异常边缘。视线偏移超过 8% 和 CIE76 色差超过 18 时提供建议。安全自动对齐目标为 5% 以内。

## 音频与尾标

| 字段 | 行为 |
| --- | --- |
| `bgm_track_id` | 轻音乐目录 ID。新项目按风格选默认曲目，显式传 `null` 可去掉配乐 |
| `bgm_hook_start_sec` | 截取起点，以秒计。空值使用曲目默认高潮点 |
| `bgm_volume`、`asmr_volume` | 0–1。默认分别为 0.78 和 0.45 |
| `enable_transition_sfx` | 控制声桥，默认开启 |
| `show_end_card` | 默认开启。CTA 排在最后时，在该镜末尾最多 2.5 秒显示商品名和副标 |
| `end_card_subtext` | 空值取项目优惠，空字符串只显示商品名 |

镜头上的咖啡声效从该镜开始处叠加。指定转场类音效时，使用目录的提前量覆盖此镜的出镜声桥。声桥 `lead_sec` 小于零时提前，等于零时与切点同步，大于零时延后。`beat_aligned_duration_sec` 提供时长参考。标为 `beat_sync` 的切点根据可播放配乐的拍号、速度与高潮起点对齐小节重拍，并保持成片总长。

九组风格转场分别提供前镜离镜提示和后镜入镜提示。动作匹配及主杯硬切共用后镜的视线锚点。调整转场或镜头顺序时，相邻镜头的拍摄指令一起更新。暖调首尾帧转场使用 0.2 秒短叠化。 [转场参数](../coffee-director-server/skills/ad-transitions/ffmpeg_presets.json)

`GET /api/audio/catalog` 返回 `bgm_catalog` 和 `sfx_catalog`。状态 `availability` 可为 `original`、`placeholder` 或 `missing`。可播放条目有 `preview_url`，以 `/static/audio/` 开头。导出返回实际使用的音乐署名，开发占位音频使用本地合成标注。 [音频素材指南](../server/data/AUDIO_ASSETS_GUIDE.md)

## HTTP

| 方法 | 路径 | 入参与结果 |
| --- | --- | --- |
| GET | `/api/health` | 服务、默认生成模式和回传监听状态 |
| GET | `/api/studio/schema` | 项目、镜头、音频和任务 JSON Schema |
| POST | `/api/projects` | 商品名、卖点、优惠、风格和目标秒数，返回 `Project` |
| GET | `/api/projects/{id}` | 完整项目快照 |
| POST | `/api/projects/{id}/studio/sync` | 保存工作室草稿与 `audio`，返回项目快照 |
| POST | `/api/projects/{id}/assets/normalize` | 上传 `file` 或 `files`，返回 `assets`。单图上限 15 MB |
| PATCH | `/api/projects/{id}/assets/{asset_id}` | 修改素材视角、成品状态、Logo 可见性、杯型和液态外观 |
| POST | `/api/projects/{id}/storyboard/plan` | 使用项目数据生成四镜并返回 `shots` 与 `transitions` |
| PATCH | `/api/projects/{id}/shots/{shot_id}` | 修改参考图、运镜、声景、出镜转场、时长、顺序或已选版本 |
| POST | `/api/projects/{id}/shots/{shot_id}/diagnose` | `tag` 取 `cup_distorted`、`too_static`、`lighting_dull`、`change_angle` 或 `transition_jarring`，返回应用诊断后的分镜 |
| POST | `/api/projects/{id}/shots/{shot_id}/generate` | 可指定 `runner_mode`，返回镜头和拍摄任务包 |
| POST | `/api/projects/{id}/shots/{shot_id}/upload-clip` | 上传 `file`，需为 9:16 MP4，单片上限 200 MB |
| GET | `/api/audio/catalog` | 返回 11 首候选配乐、8 类声效，以及本地可用状态 |
| GET | `/static/audio/{path}` | 试听已安装且在名录中的音频 |
| POST | `/api/projects/{id}/export/render` | 默认返回导出结果。加 `?wait=false` 以 202 返回队列记录 |
| GET | `/api/projects/{id}/export/{job_id}` | 查询导出任务及结果 |
| GET | `/api/projects/{id}/stream` | 接收项目 SSE |

业务成功返回对象，失败使用 FastAPI 的 `detail`。导出任务还会在状态对象内返回 `failed` 和原因。调用方应读取任务状态，即使 HTTP 请求成功。对于当前已在合成的项目，重复发起导出返回 409。

## SSE

订阅时先发送 `snapshot`，包含完整的 `project`。恢复连接后再读取最新快照。常用后续事件如下。

| 事件 | 负载 |
| --- | --- |
| `normalization_progress`、`assets_ready`、`normalization_failed` | 归一阶段进度及新增素材 |
| `storyboard_ready`、`shot_updated`、`shot_diagnosed` | 分镜或修改后的镜头 |
| `flow_bridge_ready` | `package` 与可选回退原因 |
| `shot_progress`、`shot_ready`、`shot_failed`、`shot_ingest_error` | 镜头 ID、状态、进度、版本或失败原因 |
| `export_progress`、`export_ready`、`export_failed` | 当前 `job`。步骤为 `align`、`music`、`mix` 和 `pack` |

事件的 `type` 匹配 SSE 事件名。新客户端与长时间断开的客户端使用项目快照修复本地视图。媒体的 `/storage/` 地址可直接用于预览，播放进度以播放器及分镜累计秒数为准。

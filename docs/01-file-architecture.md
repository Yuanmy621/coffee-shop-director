# 01. 文件架构与模块边界

项目在本机运行一个 Vite 客户端和一个 FastAPI 服务。后端以单进程持有任务、项目写入锁、SSE 订阅和媒体监听器。FastAPI 默认监听 `127.0.0.1:8000`。 [运行说明](../README.md) · [接口与数据契约](03-api-and-data-contract.md)

## 仓库布局

```text
client/
├── public/demo/                     演示照片与静帧运镜视频
├── src/components/shell/            工作室外壳与模式切换
├── src/components/copilot/          导演指令栏与风格选择
├── src/components/stages/           筹备台、分镜带、剪辑室
├── src/components/timeline/         三轨预览、声景及尾标设置
├── src/components/bridge/           Google Flow 任务包、导出和文案
├── src/services/                    REST、SSE 与字段映射
├── src/stores/                      Zustand 草稿与 IndexedDB 持久化
├── src/styles/tokens.css            语义 Token 与主题色
└── vite.config.ts                   API、项目媒体和音频代理
coffee-director-server/
├── app/main.py                      FastAPI 路由、任务调度与进程生命周期
├── app/schemas.py                   Pydantic 项目、镜头、音频目录、任务模型
├── app/studio.schema.json           前端共享的 JSON Schema
├── app/studio_sync.py               工作室草稿导入和同步
├── app/store.py                     原子 JSON 写入和项目 SSE 订阅
├── app/media.py                     路径校验、媒体探测和异步子进程
├── app/audio_catalog.py             目录状态和本地音频文件解析
├── app/pipeline/                    素材归一、导演、编译、诊断和音画合成
├── app/runners/                     Flow 手动回传、可选自动拍摄和 Mock
├── skills/                          摄影、转场和诊断模板
└── storage/                         运行期项目和媒体
server/
├── assets/fonts/                    Noto Serif SC 与许可
├── data/                            配乐与声效元数据、合法获取说明及本地文件
└── scripts/generate_audio_placeholders.py
scripts/                             一键启动、环境检查及源码打包
```

前端组件通过 Zustand 操作草稿，服务层负责映射浏览器和接口字段。后端返回项目快照与任务结果，页面刷新后可据此合并镜头历史。Vite 将 `/api`、`/storage` 和 `/static/audio` 转发到同一后端。

## 后端模块

| 模块 | 职责 |
| --- | --- |
| `s1_normalizer.py` | EXIF 校正、1080×1920 裁切或扩展、颜色和取景点估计 |
| `s2_director.py` | 四镜蓝图、转场与实际配乐相位对应的节拍时长建议 |
| `s3_prompt_compiler.py` | 编译商品首帧提示词和要求无可辨认说话声的 Veo 镜头提示词 |
| `s4_diagnosis.py` | 局部修复提示词及历史镜头回退 |
| `ffmpeg_composer.py` | 合成已选分镜、咖啡原声、声桥、轻音乐和可选尾标 |
| `google_flow_runner.py` | 分配版本与回传文件名，校验视频并发送 SSE |
| `flow_playwright.py` | 根据显式选择在已登录的 Chrome 配置中尝试 Flow 拍摄 |

导出从项目快照选取现有片段，通过 FFmpeg 裁剪、转场和混音。音频参数变更只进入后期阶段，使用原来的镜头版本。

## 存储与配置

`COFFEE_STORAGE_ROOT` 默认为 `coffee-director-server/storage/`。项目快照保存在 `projects/`，新照片和抠图在 `assets/`，正式首帧在 `normalized/`，监听目录为 `flow_inbox/`，版本视频和成片分别在 `shots/`、`exports/`。回传文件使用任务包给出的完整文件名，例如 `proj_<hex>_shot_1_<hex>_v1.mp4`。导出工作文件随任务清理。

`COFFEE_AUDIO_ROOT` 默认为 `server/data/`。音频解析优先查找名录中的原版，随后读取 `_placeholders/`。静态 URL 只暴露名录中对应的音频文件。 [音频素材指南](../server/data/AUDIO_ASSETS_GUIDE.md)

环境变量示例位于仓库根目录。使用 `FFMPEG_BIN` 和 `FFPROBE_BIN` 选择媒体工具，以 `COFFEE_FONTS_ROOT` 指定打包字体目录。默认 Flow 模式通过 `FLOW_RUNNER_MODE` 设置。 [环境变量模板](../.env.example)

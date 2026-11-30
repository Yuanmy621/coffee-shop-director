# 02. 研发规范

## 技术栈

| 层级 | 当前选择 |
| --- | --- |
| 界面 | Vite、React 19、TypeScript 严格检查、Tailwind CSS 4 |
| 交互与状态 | Motion、dnd-kit、Radix、Zustand、IndexedDB |
| 服务端 | Python 3.11+、FastAPI、Pydantic v2、Uvicorn 单进程 |
| 生成 | Google Flow 任务包、Watchdog 回传监听、可选 Playwright 和 Mock |
| 媒体 | Pillow、FFmpeg 和 FFprobe |

依赖由各应用的锁文件决定。 [本地启动](../README.md) · [文件架构](01-file-architecture.md)

## 界面与项目状态

- 使用 `client/src/styles/tokens.css` 的语义色彩、字体和分隔线。筹备台与分镜带采取全屏画布，剪辑室使用暗色监视器和三轨时间轴。
- 使用现有 Motion 常量处理模式与选中态过渡。动作标签和进度可读，必要交互可用键盘完成。
- 分镜卡展示运镜和声景。详细英文提示词放在精修或 Flow 任务包内。预览尾标仅在末镜最后 2.5 秒显示。
- REST、SSE 和字段转换集中到 `client/src/services/`。可本地预览编辑内容，已入库的新镜头和真实拍摄状态由服务器确认。
- 变更配乐、原声、声桥和尾标时，保留当前镜头版本。切换到另一项目后，事件须按项目 ID 隔离。

## 后端、提示词与媒体

1. `app/main.py` 负责路由和任务生命周期，`app/pipeline/` 处理媒体及导演规则。子进程通过 `asyncio.create_subprocess_exec` 调用，参数按数组传递。
2. 生成任务和导出任务读取项目快照，回传时核对同一镜头版本。应用在提交快照时原子写盘并验证 Pydantic 模型。保留镜头源件和历史版本。
3. 具体英文运镜、转场和诊断补丁存放在 `coffee-director-server/skills/`。提示词只描述实际参考图可支持的材质与动作，音频段指定干净咖啡原声及无可辨认说话声。修改模板后验证三种风格的编译结果。
4. 合成以 30 fps 计算切点，输出 H.264、AAC、1080 × 1920。原声不足时补齐静音，BGM 从选择的高潮点截取并循环，末端淡出。声桥按照切点与提前量定位。音频总线以 −14 LUFS、−1.5 dBTP 为目标。
5. 使用项目打包的 Noto Serif SC 绘制可选尾标。外部音频使用实际文件的署名及许可。 [音频素材指南](../server/data/AUDIO_ASSETS_GUIDE.md)

## Git、成本和验收

- 可演示版本保留在主分支，功能与修复使用独立分支。提交消息沿用 Conventional Commits，例如 `feat(flow): 支持从配乐高潮点开始合成`。
- Flow 自动拍摄是显式选择。录制真实生成时以账户页面的模型、输出数量与剩余积分为准。使用 Mock 录屏时标记其为演示素材。
- 环境变量、Chrome 配置、账户资料和项目运行媒体留在本机。最终包附上使用过的模型、音乐、音效和字体来源。
- 优先检验改动涉及的入口和回退。在前端确认草稿、预览、SSE 重连或下载行为，在媒体路径检查有声、无声、尾标关闭及混音输出的画幅、帧率、时长和响度。 [演示与提交核对](06-demo-and-release.md)

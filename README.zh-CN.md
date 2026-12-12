# OpenInspect Vision 0.1.0 · 中文说明

**边缘优先的机器人视觉平台 · 工业智能工作台（Industrial Intelligence Workstation）**

**作者：Lei Meng** · **联系方式：[evangel2022@163.com](mailto:evangel2022@163.com)**

> 面向工业现场的机器人视觉巡检平台：对实时或录像画面运行真实目标检测，查看模型实际识别了什么，
> 把发现的问题纳入巡检闭环，并导出可追溯的证据——全部在单台离线边缘设备上完成。

![ANYmal 巡检机器人行走在高压变电站中](docs/assets/readme/inspection-robot-anymal.jpg)

<sub>照片：**Cvoellmy**，来源 [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Anymal-robot-inspection-power-grid.jpg)，许可 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0)；已等比缩放至宽 2000 px，保留完整画面，未裁剪。**仅为工业巡检场景示意图：这并非本项目所控制或集成的机器人。** 详见[图片来源说明](docs/assets/readme/IMAGE_CREDITS.md)。</sub>

OpenInspect Vision 是一个面向自主巡检的开源、可离线运行的平台：专业级工业控制台 + 真实本地计算机视觉引擎
（OpenCV + ONNX Runtime）+ 巡检业务闭环（路线 → 任务 → 事件 → 证据 → 报告），全部在单台设备上运行。

| | |
|---|---|
| **版本** | 0.1.0（预发布） |
| **状态** | **Phase 4 完成 —— 0.1.0 发布候选版本**（视觉引擎 + 持久化巡检闭环 + 运行时加固） |
| **定位** | 边缘优先 · 离线优先 · 不依赖 ROS · 模型无关 · 性能优先 |
| **许可证** | 代码 MIT；模型权重 Apache-2.0，审计记录见 [MODEL_LICENSES.md](MODEL_LICENSES.md) |
| **作者** | **Lei Meng** —— [evangel2022@163.com](mailto:evangel2022@163.com) |

> **真实性约定**：每条记录都带有数据来源标识 —— `model_inference`（真实模型推理）、`manual`（人工录入）、
> `simulation`（仿真/演示数据）。检测与巡检事件由真实 ONNX Runtime 推理写入；人工发现标记为 `manual`；
> 演示数据标记为 `simulation`。无法测量的指标一律存为 `null`，绝不用估算值填充。

---

## 实际运行效果

![Live Vision 对真实 1080p 街景视频进行实时检测](docs/assets/readme/02-live-vision-real-scene.png)

*Live Vision 处理一段**真实 1080p 街景视频**（CC0，来源 Wikimedia Commons），运行真实 CPU 检测模型：
5 个 `person` 检测，置信度 0.60–0.97，处理帧率 15.0 FPS，端到端 P95 为 38.0 ms，并显示分阶段耗时与
有界队列状态。检测框由服务端依据 ONNX Runtime 输出绘制，并非人工标注。截图取自实际运行中的实例，
详见[图片来源说明](docs/assets/readme/IMAGE_CREDITS.md)。*

| 系统总览 | 巡检任务 |
|---|---|
| ![实际运行的系统总览](docs/assets/readme/01-overview.png) | ![巡检任务与运行记录](docs/assets/readme/03-inspection.png) |

| 事件管理 | 巡检报告 |
|---|---|
| ![带处理状态的巡检事件](docs/assets/readme/04-events.png) | ![巡检统计与报告](docs/assets/readme/05-reports.png) |

以上 5 张截图均来自同一个实际运行中的实例（真实 SQLite 记录、真实推理运行）。
`screenshots/` 目录保留 OIV-007 时期的历史截图，其中部分使用项目的**合成**演示素材，因此不再嵌入本页。

---

## 主要能力

| 能力 | 说明 |
|---|---|
| **实时视觉** | 基于 ONNX Runtime 的图片/视频真实推理，经 WebSocket 推送到控制台 |
| **巡检闭环** | 路线 → 任务 → 运行 → 事件，全部持久化在 SQLite |
| **证据与报告** | 单次运行报告，支持 CSV/JSON 导出与事件分类统计 |
| **边缘优先** | 单机离线运行，无需云服务，不依赖 ROS |

---

## 架构概览

```
摄像头 / 文件 ──► SourceManager ──► 有界队列 ──► InferenceWorker ──► Detector (ONNX Runtime, CPU)
                                        │                                    │
                                        └────────── VideoPipeline ───────────┘
                                                        │
                          FastAPI REST + WebSocket ◄────┴────► SQLite（任务/运行/事件/报告）
                                                        │
                                                 React 控制台（Vite）
```

引擎与模型解耦：检测器适配器封装 ONNX Runtime，模型注册表在加载前校验权重（SHA-256）与许可证。

---

## 产品截图

完整历史截图见 [`docs/screenshots/`](docs/screenshots/)。

### 巡检任务 —— 持久化任务与运行记录

![巡检页面中的持久化任务](docs/screenshots/15-inspection-persisted.png)

*任务保存在本地 SQLite 数据库中，支持服务端筛选；右侧为所选任务详情（来源标识 `manual`）与实测运行历史。*

### 事件 —— 巡检事件登记簿

![事件页面中的持久化巡检事件](docs/screenshots/16-events-persisted.png)

*真实推理产生的事件（`MODEL INFERENCE`）与人工录入的发现（`MANUAL ENTRY`）并列展示，含严重级别、
处置状态、筛选、分页与详情面板。*

### 报告 —— 实测结果与导出

![报告页面的单次巡检报告](docs/screenshots/17-reports-run.png)

*单次运行报告：实测统计（处理帧数、帧率、P95 推理与端到端延迟）、所用输入源与模型，以及 CSV / JSON 导出按钮。*

### 模型与设备 —— 完整性与 CPU 推理

![模型与设备页面的模型注册表与后端矩阵](docs/screenshots/20-models-integrity.png)

*持久化的模型注册表（完整性 + 许可证校验）、执行后端矩阵（CPU 可用；CUDA / TensorRT / OpenVINO 均如实标注
不可用及原因），以及数据库备份面板。*

### 更多界面

| 界面 | 内容 |
|---|---|
| [系统健康](docs/screenshots/19-overview-health.png) | Overview 页面的启动检查、模型目录、数据库与磁盘状态 |
| [模型基准测试](docs/screenshots/14-models-benchmark.png) | 冷启动与预热推理耗时对比 |
| [响应式布局](docs/screenshots/07-responsive-900.png) | 900 px 宽度下的控制台布局 |
| [离线模式](docs/screenshots/10-offline-overview.png) | 边缘服务停止时的控制台状态 |

> `docs/screenshots/` 中的部分历史截图使用了项目的**合成**演示素材（`demo-synthetic.mp4`、
> `demo-scene-wide.png`）。这些是程序化渲染的画面，**并非真实场景**，因此有意**不**嵌入本页。
> 每张图片的出处见[图片来源说明](docs/assets/readme/IMAGE_CREDITS.md)。

## Phase 4 已实现（发布候选）

### 运行时加固

- **停止操作幂等** —— 对已结束的运行再次 Stop 返回稳定的 `{alreadyFinished: true, outcome: "no-op"}`，
  绝不改写已测得的汇总数据；同一任务的并发 Stop 请求串行化处理，统计值不会被清零，终态任务也不会回退。
- **输入源预校验** —— 源不存在、文件被删除、不可读、格式不支持或无法解码时，任务在进入运行状态前即被拒绝，
  返回结构化 4xx（`source_unknown` / `source_missing` / `source_unreadable` / `unsupported_format` /
  `decode_failed`），且不会创建任何运行记录。运行过程中文件被删除也不会使服务崩溃。
- **模型注册表持久化** —— 每次启动重新校验模型文件（存在性、大小、SHA-256 与审核值比对、ONNX 可解码性、
  许可证审核），结果写入 SQLite（schema v2）。缺失、被篡改或许可证未审核的权重绝不会被报告为可用；
  加载历史会记录，但重启后绝不据此假装模型已加载。
- **启动健康检查** —— 数据目录、数据库（WAL + `quick_check`）、输入目录、模型目录、视觉引擎、日志目录、
  磁盘空间；在 Overview 页面实时展示，并可通过 `GET /api/v1/system/diagnostics` 查询。
- **结构化日志与轮转** —— `时间 级别 模块 消息 key=value`，包含 `task_id`、`run_id`、`error_code`；
  写入 `backend/data/logs/`（5 MiB × 5 轮转），磁盘空间不足时自动关闭文件日志而不是写满磁盘。
- **数据库备份 / 恢复** —— 在线一致性快照（`VACUUM INTO`），绝不覆盖已有备份；恢复需显式确认，先保留当前
  数据库的安全副本，且在校验失败时不会触碰任何文件。
- **优雅退出** —— 运行标记为 `interrupted`，流水线线程回收、采集句柄释放、WebSocket 客户端收到通知并关闭、
  数据库连接关闭。
- **统一错误格式** —— 所有错误均为 `{"detail": {"code", "message"}}`（404/409/422/503/500），
  前端始终能显示可操作的原因。
- **一键启动** —— `scripts\start.ps1` / `start.cmd` 先做预检（Python、依赖包、数据目录、模型权重、端口占用），
  绝不终止其他进程；端口被占用时报告正在运行的实例地址。数据、模型与代码目录相互分离。

### 许可证合规姿态

PyAV wheel 内置的 GPL 组件（libx264/libx265）在默认配置下**不会被加载**：H.264 推流编码器改为懒加载，
除了 `OIV_STREAM_CODEC=h264` 还必须设置 `OIV_ALLOW_GPL_CODECS=1` 才会启用。默认推流使用 OpenCV 的 JPEG
编码。证据见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) 与 [MODEL_LICENSES.md](MODEL_LICENSES.md)。

## Phase 3 已实现

### 持久化巡检业务闭环（SQLite）

- **本地 SQLite 数据库**（`backend/data/openinspect.db`，WAL 模式，版本化迁移）——数据不出本机，无需任何
  服务端或云端。
- **巡检任务**：创建、编辑、列表/筛选/搜索、启动 / 暂停 / 恢复 / 停止 / 取消，内置状态机与重复保护。
  任务与运行历史在重启后仍然存在；服务停止时仍在运行的任务重启后为 **interrupted（中断）**，绝不会假装仍在运行。
- **检测事件**：真实推理流水线只持久化**有业务价值**的检测（置信度 ≥ 0.60、按分数划分严重级别、同标签 30 秒
  去抖、每帧最多 2 条、唯一去重键）。操作员可确认、处理、标记误报、重新打开，并保存说明、操作员与时间。
  实测 20 帧仅产生 3 条事件——逐帧检测不会被写成事件。
- **运行汇总**：每次运行记录实测帧数、丢帧数、FPS、P50/P95 延迟；无法测量的指标保持 `null`。
- **报告与导出**：汇总统计、单次巡检报告，以及内容与数据库记录一致的 **CSV / JSON 下载**（有自动化测试校验）。
- **所有页面均为真实数据**：Overview、Inspection、Events、Reports 全部读取持久化 API，不存在悄悄回退到演示数据的业务页面。

## Phase 2 已实现

### 视觉引擎（真实、本地、离线）

- **图片与视频导入**（JPEG/PNG/BMP/WebP/TIFF，MP4/MOV/AVI/MKV/M4V/WebM），包含格式、大小、可解码性与
  尺寸校验，错误信息结构化返回。
- **有界队列流水线** —— 采集 → 预处理 → ONNX Runtime 推理 → 后处理 → 推送。队列长度有界（默认 3，可配
  1–64），消费慢时丢弃**最旧**帧并计数，内存不会无限增长。
- **真实模型推理** —— SSD MobileNetV1 COCO（Apache-2.0），CPU 推理，在参考机器上 640×426 帧约 **11 ms**；
  模型无关适配层（`ModelLoader`、`InferenceEngine`、`ExecutionProviderManager`、`ModelMetadata`、
  `InferenceResult`、`InferenceMetrics`）。
- **暂停 / 恢复 / 停止**，资源确定性释放（线程回收、采集句柄释放、队列清空、已停止会话的在途帧丢弃）。
- **WebSocket 实时结果**（`/ws/vision`），断线重连后回放最后一帧，按客户端丢弃旧帧，引擎异常显式通知 UI。
- **仅真实测量值** —— 采集 / 预处理 / 推理 / 后处理 / 端到端 / 队列等待延迟、FPS、丢帧数、队列深度，
  全部由单调时钟在产生进程内测量。
- **实时视觉工作站** —— 标注画面、目标列表与置信度、FPS 与延迟读数、分阶段耗时条、会话面板、延迟时间线、
  输入源管理、模型面板。
- **模型与设备** —— 真实模型注册表（许可证、SHA-256、ONNX 输入输出签名）、执行后端矩阵、实时延迟分位数、
  加载 / 卸载 / 热切换、冷启动与预热基准测试。

### 产品控制台与服务

- **六个完整页面**：Overview、Live Vision、Inspection、Events、Models & Devices、Reports。
- **统一设计系统**：深石墨工业风、青绿 / 科技蓝品牌色、细边框面板、响应式布局、可折叠导航、底部状态栏。
- **边缘服务（FastAPI）**：真实设备信息（CPU/内存/NVIDIA GPU）、健康检查、运行时状态、能力声明，并托管
  前端构建产物，单一来源访问。
- **离线行为**：仅监听 `127.0.0.1`，字体随构建打包，无遥测、无 CDN；服务停止时控制台仍可加载并明确提示。

### 实测性能（参考机器，详见 `docs/reports/PERFORMANCE_REPORT.md`）

| 指标 | 目标 | 实测 |
|---|---|---|
| 单路视频处理 | ≥ 15 FPS | **约 19–20 FPS**（640×426 输入，CPU 推理） |
| 端到端延迟 P95 | ≤ 100 ms | **约 15–17 ms** |
| 队列 | 有界 | 深度 ≤ 3，无无限增长 |
| 连续稳定性 | 30 分钟 | 见性能报告 |

## 尚未实现（界面中已明确标注）

| 能力 | 计划阶段 | 当前表现 |
|---|---|---|
| HTML / PDF 报告导出 | Phase 4+ | 0.1.x 仅支持 CSV / JSON |
| 多用户与权限 | 0.1.x 范围外 | 单机单操作员 |
| GPU（CUDA）推理 | Phase 3+ | 如实显示为**不可用**：当前 ONNX Runtime 无 CUDA 执行后端，且无 CUDA 运行时；CPU 推理完整可用 |
| 实时摄像头 / RTSP | 0.1.0 范围外 | 仅支持文件导入 |

---

## 快速开始（Windows）

### 环境要求

- Windows 10/11，Node.js ≥ 20，pnpm ≥ 9
- **Python 3.12**（视觉栈在 3.12 上验证）
- 仅首次安装依赖和下载模型权重时需要联网，之后完全离线运行。

### 安装（一次）

```powershell
# 进入克隆后的仓库目录（位置任意，后续命令均为相对路径）
cd OpenInspectVision

# 1) 后端：独立虚拟环境 + 固定版本依赖
#    使用 PATH 中已有的 Python 3.12 启动器；若没有，确保 python 即为 3.12
$py312 = (Get-Command py -ErrorAction SilentlyContinue)
if ($py312) { & py -3.12 -m venv backend\.venv }
else        { python -m venv backend\.venv }   # 要求 python 为 3.12
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2) 模型权重（已通过许可证审核，下载后校验 SHA-256）
backend\.venv\Scripts\python.exe scripts\fetch_models.py

# 3) 前端
cd frontend
pnpm install --allow-build=esbuild
pnpm build
cd ..

# 4) Playwright 浏览器（仅 E2E 测试需要）
cd e2e; pnpm install
$env:PLAYWRIGHT_DOWNLOAD_HOST='https://registry.npmmirror.com/-/binary/playwright'
pnpm exec playwright install chromium; cd ..
```

> 网络提示：参考机器上 `files.pythonhosted.org` 极慢，因此 pip 使用阿里云镜像
> （`--index-url https://mirrors.aliyun.com/pypi/simple/`），npm 使用 `registry.npmmirror.com`；
> 无法访问 `huggingface.co` 时 `fetch_models.py` 会自动尝试 `hf-mirror.com`。

### 启动

```powershell
.\scripts\start.ps1              # 预检 + 必要时构建 + 启动，访问 http://127.0.0.1:8000
.\scripts\start.ps1 -Check       # 仅做预检（退出码 0 表示可运行）
.\scripts\start.ps1 -Port 8123   # 换端口；脚本绝不会终止其他进程
.\scripts\start.ps1 -Open        # 启动后自动打开浏览器
.\scripts\start.ps1 -Dev         # 后端 :8000 + Vite 热更新开发服务器 :5173
.\scripts\start.cmd              # cmd.exe 同一入口
```

脚本会先做预检（Python 版本、依赖包、数据目录、模型权重、端口占用），成功后打印本地访问地址以及
数据 / 模型 / 日志目录；按 Ctrl+C 正常停止。端口被占用时报告正在运行的实例地址，而不是杀掉进程。
启动失败时会写出 `artifacts/startup/start-<时间戳>.log` 诊断日志。脚本不会创建 Windows 服务、计划任务、
注册表项或开机启动项。

打开 **http://127.0.0.1:8000**：状态栏应显示 `api-connected · transport: local-api`，Live Vision 页头显示
`ssd-mobilenet-v1-coco`，Overview 页面的 *System health* 徽章为绿色。试用流程：

1. **Live Vision → Import image / video**（示例图片在 `assets/vision/samples_synthetic/`，示例视频在
   `assets/generated/demo-synthetic.mp4`）。
2. 点击 **Start processing** —— 实时出现带检测框的画面、目标列表、FPS 与延迟。
3. **Inspection → New task** → 选择输入源 → **Start** —— 产生带真实测量值的运行记录。
4. **Events** —— 真实推理产生的巡检事件，可确认、处理、标记误报。
5. **Models & Devices** —— 模型完整性（SHA-256 + 许可证）、数据库备份、基准测试。
6. **Reports** —— 单次巡检报告与 CSV / JSON 导出。

### 验证

```powershell
# 后端：127 项测试（视觉引擎 + SQLite + Phase 4 运行时加固）
backend\.venv\Scripts\python.exe -m pytest backend

# 前端：单元测试、类型检查、构建
cd frontend; pnpm exec vitest run; pnpm exec tsc -b; pnpm build; cd ..

# UI 端到端（需服务运行在 :8000）
cd e2e; pnpm exec playwright test console.spec.ts vision.spec.ts business.spec.ts operations.spec.ts; cd ..

# Phase 4 证据脚本
powershell -ExecutionPolicy Bypass -File scripts\verify_clean_env.ps1   # 独立环境部署，12 个步骤
powershell -ExecutionPolicy Bypass -File scripts\verify_offline.ps1     # 无边缘服务时的离线表现
backend\.venv\Scripts\python.exe scripts\inference_evidence.py        # 真实推理 → 事件持久化 → 导出
backend\.venv\Scripts\python.exe scripts\benchmark.py --label perf --seconds 1800 --loop  # 30 分钟性能
```

### 备份与恢复

- **UI**：Models & Devices → Database backup → **Back up now**
- **API**：`POST /api/v1/backups` 创建；`GET /api/v1/backups` 列出；`POST /api/v1/backups/restore`
  需带 `{"fileName": "...", "confirm": true}`

备份写入 `backend/data/backups/`，绝不覆盖已有文件。恢复需要显式确认，会先保留当前数据库的安全副本，
并在替换前校验候选文件的完整性；恢复后需重启服务。完整流程见 [docs/PERSISTENCE.md](docs/PERSISTENCE.md)。

## 目录结构

```
OpenInspectVision/
├─ frontend/      React 19 + TypeScript + Vite 6 + Tailwind 4 控制台
├─ backend/       FastAPI 边缘服务 + 视觉引擎 + SQLite 持久层（Python 3.12）
├─ assets/        示例图片（COCO val2017）与生成的示例视频
├─ e2e/           Playwright 功能验收与截图
├─ docs/          性能报告、阶段报告、截图、API 契约
├─ scripts/       启动、模型下载、示例视频生成、冒烟测试、性能基准
├─ MODEL_LICENSES.md        模型许可证审计
├─ THIRD_PARTY_LICENSES.md  第三方依赖与素材许可证清单
└─ LICENSE        MIT
```

## 架构（Phase 4）

```
浏览器（单一来源 http://127.0.0.1:8000）
  React 控制台 ─ REST /api/v1/*（统一 envelope）  +  WebSocket /ws/vision（真实推理帧）
        │
FastAPI 边缘服务（仅回环）
  REST 路由 · WS Hub（丢弃旧帧、重连回放）· 静态 UI
  BusinessRuntime（业务服务 · 事件监听器 · SQLite WAL）
  VisionRuntime
    SourceStore（校验后的图片/视频）
    VideoPipeline：生产者 ──► 有界队列（丢最旧）──► 消费者
                   解码        容量 1..64           预处理 → InferenceEngine（ORT）→ 后处理
                                                     → 标注 → 编码 → FrameResult ──► WS Hub
    InferenceEngine（ModelLoader · ExecutionProviderManager · InferenceMetrics）
      └─ ONNX Runtime · CPUExecutionProvider（CUDA 仅在真实可用时报告）
```

## 模型与许可证策略

只有**代码、权重、训练数据与依赖**全部通过审核的模型才会随产品分发（见
[MODEL_LICENSES.md](MODEL_LICENSES.md)）。内置模型为 Apache-2.0；**YOLO / Ultralytics 权重为 AGPL-3.0，
已明确拒绝**用于本 MIT 项目。若需使用其他 SSD/SSDLite ONNX 导出，放入 `backend/models/` 并在
`backend/openinspect/vision/catalog.py` 注册即可。

## 配置项

环境变量（均可选，前缀 `OIV_`）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `OIV_PORT` | `8000` | HTTP/WebSocket 端口（仅回环） |
| `OIV_MODELS_DIR` | `backend/models` | 模型权重目录 |
| `OIV_INFERENCE_THREADS` | `4` | ONNX Runtime 线程数（请参考性能报告：在部分 CPU 上线程数对性能影响极大） |
| `OIV_STREAM_CODEC` | `jpeg` | 推流帧编码（`jpeg`；`h264` 需配合下面的开关） |
| `OIV_ALLOW_GPL_CODECS` | 未设置 | 必须设为 `1` 才会启用 GPL 许可的 libx264 编码路径 |
| `OIV_LOG_LEVEL` | `INFO` | 日志级别（`DEBUG`…`ERROR`）；文件按 5 MiB × 5 轮转 |
| `OIV_DATABASE_PATH` | `<data_dir>/openinspect.db` | SQLite 数据库文件（必须位于项目目录内） |
| `OIV_EVENTS_MIN_CONFIDENCE` | `0.60` | 可写入巡检事件的最低检测置信度 |
| `OIV_EVENTS_MIN_INTERVAL_SEC` | `30` | 同一运行内同标签事件的去抖窗口 |
| `OIV_SEED_DEMO_DATA` | `0` | 在空数据库上写入演示数据（`provenance=simulation`） |

## 作者

**Lei Meng** —— [evangel2022@163.com](mailto:evangel2022@163.com)

## 许可证

代码：MIT（见 [LICENSE](LICENSE)）。第三方组件：[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。
模型：[MODEL_LICENSES.md](MODEL_LICENSES.md)。

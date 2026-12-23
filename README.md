<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/hero-zh-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/hero-zh-light.svg" />
  <img alt="伴学空间 Companion Space — 把自己的教材和课件带进一对一 AI 课堂，从没看懂的那一页开始。" src="docs/images/readme/hero-zh-light.svg" width="100%" />
</picture>

<br />

**[▶ 观看 86 秒宣传片《光的另一端》](https://johnson-durui.github.io/Companion-Space/film/?play=1)** · **[在线试课（免 Key）](https://johnson-durui.github.io/Companion-Space/demo/)** · **[下载示范课件](docs/demo/assets/lesson.pptx)** · **[本地运行](#本地快速启动)** · **[English](README.en.md)**

<br />

[![播放《光的另一端》86 秒双语宣传片：两人并肩站在云海之上的山脊，望向天文台与银河。](docs/film/light-zh.webp)](https://johnson-durui.github.io/Companion-Space/film/?play=1)

*点击封面播放 86 秒双语短片《光的另一端》（1080p / 720p · 含中英字幕与原创钢琴弦乐配乐），片尾 19 位原创 AI 导师同框登场。*

</div>

---

**伴学空间（Companion Space）** 是一款运行在个人电脑上的 **本地优先、单用户、开源（Apache-2.0）一对一 AI 课堂应用**。导入你自己的 PDF、PPTX、DOCX、Markdown、纯文本或题目截图，系统会生成可溯源原页的课程地图，由 **19 位原创动态 AI 导师** 陪你逐页讲课件、在白板上逐行推导、在沙箱实验台里亲手调参，再用 **FSRS 间隔复习** 把易错点真正记住。

---

## 宣传片与在线试课

### ✦ 86 秒双语短片《光的另一端》

> **「水里的铅笔，怎么像断了？」**
> 跟着这一个问题，从书桌走到一滴水、天文台星光与越洋海底光缆。片尾陆知行、初棠、青衡、虞晚瓷、雪川与纪明歌依次近景登场，随后镜头拉远，**19 位 AI 导师在照片墙上相聚**——**不管你想学什么，我们都陪着你。**

| 影片与片后体验 | 内容说明 | 直达入口 |
| :--- | :--- | :--- |
| **《光的另一端》正片** | 86 秒中英双语剪辑（`1080p` / `720p`），6 章节跳转：`铅笔 → 一滴水 → 星光 → 越洋 → 再画 → 导师` | [立即播放（中文）](https://johnson-durui.github.io/Companion-Space/film/?play=1) · [English](https://johnson-durui.github.io/Companion-Space/film/?lang=en&play=1) |
| **片后两项光学交互实验** | 跟纪明歌动手验证水中折射（`1.333 sin θ₁ = sin θ₂`），再跟雪川比对氢/氦/汞 NIST 谱线识别星光元素 | [动手试折射与光谱](https://johnson-durui.github.io/Companion-Space/film/#experiment) · [短片署名](https://johnson-durui.github.io/Companion-Space/film/#credits) |
| **原版热学短片《一杯水里的物理课》** | 38 秒原始热学课堂短片，从一杯冒热气的水引出动态平衡与负反馈 | [重看 38 秒热学短片](https://johnson-durui.github.io/Companion-Space/film/one-cup.html) |

### ✦ 免安装、免 API Key 在线试课

直接打开 [**浏览器互动示范课**](https://johnson-durui.github.io/Companion-Space/demo/)，无需安装环境、注册账号或填写 API Key。课堂讲解已预先生成，课件、参数白板、控温实验与随堂闯关均可亲自操作：

1. **逐页看课件**：进入《一杯水里的物理课》，点击「请老师讲这一页」，从杯底加热看到杯口散热，或切到「卡片精讲」逐条回看。配套 [6 页可编辑 PowerPoint](docs/demo/assets/lesson.pptx) 可直接下载修改问题、公式与讲者备注。
2. **调函数参数**：打开 [**阻尼函数白板**](https://johnson-durui.github.io/Companion-Space/demo/#board)，把「阻尼比」从 `0.30` 拖到 `1.00`，实时观察摆锤何时不再越过平衡位置。
3. **接手控温实验**：[**控温实验室**](https://johnson-durui.github.io/Companion-Space/demo/#game-world) 从 `76°C` 出发，试着把水温稳在 `42–62°C` 区间内连续保持三步，再完成 [**随堂概念配对与排错**](https://johnson-durui.github.io/Companion-Space/demo/#minigames)。
4. **切导师与换学科**：示范课支持在 [**7 位导师间实时切换并浏览 19 位全员画廊**](https://johnson-durui.github.io/Companion-Space/demo/#roster)；切到 [**机器人启蒙课**](https://johnson-durui.github.io/Companion-Space/demo/#robotics)，还可体验面向一年级的 40 分钟课堂（含 [15 个互动环节完整课程包](content/courses/robotics-intro-40min/README.md) 与 3 分钟速览模式）。

<details>
<summary>提示：怎样把控温实验的水温从 76°C 稳降到 56°C？</summary>

在「热负荷动态平衡台」导学关，连续点两次 **「微调散热风阀」**，再点两次 **「开启恒温补偿」**。温度变化序列为 **`76 → 68 → 60 → 58 → 56°C`**，最后三步均落在绿色安全带内。

按钮标着 `−12°C`，为什么第一步只降了 `8°C`？因为热源每步还会带来 `+4°C` 的自然升温。到了下一关，热源漂移更强，同样的操作序列就得重新推演。

</details>

---

## 核心学习体验

### 1. 19 位原创动态 AI 导师

内置 **19 位原创角色**，覆盖自然实验、文史脉络、费曼表达、数理推导、代码排错、考前冲刺与少儿启蒙等不同教学风格：

- **11 位 720p Flow HD 动态导师**：每位配备 27 个无缝闭环课堂动作槽位、实时口型图集与 7 张表情静图；其中 **陆知行、虞晚瓷、纪明歌、雪川** 4 位旗舰角色另配备轻量 13 层 2.5D 立体骨骼。
- **4 位 576p VP9 动态导师**（顾清晏、唐零、鹿眠、苏绯羽）：完整 27 槽动态循环与 7 张表情静图。
- **4 位 Apache-2.0 分层木偶导师**（团团、绒绒、星盾侠、滴答）：13 层轻量化矢量骨骼，低配轻薄本亦可流畅运行。
- **四档形象无感降级与自定义扩展**：按本机算力与无障碍偏好自动在 `静态表情` / `27 槽短片包` / `本地 GPU 实时流` / `云端实时流` 间平滑切换，也支持导入单图或通过 [`.tutorpack` 工具链](tools/tutorpack/README.md) 制作自己的导师。

[![伴学空间 19 位原创动态导师全员阵容](docs/images/all-19-tutors-roster.jpg)](docs/images/all-19-tutors-roster.jpg)

### 2. 把自己的资料变成 1v1 闭环课堂

连接任意模型后，在应用中进入 **「课程 → 新建课程 → 创建并导入资料」** 即可围绕自己的材料开课：

| 学习环节 | 你能做什么 |
| :--- | :--- |
| **梳理一门课** | 导入 `PDF`、`PPTX`、`DOCX`、`Markdown`、纯文本或图片；自动生成可回溯原页的[**课程地图**](docs/images/course-map-showcase.png)，导入历年真题后可查看考点频次与卷面权重。手边暂无资料？可直接导入内置 [**7 组 CC0 原创示范课**](content/sample-course/representative/README.md)（小学 / 初中 / 高中 / 四级 / 六级 / 雅思 / 法硕）。 |
| **听懂卡壳的那一步** | 选一位导师逐页讲[**课件**](docs/images/ppt-classroom-showcase.png)，或在[**交互白板**](docs/images/classroom-showcase.png)上跟着逐行推导；哪一行没跟上，直接点击 **「从这一行开始没跟上」** 局部拆解。 |
| **拆解难题与伴读** | 在[**「问一题」**](docs/images/solve-showcase.png)贴入题干或截图，系统先独立验算再分步启发；读讲义时可在[**「伴读」**](docs/images/reader-showcase.png)划选原文直接追问或顺手来一题。 |
| **把记忆留到考前** | 一键将课堂板书与教材摘录整理为[**课程笔记**](docs/images/notes-showcase.png)（支持导出 **Markdown** 与 **Anki**），易错点自动转为卡片，由 **FSRS** 算法在[**「今天」**](docs/images/today-showcase.png)排期到期复习与下一节课。 |

### 3. 五类可交互白板世界 × 五套视觉风格

课堂白板不只写公式，还能把抽象机理生成为运行在隔离沙箱内的可交互实验台，按 **导学 → 练习 → 变式 → 验收** 四拍推进，并内置确定性规则验算：

- **5 类互动原型**：`01 动态平衡 (system_balancer)` · `02 反馈通路 (flow_router)` · `03 样本分拣 (conveyor_triage)` · `04 空间拼合 (spatial_forge)` · `05 轨迹实验 (trajectory_lab)`
- **5 套一键切换风格**：`明快矢量` · `纸墨手绘` · `铜金仪表` · `暖意像素` · `剪纸剧场`

[![五类可交互白板世界与五套视觉风格总览](docs/images/game-world-5-styles.png)](docs/images/game-world-5-styles.png)

---

## 真实界面一览

| 逐页课件精讲 · Slide Walkthrough | 参数化函数白板 · Interactive Whiteboard |
| :---: | :---: |
| [![课堂中的导师、课件高亮与缩略图胶片带](docs/images/ppt-classroom-showcase.png)](docs/images/ppt-classroom-showcase.png) | [![纪明歌陪伴讲解振荡衰减实验台参数曲线](docs/images/classroom-showcase.png)](docs/images/classroom-showcase.png) |
| **沙箱控温实验台 · Playable World** | **随堂概念配对闯关 · In-Class Mini-Game** |
| [![三块联动仪表与规则验算 100/100 的动态平衡台](docs/images/game-world-showcase.png)](docs/images/game-world-showcase.png) | [![课堂概念连线配对与键盘快答](docs/images/minigames-showcase.png)](docs/images/minigames-showcase.png) |

<details>
<summary>展开更多本地界面：课程地图 · 问一题 · 「今天」复习面板 · 局域网手机课堂</summary>

| 课程地图与考情分析 | 问一题：独立验算与分步提示 |
| :---: | :---: |
| [![高等数学课程地图、先修链与真题占比](docs/images/course-map-showcase.png)](docs/images/course-map-showcase.png) | [![独立验算后的分步引导解题界面](docs/images/solve-showcase.png)](docs/images/solve-showcase.png) |
| **「今天」学习工作台与 FSRS 到期卡片** | **同一 Wi-Fi 下的局域网手机课堂（`--mobile`）** |
| [![雪川每日问候、待学课堂与 FSRS 到期复习卡片](docs/images/today-showcase.png)](docs/images/today-showcase.png) | [![手机课堂三联界面：听讲解、调函数、控温实验](docs/images/mobile-classroom-showcase.png)](docs/images/mobile-classroom-showcase.png) |

更多界面预览：[欢迎页](docs/images/welcome-showcase.png) · [AI 服务自动检测](docs/images/ai-connect-showcase.png) · [教材伴读](docs/images/reader-showcase.png) · [课程笔记与导出](docs/images/notes-showcase.png) · [手机配对页](docs/images/mobile-connect-showcase.png)

</details>

---

## 本地快速启动

> **版本提示**：要体验本页展示的 19 位导师与新版互动课堂，请直接从当前 `main` 分支源码启动。[Windows x64 便携版 v1.0.0](https://github.com/Johnson-Durui/Companion-Space/releases/tag/v1.0.0) 为早期发布版本（含 6 位导师），解压双击 `start.bat` 即可运行，但未包含后续的新增导师与课堂升级。

### 1. 从源码一键启动（Windows / macOS / Linux）

环境要求：**Git**、**Python 3.12+**、**Node.js 24+**。首次启动会联网安装依赖并构建前端；仓库内含课堂媒体素材，建议浅克隆加快下载：

```sh
git clone --depth 1 https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
```

| 操作系统 | 在仓库根目录执行 | 常用启动参数 |
| :--- | :--- | :--- |
| **Windows（PowerShell / CMD）** | `.\start.bat` | `--mirror cn`（清华源）· `--port 8001` · `--mobile` · `--offline` |
| **macOS / Linux** | `sh ./start.sh` | `--mirror cn`（清华源）· `--port 8001` · `--mobile` · `--no-browser` |

启动后浏览器打开 [`http://127.0.0.1:8000/`](http://127.0.0.1:8000/)，可先在[欢迎页](docs/images/welcome-showcase.png)点击 **「进入示范课」** 体验完整本地课堂。保持终端窗口运行，结束时按 `Ctrl+C`。

### 2. 接驳 AI 服务（三种方式自由组合）

在欢迎页或「设置」中打开[**「连接 AI 服务」**](docs/images/ai-connect-showcase.png)。**讲课、读资料、独立核题、图片识别、语音合成与语音识别均可分别指定不同模型**：

- **本机已登录 CLI（零 API Key）**：自动扫描并复用本机已登录的 **Codex、Claude Code、Gemini CLI、Copilot CLI 或 Antigravity**，并可自动组合跨模型独立核题（实际权限与额度取决于对应服务）。
- **本地推理模型**：启动 **Ollama** 或 **LM Studio** 并加载模型后，在设置中选择对应本地服务，搭配 Windows `--offline` 可离线使用。
- **云端 API**：选择服务商填入密钥后点击「保存并测试」（测试会发起真实请求，可能产生费用；密钥仅加密保存在本机 `vault.json`）。

> 若文字对话正常但截图识图失败，请检查「图片识别」角色是否绑定了支持视觉输入的模型。

### 3. Docker、手机课堂与可选本地 GPU 语音/形象

<details>
<summary>使用 Docker Compose 运行</summary>

在已安装 Docker Compose 的环境中，从仓库根目录运行，然后用这台电脑的浏览器打开 <http://127.0.0.1:8000>：

```sh
docker compose up --build -d
```

端口只发布在 `127.0.0.1`，别的设备打不开。根文件系统只读，学习数据保存在 `companion_data` 卷。容器用不了这台电脑上的 CLI 登录，也不支持手机上课。

CI 会在 Linux 上构建这个容器，并用浏览器上完样例课。Docker Desktop（Windows、macOS）没有自动检查：如果页面提示「请用本机浏览器打开伴学空间」，请在 `docker compose logs` 里找到被拒绝的地址，加到 `docker-compose.yml` 的 `COMPANION_LOCAL_PEERS`。

停止服务并保留数据：

```sh
docker compose down
```

</details>

<details>
<summary>手机局域网上课、Windows 离线模式与常用启动选项</summary>

- **同一 Wi-Fi 手机上课**：在可信局域网运行 `.\start.bat --mobile` 或 `sh ./start.sh --mobile`，按[配对页](docs/images/mobile-connect-showcase.png)提示连接[手机课堂](docs/images/mobile-classroom-showcase.png)。手机浏览器使用麦克风通常需要受信任 HTTPS（支持 `--tls-cert` / `--tls-key`），也可直接打字互动。
- **Windows 离线模式**：先联网完成首次依赖安装、前端构建与本地模型准备，之后运行 `.\start.bat --offline`（自动关闭外部联网服务与云端订阅）。
- **端口冲突与国内加速**：端口被占用时加 `--port 8001`；Python 依赖下载慢时加 `--mirror cn` 切换清华 PyPI 镜像。

</details>

<details>
<summary>可选本地 GPU 加速：神经语音克隆（Qwen3-TTS）与实时数字人（Ditto-TalkingHead）</summary>

如果你配备支持 CUDA 的 NVIDIA 显卡，可在本地独立运行以下开源 Sidecar（默认仅监听 `127.0.0.1`）：

- **本地神经语音合成（`127.0.0.1:8001`）**：
  - Windows 原生 CUDA 启动：`.\START-LOCAL-TTS.ps1`（基于 `Qwen/Qwen3-TTS-12Hz-0.6B-Base` 零样本音色克隆，支持 `-CachedOnly` 离线启动）。
- **本地实时动态形象驱动（`127.0.0.1:8090`）**：
  - Windows 原生 CUDA 启动：`.\START-LOCAL-AVATAR.ps1`（`Ditto-TalkingHead` FP16 CUDA-Graph 实时口型渲染），或在「设置 → 高级 / 视频形象」中按 [`sidecars/local-gpu-avatar/README.md`](sidecars/local-gpu-avatar/README.md) 联调自定义驱动；断开或显存不足时前端会在 1 秒内自动无感回退到内置短片包或静图。

</details>

---

## 系统架构与隐私边界

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/arch-zh-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/arch-zh-light.svg" />
  <img alt="伴学空间本地优先架构与数据边界示意图" src="docs/images/readme/arch-zh-light.svg" width="100%" />
</picture>

### 模块结构

- **前端应用与独立包**：[`apps/web/`](apps/web/)（React + Vite 单页应用），拆分为 [`packages/board/`](packages/board/)（交互白板与 5 类沙箱世界）、[`packages/avatar-engine/`](packages/avatar-engine/)（导师动作与口型渲染）和 [`packages/api-client/`](packages/api-client/)。
- **后端单进程服务**：[`services/api/`](services/api/)（FastAPI + SQLite，同时托管构建产物与本地素材），工具与扩展位于 [`tools/tutorpack/`](tools/tutorpack/README.md) 与 [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md)。

### 数据主权与诚实边界

- **本机存放与课程隔离**：课程资料、FSRS 复习记录与加密密钥库 `vault.json` 默认保存在 `storage/`（可用 `COMPANION_DATA_DIR` 更改目录），所有课程表均按 `space_id` 严格隔离。Windows 下关闭应用后可双击 [`课程备份与恢复.bat`](课程备份与恢复.bat) 打包备份（不含凭据库），跨平台亦可用 `python -m scripts.course_backup`。
- **零遥测与瞬态语音**：应用默认仅监听 `127.0.0.1:8000`，不含任何埋点或统计上报；实时麦克风 `16 kHz` 原始音频仅驻留内存、永不落盘。
- **课堂记录存在本机，可以删除**：老师说过的话、板书和提问会写入本机数据库，课堂才能中断后继续、课后回放；你的作答与批改结果保存为学习记录。在「课程记录」里可以随时删除一节课的课堂记录，小结、作答和掌握情况保留；删除课程时，AI 服务关于这门课的缓存回复一并删除。
- **老师的声音由你选**：选好之前，老师说的话不会离开这台电脑。微软在线语音最自然，每句话会发给微软转成声音；也可以用这台电脑上的声音，或只看字幕。AI 运行在本机时，默认用本机的声音。
- **模型选择决定数据去向**：使用云端 API 或联网 CLI 时，与当前提问相关的资料片段、题目、图片或语音会发往你配置的服务商。导入敏感资料前请核对各角色服务配置；AI 讲解亦可能出错，关键结论请回到教材原页核对。

延伸阅读：[隐私与数据说明](docs/privacy-and-data.md) · [安全模型](docs/security-model.md) · [教学与内容安全](docs/safety-policy.md) · [私下报告安全漏洞](SECURITY.md)

---

## 路线进展与开源协作

### 版本演进与开放方向

- **已发布基线（`v1.0.0`）**：单进程本地 1v1 课堂、6 位原创导师、课程地图、FSRS 复习与 Windows 便携打包。
- **当前 `main` 分支旗舰升级**：扩展至 **19 位原创导师**（11× 720p Flow HD，含 4 位 2.5D 立体骨骼 + 4× 576p 动态 + 4× Apache-2.0 木偶）、5 类沙箱可交互白板世界 × 5 套风格、双模式零后端在线示范课（物理控温 + 40 分钟机器人启蒙），以及 86 秒双语宣传片《光的另一端》与光学实验。
- **欢迎共同推进的方向**：社区自制 `.tutorpack` 导师角色、更多本地 GPU 语音与实时形象驱动适配器、跨学科原创 CC0 示范课包，以及界面与示范课的多语言适配。

[贡献指南](CONTRIBUTING.md) · [更新日志](CHANGELOG.md) · [提交 Issue](https://github.com/Johnson-Durui/Companion-Space/issues) · [CI 测试与构建](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml)

### 开源许可与素材署名

- **源代码** 采用 [**Apache-2.0**](LICENSE) 开源许可；部分学习流设计参考了 [DeepTutor](https://github.com/HKUDS/DeepTutor)。
- **媒体素材**：导师形象包含 AI 生成内容，视频片段、语音参考与短片配乐各自遵循独立的许可与署名条款（部分限制再分发或使用地区），详情请参阅 [**NOTICE**](NOTICE)、[**导师素材许可清单**](assets/avatars/LICENSES.md)、[**第三方声明**](assets/THIRD_PARTY_NOTICES.md) 及 [**短片制作与素材署名**](https://johnson-durui.github.io/Companion-Space/film/#credits)。

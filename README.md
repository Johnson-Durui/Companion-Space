<div align="center">

# Companion Space · 伴学空间

**只需一个 API Key，或直接使用本机订阅（Antigravity / Codex / Claude Code / Gemini CLI / Copilot CLI / Ollama）一键全搞定**

像打视频电话一样的本地二次元 AI 1v1 专属导师 —— 放入你的教材、PPT 课件、笔记和历年真题，在自己电脑上获得 **PPT 逐页智能精讲与无课件一键生成、Game-Anything 互动游戏世界（5 大原型 × 5 套画风 × 6 项确定性验算）、5 类可验证随堂小游戏、19 位内置动态导师（11 位 720p Flow HD 实时口型 [含 4 位 2.5D 分层骨骼] + 4 位 576p 动态 + 4 位分层木偶）、可溯源考情课程地图、参数化交互同步白板、「问一题」独立解题工坊、沉浸式教材伴读、积木笔记、七赛道专项训练与 FSRS 科学复习闭环**。

[简体中文](README.md) · [English](README.en.md) · [🚀 在线旗舰体验（PPT × 游戏世界）](https://johnson-durui.github.io/Companion-Space/) · [旗舰课堂三大突破](#旗舰课堂三大突破ppt-精讲--game-anything-游戏世界--5-类随堂小游戏) · [19 位全明星导师](#十九位内置原创导师11-位-720p-flow-hd--4-位-25d-骨骼--4-位-576p--4-位分层木偶) · [一个 Key 或本机订阅](#只需一个-api-key或本机订阅开箱即用) · [界面导览](#全站界面导览桌面与手机双端) · [手机适配版](#手机适配版同-wi-fi-扫码即用--pwa-主屏安装) · [快速开始](#快速开始) · [更新日志](CHANGELOG.md) · [安全与隐私](docs/privacy-and-data.md) · [素材授权](assets/avatars/LICENSES.md)

[![Live Demo](https://img.shields.io/badge/Live_Demo-PPT_×_Playable_Worlds_×_7_HD_Tutors-c4497a.svg)](https://johnson-durui.github.io/Companion-Space/)
[![CI](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml/badge.svg)](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Johnson-Durui/Companion-Space?label=release)](https://github.com/Johnson-Durui/Companion-Space/releases)
[![19 Tutors](https://img.shields.io/badge/Avatars-19_Tutors_·_11×720p_HD_+_4×2.5D_+_4_Puppets-3f66d8.svg)](#十九位内置原创导师11-位-720p-flow-hd--4-位-25d-骨骼--4-位-576p--4-位分层木偶)
[![Game-Anything](https://img.shields.io/badge/Game--Anything-5_Worlds_×_5_Styles_·_100%25_Verified-0d9488.svg)](#旗舰课堂三大突破ppt-精讲--game-anything-游戏世界--5-类随堂小游戏)
[![License](https://img.shields.io/badge/License-Apache--2.0-1f7a6e.svg)](LICENSE)

</div>

<p align="center">
  <img src="docs/images/hero-demo.webp" alt="Companion Space 旗舰实机演示：19 位全明星动态导师 → 本机订阅或单 Key 一键接入 → PPT 逐页聚光精讲 → Game-Anything 互动游戏世界与 5 类随堂小游戏 → 参数交互白板与手机视频通话课堂" width="960" />
</p>
<p align="center">
  🚀 <strong>零后端在线旗舰体验（GitHub Pages 直接打开）</strong>：
  <a href="https://johnson-durui.github.io/Companion-Space/"><strong>PPT 逐页精讲 × Game-Anything 互动游戏世界 × 7 位 720p 实时口型导师（内置切换 40 分钟机器人启蒙课）</strong></a>
  &nbsp;·&nbsp;
  🎬 <strong>v1.0.0 历史录像</strong>：
  <a href="https://github.com/Johnson-Durui/Companion-Space/releases/download/v1.0.0/Companion-Space-v1.0.0-demo.mp4"><strong>Companion-Space-v1.0.0-demo.mp4</strong></a>
</p>
<p align="center">
  <sub>无需安装与后端即可在浏览器直接试玩 PPT 精讲、5 套画风互动游戏世界、随堂小游戏与 7 位实时口型老师；本地启动应用后点击<b>「体验旗舰示范课（免配置）」</b>同样零密钥直接上手。</sub>
</p>

---

## 🚀 零后端在线体验：PPT 精讲 × 互动游戏世界 × 40 分钟机器人启蒙课

无需部署服务器或配置 API Key，打开浏览器即可通过 GitHub Pages 直达 **双模式交互式伴学课堂**（静态源码位于 [`docs/demo/`](docs/demo/index.html)，总包仅 ~11 MB，本地静态 HTTP 托管 `docs/` 也可完全离线打开）：

| 体验模式 | 内容亮点 | 交互与视听规格 |
| :--- | :--- | :--- |
| **模式 A（默认首屏）· 旗舰互动体验：PPT × 游戏世界** | 6 站浓缩体验 *《热力学平衡与负反馈调节》*：**① 5 页 16:9 PPT 逐页聚光精讲与缩略图胶片条**（支持「原页画质 / 卡片精讲」「课件精讲 / 课件+板书」「请老师讲这一页」）；**② 阻尼波形参数白板**（实时滑块与 3 组关键帧）；**③ 内嵌零依赖 Game-Anything 互动游戏世界**（可切换《热负荷动态平衡台》与《信号通路路由器》+ **5 套艺术画风一键换肤** + 悬停因果预览 + 误操作导师点拨）；**④ 双机制随堂小游戏**（概念配对 + 火眼找错）；**⑤ 19 位全明星导师试演台**；**⑥ 结课表现报告** | **7 位 720p Flow HD 实时口型导师随时热切**（含全新 Banana 3 旗舰 V2 **陆知行 / 虞晚瓷 / 纪明歌** + **初棠 / 雪川 / 岚玥 / 沈砚**），全站主题色实时联动，支持桌面与 `390×844` 手机端零溢出浏览 |
| **模式 B（顶栏一键切换）· 一年级机器人启蒙课（40 分钟完整课堂）** | 4 大模块、15 个完整互动环节（支持 **3 分钟精华速览** 切换）：真假机器人卡片、七门学科权重柱状图、可玩 **10×10 像素涂色实验**、**6×4 网格编程送波波回家（3 关含调试排错）**、未来机器人拼装、随堂快问快答、知识树、可编辑毕业证书与逐字讲稿抽屉 | 完整保留 **98 段真实神经语音**（`0.85x–1.5x` 倍速 + 离线 Web Speech 兜底），并同步解锁全部 **7 位实时口型导师**；配套讲义与题库位于 [`content/courses/robotics-intro-40min/`](content/courses/robotics-intro-40min/README.md) |

> **在本机试一节课**
>
> 启动后点击 **「体验旗舰示范课（免配置）」**，或打开 `/sample-lesson?track=flagship`。无需密钥就能跟着[《热力学平衡与负反馈调节》](content/sample-course/flagship-showcase/replay.json)翻看课件、调整阻尼曲线、操作动态平衡台和做概念配对。也可以用 `/sample-lesson?track=probability` 直达[概率原声课](content/sample-course/probability-basics/replay.json)。
>
> 示范课会在互动环节等你操作。点 **「本轮回顾」** 可以查看自己的作答、补做跳过的题，或回到某一题再试。手机上可在老师与白板之间切换。本轮记录只保留在当前页面，刷新、切课或从头播放会清空，不影响正式课程的掌握度和复习计划。

---

## 旗舰课堂三大突破：PPT 精讲 × Game-Anything 游戏世界 × 5 类随堂小游戏

大多数 AI 学习工具只是上下滚动的聊天框；**Companion Space** 把黑曜石 1v1 视频通话教室打造成「听得懂、看得清、能动手玩透」的交互实验舞台：

<table>
  <tr>
    <td width="50%">
      <img src="docs/images/ppt-classroom-showcase.png" alt="PPT 课件 1v1 同步精讲舞台：虞晚瓷 720p 动态导师配合 16:9 课件卡片、聚光要点高亮、底部缩略图胶片轨与一键发起游戏世界" />
      <p align="center"><sub><b>PPT 课件 1v1 同步精讲（&lt;SlideDeckStage&gt;）</b> — 实时 <code>&lt;slide_step&gt;</code> 聚光高亮、16:9 缩略图胶片轨、自由翻页点播「请老师讲这一页」与「原页/卡片」切换</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/game-world-showcase.png" alt="Game-Anything 互动游戏世界实机嵌入课堂白板：陆知行 720p 导师同步观察辅导，全中文 Canvas 动态平衡台支持 5 套画风切换与规则验算 100/100" />
      <p align="center"><sub><b>Game-Anything 互动游戏世界（Playable World）</b> — 把抽象知识点变成 100% 中文沙盒画布世界，支持因果悬停预览、误区实时导师点拨与自然语言「改一改」重塑</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/game-world-5-styles.png" alt="Game-Anything 5 大玩法原型与 5 套艺术画风全中文实机拼图：动态平衡台、流路节点网、传送分拣线、配比合成炉、轨迹实验室" />
      <p align="center"><sub><b>5 大仿真原型 × 5 套声明式艺术画风</b> — 明快矢量 / 纸墨手绘 / 霓虹仪表 / 暖意像素 / 剪纸剧场，秒切零重载，每关均过 6 项确定性规则验算（<code>100/100</code>）</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/minigames-showcase.png" alt="5 类可验证随堂互动小游戏实机课堂：纪明歌 720p 导师配合连击粒子与 150 ms 点赞微动作" />
      <p align="center"><sub><b>5 类确定性判分随堂小游戏</b> — 概念配对 / 步骤排序 / 分类归仓 / 火眼找错 / 快问快答，150 ms 触发导师点赞鼓掌与连击特效，直连 BKT + FSRS 掌握度</sub></p>
    </td>
  </tr>
</table>

### 1. PPT / PDF 课件上传、无课件 AI 生成与 `.pptx` 导出
- **深度解析与零外部依赖渲染**：拖入 `.pptx` 或课件 PDF，自动递归解析组合形状、层级要点、表格、配图与演讲者备注，本机确定性渲染 `1280×720` 16:9 原页预览图（无需安装 Office / LibreOffice）。
- **AI 逐页备课 & 无课件一键生成**：自动提炼每页教学目标、口语化讲解脉络、易错提醒与独立验算检查题；**没有现成 PPT 时，点「AI 生成教学课件」即可从教材/笔记编排 5–12 页教学幻灯片并导出标准 `.pptx`**。
- **可随时打断的同步幻灯片舞台**：支持 **「课件精讲 / 课件+板书 / 板书推导」** 三态切换、底部 16:9 缩略图胶片轨自由浏览、点击任意要点或页面发起 **「请老师讲这一页」**、**「把本页变成互动世界」** 或 **「本页随堂闯关」**。

### 2. Game-Anything 互动游戏世界（5 大仿真原型 × 5 套画风 × 6 项确定性验算）
- **沙盒双端确定性仿真内核**：运行于零外链 `<iframe sandbox="allow-scripts">` HTML5 Canvas 2D 舞台，Python（`game_world_kernel.py`）与 JS（`packages/board/game-world/`）共享位级一致的 PRNG 与状态哈希，**100% 全中文画布 HUD**，支持触控、鼠标直点与全键盘操作。
- **5 大跨学科仿真原型 × 5 套即时切换艺术画风**：

| 仿真原型 | 核心知识映射 | 默认角色与交互体验 |
| :--- | :--- | :--- |
| **动态平衡台（`system_balancer`）** | 反馈调节、稳态约束、供需/热力平衡 | `系统调控师` · 操控杠杆对抗自然漂移，将指标稳定在安全带内并防止过载跳闸 |
| **流路节点网（`flow_router`）** | 逻辑门、电路/信号传导、条件因果链 | `流路工程师` · 切换开关与过滤节点状态后发射信号脉冲，绕开短路陷阱 |
| **传送分拣线（`conveyor_triage`）** | 概念辨析、特征分类、高频混淆排雷 | `分拣专家` · 依据属性标签高速将知识件准确归入目标仓位 |
| **配比合成炉（`spatial_forge`）** | 化学计量、配方约束、多维线性组合 | `合成架构师` · 精确增减要素份数，使多轴向量精准命中目标配比 |
| **轨迹实验室（`trajectory_lab`）** | 抛体/函数曲线、双参调优、边界规避 | `轨迹实验员` · 调节双参数观察预测虚线，避开危险区命中目标环 |

- **严格防敷衍 6 项自动核验（`GameAnythingVerifier` · 规则验算 `100/100`）**：自动运行正确策略 vs 随机乱点 / 挂机 / 单键连点 / 误区策略对比消融，确保**只有真正懂知识规则才能通关**；游玩中悬停即看因果预测（`withoutNotifications`），触发误区瞬间推送实时 **导师点拨**，随时可用自然语言点击 **「改一改」** 重塑难度、场景或切换玩法原型。

### 3. 5 类确定性判分随堂小游戏（零 `eval` · 零答案泄露）
- 内置 **概念配对（`concept_match`）**、**步骤排序（`sequence_order`）**、**分类归仓（`bucket_sort`）**、**火眼找错（`spot_error`）** 与 **快问快答（`speed_blitz`）** 五大快练机制，支持 `1–9` / `A–F` / `Enter` 全键盘与手机触控。
- 优先从课程已核验题库 `< 10 ms` 零延迟组装，新题须经双盲 `MinigameVerifier` 复核，下发规格彻底剥离参考答案；后端纯 Python 判分在 **150 ms 内** 联动老师点赞/鼓掌/安抚短片、连击特效、合成音效与 BKT / FSRS 闭环。

---

## 十九位内置原创导师（11 位 720p Flow HD · 4 位 2.5D 骨骼 + 4 位 576p + 4 位分层木偶）

仓库内置 **19 位原创角色**（15 位二次元导师 + 4 位 Apache-2.0 分层木偶），全员拥有独立 WCAG 主题色、互异默认免费声线与全相位课堂编排（总计 **1,058 项**受管媒体资产 1:1 登记于 [`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md)）：

<p align="center">
  <img src="docs/images/all-19-tutors-roster.jpg" alt="Companion Space 十九位内置原创导师全明星阵容：顶行 4 位 720p Flow HD + 2.5D 骨骼旗舰（陆知行、虞晚瓷、纪明歌、雪川），中行 7 位 720p Flow HD（初棠、沈砚、岚玥、青衡、澜音、凌曜、夏星野），底行 4 位 576p 动态 + Banana 3 表情图（顾清晏、唐零、鹿眠、苏绯羽）与 4 位 Apache-2.0 分层木偶（团团、绒绒、星盾侠、滴答）" width="960" />
</p>

| 档位分类 | 导师名单 | 核心媒体与驱动配置 | 风格定位与默认声线 |
| :--- | :--- | :--- | :--- |
| **旗舰 720p Flow HD + 2.5D 立体骨骼（4 位）** | **陆知行** *(NEW V2)* · **虞晚瓷** *(NEW V2)* · **纪明歌** *(NEW V2)* · **雪川** | **27/27 `720×1280` H.264 `.mp4`** + 720p 实时口型图集 + **`rig25d/` 分层 2.5D 骨骼（`< 1 MB`）** + 7/7 表情图（后 3 位为 Banana 3 旗舰 V2） | 博物实验（严谨）/ 新中式雅致（类比）/ 思辨表达（直击）/ 清透星空（循循善诱）· 含 24 kHz 棚录干声 |
| **720p Flow HD 实时口型导师（7 位）** | **初棠** · **沈砚** · **岚玥** · **青衡** · **澜音** · **凌曜** · **夏星野** | **27/27 `720×1280` H.264 `.mp4`**（与旗舰共 **297 段** 720p 闭口循环短片）+ 720p 实时口型图集 + 7/7 表情图（凌曜/夏星野为 Banana 3 静图） | 鼓励伴学 / 策略直击 / 画面类比 / 儒雅推导 / 提分实战 / 护短竞赛 / 阳光元气 · 全配 24 kHz 干声 |
| **576p 全相位动态 + Banana 3 静图（4 位）** | **顾清晏** · **唐零** · **鹿眠** · **苏绯羽** | **27/27 `576×1024` VP9 `.webm`**（108 段）+ 实时口型追踪 + **7/7 全新 Banana 3 表情静图** + 24 kHz 干声 | 清贵框架 / 傲娇极客排雷 / 温软慢速陪跑 / 飒爽高效斩题 · 4 套二次元定制声线 |
| **Apache-2.0 轻量分层木偶（4 位）** | **团团** · **绒绒** · **星盾侠** · **滴答** | **13 层原创分层木偶**（`puppet.json` + 7 张 OpenAI 表情图，单包 `< 0.65 MB`），零显卡负担 | 毛绒熊猫 / 倾听兔兔 / 原创英雄 / LED 机器人（小学启蒙与超轻薄本友好）· 4 套柔和/元气免费声线 |

> **透明诚实的 AI 素材来源与许可边界**：
> - **Apache-2.0（可自由再分发，已注明 AI 生成）**：全部 **15 位**二次元导师锚点立绘、首批 6 位导师的 42 张 OpenAI 表情静图、全部 **4 位**原创分层木偶与 2 张天文台背景图。
> - **Google AI 条款（`allow_redistribution: false`，D19-free）**：11 位 720p Flow HD 导师的 **297 段** `720×1280` H.264 `.mp4` 短片与 720p 口型图集（Google Flow Omni 1.2 Flash 生成），以及 07–12 与 17–19 号导师的 **63 张** Nano Banana 3 表情静图。
> - **MiniMax H3 Community License Agreement（`allow_redistribution: false`，含 EU/UK/KR/US 地域限制与禁止模型训练条款）**：4 位 576p 导师的 **108 段** VP9 `.webm` 短片、对应口型图集与 **15 条** 24 kHz 棚录声音克隆干声参考（[`assets/avatars/voices/`](assets/avatars/voices/voices_manifest.json)）。
> - 完整逐文件清单见 [`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md) 与 [`assets/THIRD_PARTY_NOTICES.md`](assets/THIRD_PARTY_NOTICES.md)。使用 `scripts/build-portable.ps1 -ExcludeVideoClips` 可一键生成纯净 Apache-2.0 便携版，并支持从 `<数据目录>/avatar_packs/<tutor-id>/` 自动加载本地扩展角色包。

---

## 只需一个 API Key，或本机订阅，开箱即用

不必折腾一堆模型、语音和数字人服务 —— **讲课、读教材、PPT 备课、游戏世界生成与独立核题、拍题识图、19 位老师互异免费声线与全相位动态形象**，一条通道直接配齐：

| 接入方式 | 你只需要 | 立刻解锁的能力 |
| :--- | :--- | :--- |
| **方式 A · 6 项本机订阅一键扫描（0 API Key）** | 本机已登录的 **Antigravity**（`agy`）、**ChatGPT / Codex**（`codex`）、**Claude Code**（`claude`）、**Gemini CLI**（`gemini`）、**GitHub Copilot CLI**（`copilot`），或本机运行的 **Ollama / LM Studio / 本地 OpenAI 兼容服务** | **免填 API Key、免配地址**，向导内点 **「扫描本机可用 AI」** 自动探测登录态与模型列表，智能分配跨模型家族的独立核题角色，一站覆盖实时讲课、PPT/教材拆解、独立复核与识图。 |
| **方式 B · 一个 API Key 全包圆** | 填入 **1 个** 大模型 API Key（内置 **智谱 BigModel / 硅基流动 / DeepSeek / 阿里云百炼 / 火山方舟 / Kimi / OpenRouter / Google Gemini / OpenAI / Anthropic Claude** 预设，带「先用免费的」一键筛选与三步指引） | 一个密钥自动同时承担实时讲课、教材与 PPT 拆解、独立复核与识图；**内置 19 位老师互异免费神经声线，无需再配第二个声音模型或语音 Key**。 |
| **方式 C · 零配置旗舰示范课** | 什么都不用填，双击启动即可 | 欢迎页直接点 **「体验旗舰示范课（免配置）」**，零密钥体验 720p 导师热切、PPT 逐页聚光精讲、阻尼交互白板、Game-Anything 互动游戏世界与随堂小游戏。 |

> **语音输入同样按需零负担**：听老师讲话与打字互动零额外配置；需要对着麦克风说话时，可直接复用硅基流动免费在线识别（`SenseVoiceSmall`）或一键启用本机离线 **Sherpa-ONNX（SenseVoice）**，原始语音始终仅驻留内存。

---

## 从资料到提分的四步闭环 + 进阶学习工坊（Phase 1–4）

| 阶段 | 你做什么 | Companion Space 帮你完成什么 |
| :--- | :--- | :--- |
| **1. 读懂资料与考情** | 拖入 PDF、PPTX、DOCX、图片或 Markdown（教材 + 历年真题） | 五步准备向导自动拆解章节考点、对齐**教材原页出处**、统计真题考频与分值权重，通过 6 维轻访谈与客观题摸底生成**带大白话排课理由**的专属学习计划。 |
| **2. 候课热身与接通** | 在「今天」点 **开始上课**（先刷最多 5 张到期闪卡热身） | 切入黑曜石专注课堂（`<StageShell>`），左侧 **9:16 竖屏 27/27 纯视频老师**（`<TutorVideoBox>`）双 `<video>` 180 ms 丝滑交叉切换动作与实时口型，轻薄本零显卡负担。 |
| **3. 边讲边玩，随时打断** | 听老师语音精讲 PPT 课件或白板推导，随时按住说话 / 免提插嘴、翻看缩略图、拖动函数滑块，或启动互动游戏世界与随堂闯关 | 同步支持 **PPT 聚光精讲（`<slide_step>`）**、**Game-Anything 互动游戏世界**、**5 类确定性小游戏**、KaTeX 公式、逐行推导、**声明式参数化交互函数图（`<board_param>`）**、Mermaid 流程图、行级 **「从这一行开始没跟上」**、一键收进笔记与内存对话抽屉（`Shift+T`）。 |
| **4. 科学复习与长期记忆** | 完成随堂小题、每日到期复习卡、七赛道专项训练与课后「问一题」 | 判题后 **150 ms 内即时触发点赞 / 鼓掌 / 安抚微动作**；下课生成掌握度前后对比小结，自动排入 **FSRS 间隔记忆调度**、错题本与**可审计学习记忆**，实时追踪**预计已保住分值**与四态掌握度地图。 |

- **进阶学习工坊（借鉴 [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor)，严守单进程 SQLite 与课程强隔离）**：
  - **结构化树形检索 + 参数化交互白板（Phase 1）**：沿知识点前后置依赖与教材目录整页回源；函数图支持最多 4 组有界滑块与 8 组关键帧（`mathjs/number` AST 白名单安全求值，零 `eval`）。
  - **「问一题」双循环独立解题工坊（Phase 2）**：贴文字或手机直拍错题截图，强制 `ItemVerifier` 双轮独立验算后再分步引导（绝不提前剧透），支持任意步骤 **「这一步没跟上」** 细拆与真题同构变式巩固。
  - **「老师记住的你」可审计三层记忆（Phase 3）**：沉淀易错习惯与讲法偏好，**每条记忆均可点击溯源**到具体课堂或作答记录，随时置顶、手动修订或永久「忘掉这条」。
  - **沉浸式教材伴读 + 课程积木笔记（Phase 4）**：原页图/正文随时对照、划词即问与不泄密本页小测；积木笔记完整复用白板 11 类积木，支持严格只读 Diff 的 **「请老师补易错点」**、一键转 **FSRS 闪卡** 及 **Markdown / Anki TSV** 导出。

---

## 全站界面导览（桌面与手机双端）

所有截图均由升级后的真实本地应用视网膜级实机抓取，覆盖多位 720p 导师专属主题色：

<table>
  <tr>
    <td width="50%">
      <img src="docs/images/welcome-showcase.png" alt="初次见面引导页：清爽零噪音排版、七大赛道卡片与显眼的免配置旗舰示范课入口" />
      <p align="center"><sub><b>1. 初次见面与七大赛道起点</b> — 清爽直入目标，支持小学至法硕 7 条赛道，一键零密钥直达「体验旗舰示范课（PPT + 互动游戏）」</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/ai-connect-showcase.png" alt="一个 API Key 或 6 项本机订阅三步连接向导：支持一键扫描 Antigravity / Codex / Claude Code / Gemini CLI / Copilot CLI / Ollama" />
      <p align="center"><sub><b>2. 本机 6 项订阅自动扫描 &amp; 单 Key 向导</b> — 一键探测本机免密钥订阅，或任选 1 家预设（含免费额度筛选），能力摘要一目了然</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/characters-showcase.png" alt="19 位内置导师画廊：按全部/720p高清/2.5D立体/576p动态/分层木偶分段筛选，纯净无角标肖像阵列" />
      <p align="center"><sub><b>3. 19 位全明星导师分层画廊</b> — 分段筛选 <code>720p 高清 (11)</code> / <code>2.5D 立体 (4)</code> / <code>576p 动态 (4)</code> / <code>分层木偶 (4)</code>，悬停即播呼吸短片，支持单图秒建或导入 <code>.tutorpack</code></sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/audition-27-showcase.png" alt="720p Flow HD 27 槽动态短片与 7 张表情图试演页：展示 720×1280 规格、27 槽全相位课堂动作与表情静图试演" />
      <p align="center"><sub><b>4. 720p Flow HD 27 槽与 7 表情图试演台</b> — 逐槽点击试播 <code>720×1280</code> 全相位课堂短片与 7 张配准表情图，直观核验每种微表情</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/today-showcase.png" alt="「今天」个人伴学书桌：导师第一人称问候、今日主线课程与排课依据、到期复习卡与保分进度追踪" />
      <p align="center"><sub><b>5. 「今天」个人伴学书桌</b> — 导师第一人称问候、大白话排课依据、到期复习卡预览与考前预计保分进度</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/course-map-showcase.png" alt="可溯源考情课程地图：按章节或考试权重切换，展示真题频次、前后置依赖链与真实教材原页出处" />
      <p align="center"><sub><b>6. 可溯源考情课程地图</b> — 支持按章节 / 按考试权重切换，完整展示真题占比、前后置依赖链与真实教材原页出处</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/classroom-showcase.png" alt="一屏零滚动 1v1 课堂与参数化交互函数白板：9:16 720p 动态导师、逐行公式推导与实时滑块/关键帧阻尼波形图" />
      <p align="center"><sub><b>7. 一屏零滚动课堂与参数化交互白板</b> — 9:16 720p 导师实时语音讲解，右侧逐行推导与支持滑块/关键帧/<code>&lt;board_param&gt;</code> 联动的交互函数图</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/solve-showcase.png" alt="「问一题」双循环独立解题工坊：文字或拍题截图、双轮独立验算通过、分步引导与真题考点关联" />
      <p align="center"><sub><b>8. 「问一题」双循环独立解题工坊</b> — 贴题干或直拍错题，先独立验算再分步引导，支持行级拆步与真题同构变式巩固</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/notes-showcase.png" alt="课程积木笔记：交互参数化函数图积木、「请老师补易错点」只读建议、一键转 FSRS 闪卡与 Markdown / Anki 导出" />
      <p align="center"><sub><b>9. 课程积木笔记与只读建议 / Anki 导出</b> — 完整复用交互白板积木，支持只读 Diff 补易错点、一键转 FSRS 闪卡与 Markdown / Anki TSV 导出</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/reader-showcase.png" alt="沉浸式教材伴读与随堂小测：原页图与文字对照、考点考频徽标、划选即问与不泄密随堂小测" />
      <p align="center"><sub><b>10. 沉浸式教材伴读与随堂小测</b> — 原页对照、考点掌握度与真题考频标注、划选原文即问老师与随堂小测闭环</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/progress-showcase.png" alt="学习闭环图表与「老师记住的你」可审计记忆卡片：多周学习柱图、8 周日历、掌握度方格与可溯源记忆卡片" />
      <p align="center"><sub><b>11. 学习闭环图表与「老师记住的你」</b> — 无障碍 SVG 活跃曲线与四态掌握度方格，叠加可溯源、可置顶/修订/忘掉的长期记忆卡片</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/mobile-connect-showcase.png" alt="同 Wi-Fi 手机扫码安全配对页：内联 SVG 二维码、6 位一次性配对码、一键刷新与一键断开全部手机会话" />
      <p align="center"><sub><b>12. 同 Wi-Fi 手机扫码 / 6 位 PIN 安全配对</b> — 显式开启局域网模式后手机扫码直连，支持随时刷新配对码或一键撤销全部手机会话</sub></p>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <img src="docs/images/mobile-classroom-showcase.png" alt="手机端双模式视频通话课堂（390×844）：左机 9:16 竖屏 720p 导师搭配 PPT 精讲卡片，右机 Game-Anything 互动游戏世界搭配右上角可拖拽磁吸悬浮导师小窗" />
      <p align="center"><sub><b>13. 手机端双模式视频通话课堂（&lt; 768 px）</b> — 左：微信通话式 9:16 竖屏 720p 导师 + PPT 滑动精讲；右：完整白板与互动游戏世界 + 右上角默认避让、单指可拖拽四角磁吸 9:16 悬浮导师小窗</sub></p>
    </td>
  </tr>
</table>

---

## 手机适配版：同 Wi-Fi 扫码即用 + PWA 主屏安装

想躺在床上刷 FSRS 闪卡、用手机后置摄像头直接拍纸质错题，或者像打微信视频电话一样听老师讲 PPT、玩互动游戏世界？无需公网服务器与 App Store，电脑端显式开启局域网模式后同 Wi-Fi 扫码即用：

| 步骤 | 怎么做 | 安全与体验细节 |
| :--- | :--- | :--- |
| **1. 显式开启局域网模式** | Windows：`powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mobile`（或 `start.bat --mobile`）；macOS / Linux：`./start.sh --mobile` | **默认不带参数仍严格仅绑定 `127.0.0.1:8000`**；显式开启后仅允许同局域网 RFC1918 私有 IP / `.local` 与同源 Origin 访问，拦截公网暴露与 DNS Rebinding（请在防火墙放行 TCP `8000`）。 |
| **2. 扫码或 6 位 PIN 安全配对** | 在电脑端打开 **「设置 → 手机连接」**（`/settings/mobile`）扫码或输入 6 位一次性配对码 | 一次性 256-bit 扫码令牌（自动从地址栏清除）与 6 位 PIN（10 分钟有效、5 次输错限流、锁屏保险箱时拒绝配对）；电脑端随时 **一键断开全部手机会话**。 |
| **3. 添加到主屏幕（PWA 全屏）** | iOS Safari 分享 → **「添加到主屏幕」**；Android Chrome / Edge → **「安装应用」** | 支持 `standalone` 全屏显示、自动避让刘海与安全区、主题栏色随导师实时切换；Service Worker 仅缓存静态壳，**绝不缓存 `/api/*` 与认证数据**。 |

- **可拖拽四角磁吸 9:16 悬浮小窗**：白板模式下小窗默认停靠右上角避让坐标轴与标题，支持单指拖拽四角磁吸，轻点切回全屏老师；PPT 课件支持左右滑动翻页，游戏世界与 FSRS 闪卡全部满足 `≥ 44px` 触控热区且零水平溢出。
- **后置摄像头直拍错题**：在 **「问一题」** 中直接点 **「拍照问这题」** 调用后置相机，首屏直见题干与分步引导。

> **关于局域网 HTTP 麦克风权限的诚实说明**：受现代移动浏览器安全策略限制，在普通局域网 `http://<局域网IP>:8000` 下无法调用麦克风（`getUserMedia` 需安全上下文），此时**听老师语音讲解完全正常**，作答会流畅切换为打字或快捷点选。如需手机直开麦克风，启动时传入本机受信任证书（`-TlsCert` / `-TlsKey`）或前置 HTTPS 反向代理。

---

## 为什么它不是另一个“套壳聊天框”？

- **防幻觉「真教学」内核**：真题答案、备课检查题、小游戏与解题变式题均须通过独立求解复核，未核验题目绝不入库；Game-Anything 游戏世界必须通过 6 项自动化策略消融核验（`100/100`）；点击「看答案」或耗尽提示绝不虚增掌握度，仓库常驻 `scripts/check_no_fakes.py` 门禁。
- **桌面 + 手机双端零滚动课堂**：桌面端全相位一屏无滚动条（覆盖 `1280×585` 至宽屏三栏），支持并排与白板优先悬浮小窗及快捷键（`?`）；移动端原生双模式切换。
- **数据与密钥 100% 留在你本机**：默认仅监听回环地址 `127.0.0.1:8000`，SQLite 库、教材、学习记忆与加密凭据保险箱（`vault.json`）均存本机；原始语音与实时对话抽屉**仅驻留内存，绝不落盘或写日志**。

---

## 快速开始

> **在线 / 完全离线双档 & 课程 ZIP 备份**：Windows 双击 `start.bat` 进入标准在线档，运行 `start.bat --offline` 进入纯本机回环离线档；可从「课程」体验七赛道原创代表课或导入 40 分钟机器人启蒙课包（`content/courses/robotics-intro-40min/`）。关闭应用后双击 **`课程备份与恢复.bat`**（或 `COURSE-DATA.ps1`）即可整课打包、恢复或离线直开。

### 方式一：下载 Windows 免安装便携包（推荐学生 · 零环境配置）

1. 前往 [**GitHub Releases**](https://github.com/Johnson-Durui/Companion-Space/releases) 下载最新 Windows 便携包 ZIP（附 `.sha256` 校验，亦可运行 `scripts/build-portable.ps1` 或 `-ExcludeVideoClips` 自行构建）。
2. 解压后双击 **`start.bat`**，浏览器自动打开 `http://127.0.0.1:8000/welcome`。
3. **零配置 30 秒体验**：点 **「体验旗舰示范课（免配置）」**，直接体验 720p 导师热切、PPT 逐页聚光精讲、Game-Anything 动态平衡台与随堂小游戏。
4. **一键连上自己的模型**：点 **「扫描本机可用 AI」** 复用已登录的 6 项本机订阅（0 API Key）或填入 **1 个 API Key**，验证通过即可拖入教材或 PPT 开课。

### 方式二：从源码一键启动（开发者 / macOS / Linux）

需安装 **Python 3.12+** 与 **Node.js 24+**。首次启动自动创建 `.venv`、安装依赖并构建前端产物：

```powershell
# Windows (PowerShell 或直接双击 start.bat)
git clone https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
# 开启同 Wi-Fi 手机局域网扫码模式：
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mobile
# 中国大陆网络可使用清华 PyPI 镜像：
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mirror cn
```

```bash
# macOS / Linux
git clone https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
./start.sh
# 开启同 Wi-Fi 手机局域网扫码模式：
./start.sh --mobile
```

### 方式三：Docker Compose 单容器部署

```bash
docker compose up --build -d
curl http://127.0.0.1:8000/healthz
```

### 可选本地 GPU 与语音增强
- **本地 GPU 零样本语音克隆（Qwen3-TTS Sidecar）**：有 NVIDIA 独显时运行 `.\START-LOCAL-TTS.ps1`，基于内置 15 条 24 kHz 棚录干声实现 CUDA Graph 零样本复刻与口型遥测。
- **本地 GPU 实时口型驱动（Ditto-TalkingHead Sidecar）**：运行 `.\START-LOCAL-AVATAR.ps1` 启动 [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md)。
- **离线本地语音识别（Sherpa STT）**：`.venv/bin/python -m pip install -r services/api/requirements-local-stt.txt`（Windows 使用 `.venv\Scripts\python.exe`）。
- **自制 `.tutorpack` 27 槽动态角色包**：使用 [`tools/tutorpack/`](tools/tutorpack/README.md) CLI：
  ```bash
  python tools/tutorpack/cli.py validate assets/avatars/packs/tutor-luzhixing --strict --profile local_hd
  python tools/tutorpack/cli.py pack ./my-tutor-dir -o my-tutor.tutorpack
  ```

---

## 三档纯视频形象架构

| 档位 | 驱动模式 | 体验与适用场景 | 算力要求与费用 |
| :--- | :--- | :--- | :--- |
| **Tier 0 / Puppet** | 单图立绘 + 7 表情图 / 13 层木偶 / 2.5D 骨骼 | 拖入任意立绘秒建新老师，或选用 4 位 Apache-2.0 分层木偶 / 4 位 `rig25d/` 立体骨骼 | 任意浏览器 · 零费用 |
| **Tier 1（默认）** | 27 槽循环短片包（720p H.264 / 576p VP9） | 双 `<video>` 180 ms 无缝切换 + 720p 人脸追踪口型图集 + 150 ms 课堂微动作 | 任意核显轻薄本 · 零按分钟费用 |
| **Tier 2（进阶）** | 本地 GPU 实时驱动（Sidecar） | 通过 [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md) 挂载本机 LivePortrait / Ditto / MuseTalk | 本机独立显卡 · 零云端计费 |

---

## 系统架构与目录结构

```mermaid
flowchart LR
  subgraph Local["本机回环 (127.0.0.1:8000)"]
    UI["React 19 书桌与黑曜石舞台\n(19 导师 TutorVideoBox + PPT 精讲 / Game-Anything 游戏世界 / 5 小游戏 / 参数白板)"]
    API["FastAPI 单进程后端\n(树形检索 · 独立复核 · Game-Anything 验算 · 实时课堂 WS · 三层记忆 · FSRS)"]
    DB[("SQLite v16 + storage/\n(space_id 强隔离 + 加密 vault.json)")]
    UI <-->|"REST + 单次票据 WS"| API
    API <--> DB
  end

  subgraph OptionalLocal["本机可选组件 (127.0.0.1)"]
    Sidecar["Tier 2 本地 GPU Sidecar\n(TSVA / TSVF 实时音画桥)"]
    VoiceLocal["Qwen3-TTS 零样本语音 /\nSherpa 离线 STT / GPT-SoVITS"]
  end

  Providers["1 个 API Key 或 6 项本机订阅\n(Antigravity / Codex / Claude Code / Gemini CLI / Copilot CLI / Ollama / 智谱 / 硅基流动 / DeepSeek)"]

  API <-->|"可选回环桥接"| Sidecar
  API <-->|"可选本机语音"| VoiceLocal
  API -->|"仅按需发送当前请求"| Providers
```

```text
Companion-Space/
├── apps/web/                     # React 19 + TypeScript + Tailwind v4 前端（书桌/专注/黑曜石舞台、19 导师画廊、PPT 舞台、问一题、伴读、笔记、七赛道专项）
├── packages/
│   ├── avatar-engine/            # <TutorVideoBox> 27 槽编排器、720p 人脸追踪口型合成器、分层木偶与 2.5D 骨骼引擎
│   ├── board/                    # 同步白板（SlideBlock、5 类小游戏、game-world/ Game-Anything 沙盒引擎与 5 套画风、KaTeX、参数函数图、Mermaid）
│   └── api-client/               # 基于 OpenAPI 自动生成的类型安全接口客户端
├── services/
│   ├── api/                      # FastAPI 单进程后端（SQLite v16、6 项本机 AI 扫描、PPT 解析生成、game_world_{builder,kernel,verifier}.py、小游戏判分、FSRS）
│   └── tts/                      # 本地 GPU 零样本神经语音侧车（Qwen3-TTS CUDA Graph + 24 MiB 缓存）
├── libs/
│   ├── prompts/v3/               # 教学、PPT/资料分析、Game-Anything 生成/重塑、解题复核、记忆提炼、伴读与笔记建议提示词
│   └── schemas/                  # 单一数据源 tutor_media_catalog.json（27 槽短片 + 720p HD 预算 + 7 表情图规范）
├── assets/avatars/
│   ├── portraits/                # 19 位原创 9:16 锚点原画（1080×1920 WebP，含 3 位 Banana 3 旗舰 V2）
│   ├── packs/                    # 19 套完整角色包（11×720p Flow HD [含 4×rig25d/] + 4×576p VP9 + 4×Apache-2.0 分层木偶）
│   └── voices/                   # 15 条归一化 24 kHz 棚录声音克隆参考干声 WAV + 清单
├── content/
│   ├── characters/               # 19 位内置导师人设、WCAG 主题色与互异声线配置
│   ├── courses/robotics-intro-40min/ # 《一年级机器人启蒙课》40 分钟讲义、16 题题库与提词卡
│   ├── sample-course/            # flagship-showcase/ 旗舰示范课（PPT + 游戏世界 + 小游戏）、probability-basics/ 原声示范课与七赛道代表课
│   └── tracks/                   # 七赛道权重、评分细则与里程碑激励配置
├── docs/
│   ├── index.html & demo/        # GitHub Pages 双模式零后端在线体验（PPT × 游戏世界旗舰体验 + 40 分钟机器人启蒙课）
│   └── images/ & *.md            # 19 张实机展示图、隐私边界、安全模型与教学诚信红线
├── tools/                        # .tutorpack 制作/口型提取/校验 CLI 与分层木偶 / 2.5D 骨骼构建工具
├── sidecars/local-gpu-avatar/    # 本地 GPU 实时驱动服务端（Ditto-TalkingHead PyTorch CUDA）
└── start.ps1 / start.bat / start.sh # 一键启动（标准在线、--offline 离线、--mobile 局域网扫码）
```

---

## 隐私安全与工程红线

- **默认仅绑定本机回环**：服务默认仅监听 `127.0.0.1:8000`，配套浏览器会话令牌、Origin/CSRF 校验与单次 WebSocket 票据；仅在显式开启 `-Mobile` / `--mobile` 时开放同 Wi-Fi RFC1918 / `.local` 访问并强制一次性 QR / 6 位 PIN 配对。详见 [安全模型](docs/security-model.md)。
- **数据完全可控**：课程 SQLite 库、上传讲义、学习记忆与加密凭据保存于 `storage/`（支持 `COMPANION_DATA_DIR` 自定义与主密码锁）；原始语音与实时对话抽屉绝不落盘。详见 [隐私与数据处理](docs/privacy-and-data.md) 与 [教学与内容安全准则](docs/safety-policy.md)。

---

## 开源协议与致谢

- 本仓库全部源码以 **Apache-2.0** 协议开源；15 位二次元导师立绘、首批 6 位导师的 42 张 OpenAI 表情图、4 位原创分层木偶与 2 张背景图按 **Apache-2.0** 提供（已披露 AI 生成）；11 位 720p Flow HD 导师的 297 段 H.264 `.mp4` 短片、720p 口型图集及 63 张 Nano Banana 3 表情静图遵循 **Google AI 条款**（`allow_redistribution: false`）；4 位 576p 导师的 108 段 VP9 `.webm` 短片、对应口型图集与 15 条 24 kHz 干声参考受 **MiniMax H3 Community License Agreement**（含 EU/UK/KR/US 地域限制、禁止用于模型训练、`allow_redistribution: false`）约束。完整声明见 [LICENSE](LICENSE)、[NOTICE](NOTICE)、[`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md) 与 [`assets/THIRD_PARTY_NOTICES.md`](assets/THIRD_PARTY_NOTICES.md)。
- 进阶学习工坊（Phase 1–4）架构思路参考自开源项目 [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor)（Apache-2.0），特此致谢。
- 欢迎提交 [Issue](https://github.com/Johnson-Durui/Companion-Space/issues) 与 Pull Request（详见 [贡献指南](CONTRIBUTING.md)；反馈问题时请勿附带真实 API Key、`vault.json` 或受版权保护的私人教材）。

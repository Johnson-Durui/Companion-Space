<div align="center">

# Companion Space · 伴学空间

**只需一个 API Key，或直接使用本机订阅（Antigravity / Codex / Claude Code / Gemini CLI / Copilot CLI / Ollama）一键全搞定**

像打视频电话一样的本地二次元 AI 1v1 专属导师 —— 放入你的教材、PPT 课件、笔记和历年真题，在自己电脑上获得**可溯源考情课程地图、PPT 逐页智能讲授与无课件自动生成、5 类可验证课堂互动小游戏、16 位内置动态导师（含 4 位 720p Flow HD 实时口型导师 + 8 位 576p 动态导师 + 4 位轻量分层木偶）、参数化交互同步白板、「问一题」独立解题工坊、沉浸式教材伴读、积木笔记、七赛道专项训练与 FSRS 科学复习闭环**。

[简体中文](README.md) · [English](README.en.md) · [🚀 40分钟机器人启蒙课在线体验](https://johnson-durui.github.io/Companion-Space/) · [一个 Key 或本机订阅](#只需一个-api-key或本机订阅开箱即用) · [16 位内置导师](#十六位内置导师4-位-720p-flow-hd--8-位-576p-动态--4-位分层木偶) · [进阶工坊](#进阶学习工坊deeptutor-参考融合--phase-14) · [手机适配版](#手机适配版同-wi-fi-扫码即用--pwa-主屏安装) · [快速开始](#快速开始) · [更新日志](CHANGELOG.md) · [安全与隐私](docs/privacy-and-data.md) · [素材授权](assets/avatars/LICENSES.md) · [参与贡献](CONTRIBUTING.md)

[![Live Demo](https://img.shields.io/badge/Live_Demo-40%E5%88%86%E9%92%9F%E6%9C%BA%E5%99%A8%E4%BA%BA%E5%90%AF%E8%92%99%E8%AF%BE-c4497a.svg)](https://johnson-durui.github.io/Companion-Space/)
[![CI](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml/badge.svg)](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Johnson-Durui/Companion-Space?label=release)](https://github.com/Johnson-Durui/Companion-Space/releases)
[![One-Key / Local Sub](https://img.shields.io/badge/Setup-1_API_Key_or_Local_Subscription-0d9488.svg)](#只需一个-api-key或本机订阅开箱即用)
[![16 Tutors](https://img.shields.io/badge/Avatars-16_Tutors_·_4_Flow_HD_720p_+_8_576p_+_4_Puppets-3f66d8.svg)](#十六位内置导师4-位-720p-flow-hd--8-位-576p-动态--4-位分层木偶)
[![Mobile PWA](https://img.shields.io/badge/Mobile-Same_Wi--Fi_QR_·_PWA-2563eb.svg)](#手机适配版同-wi-fi-扫码即用--pwa-主屏安装)
[![License](https://img.shields.io/badge/License-Apache--2.0-1f7a6e.svg)](LICENSE)
[![Local-First](https://img.shields.io/badge/Local--First-127.0.0.1-17625a.svg)](#隐私安全与工程红线)

</div>

<p align="center">
  <img src="docs/images/hero-demo.webp" alt="Companion Space 实机演示：一个 API Key 或本机订阅一键接入 → 16 位动态导师 → 参数化交互函数白板 1v1 课堂 → 问一题 / 教材伴读 / 积木笔记 / 老师记住的你" width="960" />
</p>
<p align="center">
  🚀 <strong>零后端在线互动体验（GitHub Pages 直接打开）</strong>：
  <a href="https://johnson-durui.github.io/Companion-Space/"><strong>一年级机器人启蒙课 · 40 分钟交互课堂（含 3 分钟速览与 4 位 Flow HD 实时口型老师）</strong></a>
  &nbsp;·&nbsp;
  🎬 <strong>v1.0.0 全功能实机录像</strong>：
  <a href="https://github.com/Johnson-Durui/Companion-Space/releases/download/v1.0.0/Companion-Space-v1.0.0-demo.mp4"><strong>Companion-Space-v1.0.0-demo.mp4</strong></a>
</p>
<p align="center">
  <sub>无需安装即可在浏览器直接体验 40 分钟机器人启蒙课；本地启动应用后也可免配置点<b>「先看一节示例课（不用配置）」</b>试听，或连上本机订阅 / 1 个 API Key / 全离线模式围绕你自己的教材与真题 1v1 开课。</sub>
</p>

---

## 🚀 在线互动体验：一年级机器人启蒙课（40 分钟零后端课堂）

无需部署后端或配置 API Key，打开浏览器即可通过 GitHub Pages 体验由伴学空间 AI 导师授课的完整 **《一年级机器人启蒙课》**：

- **在线地址**：[**https://johnson-durui.github.io/Companion-Space/**](https://johnson-durui.github.io/Companion-Space/)（静态源码位于 [`docs/demo/`](docs/demo/index.html)，本地任意静态 HTTP 服务器托管 `docs/` 即可离线打开）
- **双模式课堂与 15 站时间轴**：支持 **「40 分钟完整课堂」**（4 大模块、15 个互动环节、进度条自由跳转）与 **「3 分钟精华速览」**（6 站核心亮点）一键切换。
- **4 位 Flow HD 实时口型老师随切**：内嵌 **初棠 / 雪川 / 岚玥 / 沈砚** 4 位 Flow HD 动态角色与专属主题色，配合实时 `<canvas>` 口型贴图驱动与 **98 段真实神经语音**（支持静音、`0.85x–1.5x` 调速及离线 Web Speech 兜底）。
- **可动手的互动实验与随堂测验**：涵盖真假机器人辨别、七门学科权重柱状图、可玩 **10×10 像素涂色实验**、**6×4 网格编程送波波回家（3 关含调试排错）**、未来机器人拼装、随堂快问快答、成长知识树、可编辑《小小机器人工程师》毕业证书与教师逐字稿/讲台提词卡抽屉。
- **配套完整课程包**：[`content/courses/robotics-intro-40min/`](content/courses/robotics-intro-40min/README.md) 收录了完整讲义（`textbook.md`）、16 题随堂题库（`quiz-bank.md`）、1 页讲台提词卡（`cue-card.md`）与结构清单（`course.json`），可直接拖入本地 Companion Space 进行一对一实时 AI 伴学与追问。

---

## 只需一个 API Key，或本机订阅，开箱即用

不必折腾一堆模型、语音和数字人服务 —— **讲课、读教材、独立核题、拍题识图、6 位老师互异语音与 27/27 动态形象**，一条通道直接配齐：

| 接入方式 | 你只需要 | 立刻解锁的能力 |
| :--- | :--- | :--- |
| **方式 A · 本机订阅与本地环境一键扫描（0 API Key）** | 本机已登录的 **Antigravity**（`agy`）、**ChatGPT / Codex**（`codex`）、**Claude Code**（`claude`）、**Gemini CLI**（`gemini`）、**GitHub Copilot CLI**（`copilot`），或本机运行的 **Ollama / LM Studio / 本地 OpenAI 兼容服务** | **免填 API Key、免配地址**，向导内点 **「扫描本机可用 AI」** 自动探测登录态与模型列表，智能分配跨模型家族的独立核题角色，一站覆盖实时讲课、课件与教材拆解、独立复核与识图。 |
| **方式 B · 一个 API Key 全包圆** | 填入 **1 个** 大模型 API Key（内置 **智谱 BigModel / 硅基流动 / DeepSeek / 阿里云百炼 / 火山方舟 / Kimi / OpenRouter / Google Gemini / OpenAI / Anthropic Claude** 预设，带「先用免费的」一键筛选与三步拿密钥指引） | 一个密钥自动同时承担实时讲课、教材拆解、独立复核与识图；**内置 6 位老师互异免费 Edge 神经声线，无需再配第二个声音模型或语音 Key**。 |
| **方式 C · 零配置 30 秒试听** | 什么都不用填，双击启动即可 | 欢迎页直接点 **「先看一节示例课（不用配置）」**，立刻体验动态老师讲课、同步公式板书、选项分支反馈与课后小结。 |

> **语音与高级扩展同样按需零负担**：听老师讲话与打字互动零额外配置；需要对着麦克风说话时，可直接复用硅基流动免费在线识别（`SenseVoiceSmall`）或一键启用本机离线 **Sherpa-ONNX（SenseVoice）**，原始语音始终仅驻留内存。

---

## 从资料到提分的四步闭环

大多数 AI 学习工具只是一个上下滚动的聊天框；而直接塞进浏览器的 3D VRM 渲染器又吃显卡、动作僵硬。**Companion Space** 把整个备考过程做成了一张安静的「个人书桌」与一间沉浸式「1v1 视频通话教室」：

| 阶段 | 你做什么 | Companion Space 帮你完成什么 |
| :--- | :--- | :--- |
| **1. 读懂资料与考情** | 拖入 PDF、PPTX、DOCX、图片或 Markdown（教材 + 历年真题） | 五步准备向导自动拆解章节考点、对齐**教材原页出处**、统计真题考频与分值权重，通过 6 维轻访谈与客观题摸底生成**带大白话排课理由**的专属学习计划。 |
| **2. 候课热身与接通** | 在「今天」点 **开始上课**（先刷最多 5 张到期闪卡热身） | 切入黑曜石专注课堂（`<StageShell>`），左侧 **9:16 竖屏 27/27 满配纯视频老师**（`<TutorVideoBox>`）双 `<video>` 180 ms 丝滑交叉切换动作，轻薄本零显卡负担。 |
| **3. 边讲边写，随时打断** | 听老师语音精讲 PPT 课件或白板推导，随时按住说话 / 免提插嘴、自由翻看幻灯片缩略图、拖动函数图滑块，或发起课堂互动小游戏 | 支持 **PPT 课件同步翻页与逐条聚光高亮（`<slide_step>`）**、KaTeX 公式、逐行推导、**声明式参数化交互函数图**、Mermaid 流程图与 **5 类确定性判分课堂小游戏**；支持行级 **「从这一行开始没跟上」**、按页点播 **「请老师讲这一页」**、一键收进笔记与内存对话记录抽屉（`Shift+T`）。 |
| **4. 科学复习与长期记忆** | 完成随堂小题、每日到期复习卡、限时模考与课后「问一题」 | 判题后 **150 ms 内即时触发点赞 / 鼓掌 / 安抚微动作**；下课生成掌握度前后对比小结，自动排入 **FSRS 间隔记忆调度**、错题本与**可审计学习记忆**，实时追踪**预计已保住分值**与四态掌握度地图。 |

---

## PPT 课件一对一精讲与 5 类课堂互动小游戏

无论手头有没有现成课件，老师都能把枯燥的单向讲授变成随时可打断、可动手闯关的 1v1 互动课堂：

- **PPT / PDF 课件上传、无课件 AI 生成与 `.pptx` 导出**：
  - **结构化深度解析**：支持在课程「资料」页、候课厅或课堂内随时拖入 `.pptx` 或课件 PDF，自动递归提取组合形状、层级要点、表格、内嵌配图与演讲者备注，并由本机确定性渲染 16:9 高清原页预览图（零外部办公软件依赖）。
  - **AI 逐页备课拆解 & 无课件自动生成**：对上传课件自动拆解每页教学目标、口语化讲解脉络、核心结论、易错提醒与经独立盲解核验的随堂检查题；**没有现成 PPT 时，点「AI 生成教学课件」即可根据教材与考点自动编排 5–12 页教学幻灯片，并支持一键导出标准 `.pptx` 文件**。
  - **1v1 课堂幻灯片同步舞台（`<SlideDeckStage>`）**：老师讲课通过 `<slide_step>` 自动翻页并逐条高亮当前要点（支持原页画面 `spotlight_bbox` 框选与要点卡片切换）；你可随时切到其他页自由预览、点 **「请老师讲这一页」** 或 **「围绕本页提问」**，也可在 **「课件精讲 / 课件+板书 / 板书推导」** 三种视图间无缝切换。
- **5 类可验证课堂互动小游戏（零 `eval` · 纯代码确定性判分）**：
  - 内置 **概念配对（`concept_match`）**、**步骤排序（`sequence_order`）**、**分类归仓（`bucket_sort`）**、**慧眼找茬（`spot_error`）** 与 **快问快答（`speed_blitz`）** 五大跨学科通用机制，支持鼠标点按、手机触控与全键盘快捷键（`1–9`、`A–F`、`Enter`、`Backspace`）。
  - **题源严苛核验，绝不剧透答案**：优先从课程已核验题库（按当前知识点或当前 PPT 页码过滤）`< 10 ms` 零延迟组装并打乱顺序；题库不足时由模型生成并经独立 `checker` 双盲验算一致后才落库，前端下发规格彻底剥离参考答案。
  - **150 ms 即时反馈与真实掌握度闭环**：每一步作答由后端纯 Python 判分，即时触发老师欢呼/点赞/鼓励微动作、连击特效与合成短音效；仅首轮无提示净对按标准权重计入 BKT 掌握度，失误自动排入 FSRS 复习闪卡并发放确定性里程碑经验。

---

## 进阶学习工坊（DeepTutor 参考融合 · Phase 1–4）

借鉴 [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor)（Apache-2.0）的长板设计，严守本仓单进程 FastAPI + SQLite、课程强隔离（`space_id`）与零外部图数据库约束，新增四套完整闭环能力：

- **结构化树形检索 + 参数化交互函数白板（Phase 1）**：
  - 沿知识点 1-hop 前置/后继依赖、教材章节树与全文索引整页回源（附章节名与原页图），跨章节自由追问时按需触发带缓存的目录路由并严格校验归属课程，避免断章取义与跨课幻觉。
  - 白板函数图支持**声明式数值参数（滑块）与预设关键帧**，基于 `mathjs/number` AST 白名单安全求值（零 `eval`）；实时课堂支持 `<board_param>` 随老师讲解同步调参，学生也可随时动手拖动滑块、切换关键帧或一键恢复默认。
- **「问一题」双循环独立解题工坊（Phase 2）**：
  - 支持直接贴入文字/公式题干或上传 8 MB 以内错题截图（JPG/PNG/WebP 识图），自动关联本课考点、当前掌握度与历史易错点。
  - **先独立验算，再分步引导**：强制调用 `ItemVerifier` 双轮验算并生成分步讲题蓝图，展开完整解法前绝不剧透答案；若验算存在分歧则诚实标注分歧、仅协同梳理思路且不写掌握度。
  - **行级拆步 + 真题同构仿写**：展开解法后可点任意一步 **「这一步没跟上」** 拆成 2–4 个更细小步；可仿照非模考保留真题生成**经独立复核**的同考点变式题巩固（看过原解法后按折减证据计入 BKT 掌握度，答错自动进入复习队列）。
- **「老师记住的你」可审计三层学习记忆（Phase 3）**：
  - 自动从课后小结、问一题与教材伴读中沉淀轻量结构化轨迹（绝不落盘原始音频与闲聊长日志），提炼课程易错习惯、讲法偏好与跨课程学习档案。
  - **每条记忆都可点击溯源**到具体课堂回放、问一题或作答记录（无实证或跨课引用自动丢弃）；你在课程进度页和「设置 → 我」里拥有完整主权 —— 随时**置顶、手动修订或一键「忘掉这条」**（忘掉后永久移出后续讲课与排课上下文）。
- **沉浸式教材伴读 + 课程积木笔记（Phase 4）**：
  - **教材伴读**：原页图 / 文字版随时对照，同页展示本页考点掌握度与真题考频徽标；支持划选任意段落向老师发问、语音朗读、一键收进笔记与不泄密的本页随堂小测（直接进入 BKT 与错题闭环）。
  - **课程积木笔记**：完整复用白板 11 类积木（含公式、推导步骤、参数化交互函数图、流程图、易错提示等），课堂白板、教材伴读与「问一题」均可一键 **「收进笔记」**；支持**严格只读不改库的「请老师补易错点」Diff 建议**（点「采纳插入」才写入）、任意积木一键转为 **FSRS 复习闪卡**，以及带原页引用的 **Markdown（`.md`）与 Anki TSV（`.tsv`）导出**。

---

## 手机适配版：同 Wi-Fi 扫码即用 + PWA 主屏安装

想躺在床上刷 FSRS 闪卡、用手机后置摄像头直接拍纸质错题，或者像打微信视频电话一样听老师讲课？无需公网服务器、无需安装独立 App，电脑本机服务显式开启局域网模式后，手机连上同一 Wi-Fi 扫码即用：

| 步骤 | 怎么做 | 安全与体验细节 |
| :--- | :--- | :--- |
| **1. 显式开启局域网模式** | Windows 运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mobile`（或 `start.bat --mobile`）；macOS / Linux 运行 `./start.sh --mobile` | **默认不带参数仍严格仅绑定 `127.0.0.1:8000`**；显式开启后仅允许同局域网 RFC1918 私有 IP / `.local` 与同源 Origin 访问，拦截公网暴露与 DNS Rebinding（请在防火墙放行 TCP `8000`）。 |
| **2. 扫码或 6 位 PIN 安全配对** | 在电脑端打开 **「设置 → 手机连接」**（`/settings/mobile`）展示内联 SVG 二维码与 6 位配对码，手机扫码或输码登录 | 一次性 256-bit 扫码令牌（自动从地址栏清除）与 6 位 PIN（10 分钟有效、单次消费、5 次输错触发速率限制，未解锁主密码时拒绝配对）；电脑端随时可 **一键刷新配对码** 或 **一键断开全部手机会话**（不影响电脑会话）。 |
| **3. 添加到主屏幕（PWA 全屏）** | iOS Safari 点分享 → **「添加到主屏幕」**；Android Chrome / Edge 点菜单 → **「安装应用」/「添加到主屏幕」** | 支持 `standalone` 全屏显示、自动避让刘海与底部手势安全区、主题栏色随导师与暗色课堂实时切换；Service Worker 仅缓存前端静态壳，**绝不缓存 `/api/*` 与认证数据**。 |

- **微信通话式可拖拽 9:16 悬浮小窗**：课堂一键切换「老师模式 / 白板模式」（候课与暂停态自动防误切破版）；进入白板模式后，9:16 竖屏动态老师悬浮小窗支持**单指触摸拖拽 + 四角磁吸**，自由避让函数图坐标轴与滑块，轻点小窗即可切回全屏老师。
- **手机后置摄像头直拍错题**：在 **「问一题」** 中直接点击 **「拍照问这题」**（调用 `<input accept="image/*" capture="environment">` 后置相机）或从相册选图，支持本地缩略图预览与重拍，详情页首屏直见原题题干与分步推导。
- **全站小屏深度精修（`360×780` – `430×932`）**：弹窗自动转为底部滑出抽屉（AI 连接向导完整可滚）、教材伴读提供「正文 / 伴读提问 / 随堂小测」三段切换与划词浮条、积木笔记与课程地图支持底部抽屉切换、FSRS 闪卡采用 2×2 大触控评分按钮，全站高频按钮满足 `≥ 44px` 触控热区且 0 水平溢出。

> **关于局域网 HTTP 麦克风权限的诚实说明**：受现代移动浏览器安全策略限制，在普通局域网 `http://<局域网IP>:8000` 下无法调用麦克风（`getUserMedia` 需安全上下文），此时**听老师语音讲解完全正常**，作答与追问会自动提示并流畅切换为**打字或快捷点选**。如需在手机端直接开麦说话，可在启动时传入本机受信任证书（`start.ps1 -Mobile -TlsCert <cert.pem> -TlsKey <key.pem>` 或 `./start.sh --mobile --tls-cert <cert.pem> --tls-key <key.pem>`）或前置 HTTPS 反向代理。

---

## 为什么它不是另一个“套壳聊天框”？

- **防幻觉「真教学」内核**：
  - **课前与解题独立复核**：真题提取答案、备课检查题与「问一题」变式题均需通过独立求解复核，未核验题目绝不进入判分题库。
  - **课中不瞎编题**：实时课堂严格从已复核教案中抽题与推进要点，客观题（单选 / 多选 / 数值）由后端代码确定性判分，论述题按结构化采分点核对。
  - **诚实的掌握度计算**：「已掌握」只来自真实作答证据的概率更新；点击「看答案」或用完三级提示绝不虚增掌握度，系统会自动安排同类变式题再验一次。仓库门禁常驻 `scripts/check_no_fakes.py`，杜绝任何假数据或硬编码学科空壳。
- **桌面 + 手机双端零滚动课堂体验**：
  - 桌面端全相位一屏无页面滚动条（覆盖 `1280×585` 至宽屏三栏），支持 **「并排显示 / 白板优先（可拖拽 9:16 悬浮小窗）」** 与全键盘快捷键（`?`）。
  - 手机端（`< 768 px`）原生采用微信视频通话式 **「老师模式 / 白板模式」** 一键切换，底部控制坞避让安全区。
- **数据与密钥 100% 留在你本机**：
  - 单进程仅监听回环地址 `127.0.0.1:8000`，SQLite 数据库、上传教材与加密凭据保险箱（`vault.json`）均保存在本机；原始麦克风音频与课堂实时对话抽屉**仅驻留内存，绝不落盘或写入日志**。

---

## 十六位内置导师（4 位 720p Flow HD + 8 位 576p 动态 + 4 位分层木偶）

仓库内置 **16 位原创角色**（12 位二次元导师 + 4 位 Apache-2.0 分层木偶），全部支持专属全站 WCAG 主题色、互异默认免费声线与完整课堂相位编排（总计 653 项受管媒体资产，详见 [`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md)）：

- **4 位 720p Flow HD 升级导师（`雪川`、`沈砚`、`岚玥`、`初棠`）**：全员升级至 **27/27 `720×1280` 静音 H.264 `.mp4` 闭口循环短片（108/108，单段 ≤ 1.99 MB）+ 720p 实时人脸追踪口型图集（`mouth_atlas.webp` + `lipsync.json`）+ 7 张 1080×1920 表情图**；其中 **雪川** 额外内置实验性 `rig25d/` 分层 2.5D 骨骼包。
- **8 位 576p 全相位动态导师（`青衡`、`澜音`、`凌曜`、`夏星野`、`顾清晏`、`唐零`、`鹿眠`、`苏绯羽`）**：全员配备 **27/27 `576×1024` VP9 `.webm` 动态短片 + 7 张表情图 + 24 kHz 棚录级干声参考 WAV**（[`assets/avatars/voices/`](assets/avatars/voices/voices_manifest.json) 合计 12 条）。
- **4 位 Apache-2.0 轻量分层木偶（`团团`、`绒绒`、`星盾侠`、`滴答`）**：纯原创 13 层矢量/位图分层木偶（`puppet.json` + 7 表情图，单包 < 0.65 MB），零显卡负担，适合小学低年级启蒙与超轻薄设备。
- **真实诚实的 AI 生成来源与许可边界**：
  - 12 位二次元导师立绘、首批 6 位导师的 42 张表情图，以及 4 位分层木偶均为 **Apache-2.0**（立绘/表情图由 OpenAI Images 2.6 AI 生成）。
  - 4 位 Flow HD 导师的 108 段 720p `.mp4` 短片与 720p 口型图集由 **Google Flow Omni 1.2 Flash** AI 生成（`allow_redistribution: false`，Google AI 条款，D19-free）。
  - 8 位 576p 导师的 VP9 `.webm` 短片、07–12 号导师衍生表情图与 12 条 24 kHz 干声参考由本机 **MiniMax H3-Base（FL2VA）** AI 生成，受 **MiniMax H3 Community License Agreement** 约束（含欧盟 / 英国 / 韩国 / 美国地域限制、禁止用于训练或微调其他 AI 模型、`allow_redistribution: false`）。
  - 完整声明见 [`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md) 与 [`assets/THIRD_PARTY_NOTICES.md`](assets/THIRD_PARTY_NOTICES.md)。便携打包传入 `-ExcludeVideoClips` 时会统一移除受限短片、干声与衍生帧，保留 Apache-2.0 立绘/表情图与 4 位分层木偶，同时支持从 `<数据目录>/avatar_packs/<tutor-id>/` 自动发现本地扩展角色包。

<p align="center">
  <img src="docs/images/six-anime-tutors.jpg" alt="核心二次元导师：雪川、沈砚、岚玥、初棠、青衡、澜音" width="920" />
</p>

| 导师 | 形象档位 | 风格定位 | 默认声线 |
| :--- | :--- | :--- | :--- |
| **雪川** | **720p Flow HD**（27 `.mp4` + 720p 口型 + `rig25d/`） | 清透耐心 · 天文坐标拆解（循循善诱） | `YunxiNeural` + 24 kHz 干声 |
| **沈砚** | **720p Flow HD**（27 `.mp4` + 720p 口型） | 沉稳果断 · 直击条件与边界（直奔结论） | `YunjianNeural` + 24 kHz 干声 |
| **岚玥** | **720p Flow HD**（27 `.mp4` + 720p 口型） | 典雅从容 · 画面类比化繁为简（画面类比） | `XiaoyiNeural` + 24 kHz 干声 |
| **初棠** | **720p Flow HD**（27 `.mp4` + 720p 口型） | 清新温暖 · 鼓励引导拆解易错点（循循善诱） | `XiaoxiaoNeural` + 24 kHz 干声 |
| **青衡** | 576p 动态（27 `.webm` + 7 表情图） | 儒雅博学 · 因果脉络与证据闭环（严谨推导） | `YunyangNeural` + 24 kHz 干声 |
| **澜音** | 576p 动态（27 `.webm` + 7 表情图） | 敏锐干练 · 高频考点与信号词复盘（提分实战） | `HsiaoChenNeural` + 24 kHz 干声 |
| **凌曜 / 夏星野 / 顾清晏 / 唐零 / 鹿眠 / 苏绯羽** | 576p 动态（各 27 `.webm` + 7 表情图） | 护短竞赛 / 元气阳光 / 清贵框架 / 极客排雷 / 温软陪跑 / 飒爽斩题 | 6 套二次元定制声线 + 24 kHz 干声 |
| **团团 / 绒绒 / 星盾侠 / 滴答** | **Apache-2.0 分层木偶**（13 层 + 7 表情图） | 毛绒熊猫 / 倾听兔兔 / 原创英雄 / LED 机器人（小学启蒙友好） | 4 套柔和 / 元气免费声线 |

---

## 界面导览（桌面与手机双端）

<table>
  <tr>
    <td width="50%">
      <img src="docs/images/ai-connect-showcase.png" alt="一个 API Key 或本机订阅三步连接向导：支持 Antigravity 与 ChatGPT Codex 免密钥本机订阅、智谱/硅基流动/DeepSeek 等单 Key 预设与五项能力就绪总览" />
      <p align="center"><sub><b>1. 一个 API Key 或本机订阅连接向导</b> — 支持 Antigravity / ChatGPT Codex 免密钥本机订阅，或任选 1 个 API Key（带免费额度筛选）一键配齐全部能力</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/characters-showcase.png" alt="6 位 27/27 动态导师画廊：专属主题色、互异声线、27/27 动态就绪徽章与单图/.tutorpack 导入" />
      <p align="center"><sub><b>2. 6 位 27/27 满配动态导师画廊</b> — 全员 <code>27/27 动态就绪</code>、专属全站主题色与互异神经声线，支持单图秒建或导入 <code>.tutorpack</code></sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/audition-27-showcase.png" alt="27/27 动态短片与 7/7 表情图试演页：逐槽试播 27 段 576×1024 VP9 课堂动作与 7 张静态表情图" />
      <p align="center"><sub><b>3. 27/27 动态短片与 7/7 表情图试演页</b> — 逐槽点击试播 27 段全相位 H3 动态短片与 7 张注册表情图，直观预览每种课堂状态</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/today-showcase.png" alt="「今天」个人书桌：导师问候、今日待学课程与排课依据、到期复习卡、预计已保住分值与本周打卡" />
      <p align="center"><sub><b>4. 「今天」个人书桌</b> — 导师第一人称问候、今日课程与大白话排课依据、到期复习卡、预计已保住分值与本周学习打卡</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/course-map-showcase.png" alt="可溯源考情课程地图：按章节或考试权重查看知识点、前置后续链、真题频次与教材原页出处" />
      <p align="center"><sub><b>5. 可溯源考情课程地图</b> — 支持按章节 / 按考试权重切换，直观查看真题占比、前后置依赖链与教材原页出处</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/classroom-showcase.png" alt="一屏零滚动 1v1 课堂与参数化交互函数白板：左侧 9:16 动态导师，右侧逐行推导与可拖动滑块/关键帧交互函数图" />
      <p align="center"><sub><b>6. 一屏零滚动课堂与参数化交互白板</b> — 左侧 9:16 动态导师语音讲解，右侧逐行公式推导与支持滑块/关键帧/<code>&lt;board_param&gt;</code> 联动的交互函数图</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/solve-showcase.png" alt="「问一题」双循环独立解题工坊：文字/截图识图、独立双轮验算、分步引导、行级拆步与真题同构变式" />
      <p align="center"><sub><b>7. 「问一题」双循环独立解题工坊</b> — 贴题干或传截图，先经独立验算再分步引导，支持行级「这一步没跟上」拆步与真题同构变式巩固</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/notes-showcase.png" alt="课程积木笔记：交互参数化函数图积木、「请老师补易错点」只读建议、转 FSRS 闪卡与 Markdown / Anki 导出" />
      <p align="center"><sub><b>8. 课程积木笔记与只读建议 / Anki 导出</b> — 复用白板积木一键收藏，支持只读 Diff 补易错点、一键转 FSRS 闪卡与 Markdown / Anki TSV 导出</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/reader-showcase.png" alt="沉浸式教材伴读与随堂小测：原页图/文字对照、考点考频徽标、划选即问与随堂小测" />
      <p align="center"><sub><b>9. 沉浸式教材伴读与随堂小测</b> — 原页图与文字对照、考点考频徽标、划选原文即问老师、朗读收藏与不泄密随堂小测</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/progress-showcase.png" alt="学习闭环图表与「老师记住的你」记忆卡片：保分条、四态掌握度方格、8 周日历与可溯源记忆卡片" />
      <p align="center"><sub><b>10. 学习闭环图表与「老师记住的你」</b> — 手写无障碍 SVG 图表叠加可点击溯源、可置顶/修订/忘掉的可审计学习记忆卡片</sub></p>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <img src="docs/images/mobile-classroom-showcase.png" alt="手机端双模式视频通话课堂：竖屏老师主画面模式与完整白板悬浮小窗模式一键切换" />
      <p align="center"><sub><b>11. 手机端双模式视频通话课堂（&lt; 768 px）</b> — 默认微信通话式 9:16 竖屏导师 + 白板预览，点按一键展开完整推导白板并保留左上角悬浮导师小窗</sub></p>
    </td>
  </tr>
</table>

---

## 快速开始

本机完整包为雪川配有示例课《事件及事件发生》的录制原声。进入示例课后可在「示例课配音」切换到当前设置的声线。其他导师跟随各自的语音设置。去除受限素材的版本使用本机配置的朗读引擎；少了语音时页面会提示并继续展示字幕与板书。

当前开发版可从「课程」选择七条赛道的原创代表课，也可在欢迎页用自己的材料或一道题开课。Windows 双击 `start.bat` 使用在线配置，运行 `start.bat --offline` 使用完全离线配置。先在设置中检查本机教学、核题、识图、向量、听写与朗读服务的就绪状态。

关闭应用后，双击「课程备份与恢复.bat」，选择「备份课程」或「从 ZIP 恢复」。恢复工具会把原始材料和学习进度放进一个新目录，可立即以离线档打开。下次双击同一工具，选「打开已恢复课程」并选择该目录，即可接着使用。模型缓存与账户密钥需单独配置。

### 方式一：下载 Windows 免安装便携包（推荐普通学生 · 零环境配置）

无需安装 Python、Node.js 或命令行工具：

1. 前往 [**GitHub Releases**](https://github.com/Johnson-Durui/Companion-Space/releases) 下载 `Companion-Space-1.0.0-windows-x64.zip`（可对照同名 `.sha256` 校验完整性；或自行通过 `scripts/build-portable.ps1` / `-ExcludeVideoClips` 构建含/不含 H3 短片的版本）。
2. 解压到任意文件夹，双击运行 **`start.bat`**，浏览器会自动打开 `http://127.0.0.1:8000/welcome`。
3. **30 秒免配置试听**：点击右上角 **「先看一节示例课（不用配置）」**，不用填任何密钥即可完整体验动态老师讲课、同步公式板书、选项分支反馈与课后小结。
4. **一键连上自己的模型**：在引导页或 **「设置 → AI 服务」** 打开三步连接向导 —— 点击 **「扫描本机可用 AI」** 直接复用已登录的 **Antigravity / ChatGPT Codex / Claude Code / Gemini CLI / GitHub Copilot CLI 本机订阅**（0 API Key）或 **Ollama / LM Studio**，或者任选一家服务商填入 **1 个 API Key**（带免费额度一键筛选），自动测试通过即可新建课程、拖入教材或 PPT 开课。

### 方式二：从源码一键启动（开发者 / macOS / Linux）

需安装 **Python 3.12+** 与 **Node.js 24+**。首次启动会自动创建 `.venv`、安装依赖并构建前端产物。

**Windows（PowerShell 或直接双击 `start.bat`）：**

```powershell
git clone https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space

# 默认启动（仅本机 127.0.0.1:8000）
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1

# 显式开启同 Wi-Fi 手机局域网模式（扫码配对）
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mobile

# 中国大陆网络可使用清华 PyPI 镜像加速依赖安装
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mirror cn
```

**macOS / Linux：**

```bash
git clone https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
./start.sh

# 显式开启同 Wi-Fi 手机局域网模式（扫码配对）
./start.sh --mobile
```

### 方式三：Docker Compose 单容器部署

```bash
docker compose up --build -d
curl http://127.0.0.1:8000/healthz
```

单容器同时托管 FastAPI 后端与前端静态资源，学习数据持久化至命名卷 `companion_data`，端口默认仅绑定本机 `127.0.0.1:8000`。

### 可选本地增强

- **本地 GPU 零样本语音克隆（Qwen3-TTS Sidecar）**：有 NVIDIA 独显时可运行 `.\START-LOCAL-TTS.ps1` 启动 `Qwen3-TTS-12Hz-0.6B-Base` 本地 CUDA 语音侧车（支持 CUDA Graph 加速、24 MiB 响应复用缓存、同步口型 viseme 遥测与 12 位导师 24 kHz 干声零样本复刻）；缓存与虚拟环境路径可通过 `COMPANION_CACHE_ROOT` / `COMPANION_TTS_VENV` / `COMPANION_TTS_PYTHON` 自定义。
- **本地 GPU 实时口型驱动（Ditto-TalkingHead Sidecar）**：运行 `.\START-LOCAL-AVATAR.ps1` 启动 [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md) 实时驱动服务（支持 PyTorch CUDA FP16 适配器，通过 `DITTO_REPO_DIR` / `DITTO_CKPT_DIR` / `COMPANION_AVATAR_VENV` 指定权重目录）。
- **离线本地语音识别（Sherpa STT）**：默认免配置即可使用在线神经语音朗读；如需纯本地内存离线语音转写，可在源码虚拟环境中安装：
  ```bash
  .venv/bin/python -m pip install -r services/api/requirements-local-stt.txt   # Windows 用 .venv\Scripts\python.exe
  ```
- **本地二次元声线克隆（GPT-SoVITS）**：本机启动 GPT-SoVITS 后，可在导师语音设置中填入本机地址并搭配 [`assets/avatars/voices/`](assets/avatars/voices/voices_manifest.json) 内置的 12 条 24 kHz 棚录干声。
- **自制 `.tutorpack` 27 槽动态角色包**：使用内置工具链 [`tools/tutorpack/`](tools/tutorpack/README.md)（支持 27 槽提示词生成、自适应入库、口型提取、7 表情图配准、FFmpeg 严格校验与联系表导出）：
  ```bash
  python tools/tutorpack/cli.py validate assets/avatars/packs/tutor-chutang --strict
  python tools/tutorpack/cli.py pack ./my-tutor-dir -o my-tutor.tutorpack
  ```

---

## 三档纯视频形象架构

从日常轻薄本到带独显的工作站，均可按需无缝升降级，全程**零云端数字人按分钟计费**：

| 档位 | 驱动模式 | 体验与适用场景 | 算力要求与费用 |
| :--- | :--- | :--- | :--- |
| **Tier 0** | 单图立绘 + 7 表情图 | 拖入任意一张 PNG / JPG / WebP 立绘即可创建新老师（支持呼吸微动、说话光环与 200 ms 减动效表情图切换） | 任意浏览器 · 零费用 |
| **Tier 1（默认）** | 27 槽循环短片包（`.tutorpack`） | `576×1024 @ 24fps` 单关键帧 VP9 + 两级空闲预取 + 首帧解码后双 `<video>` 180 ms 交叉淡入淡出 + 150 ms 即时微动作 | 任意核显轻薄本 · 零费用 |
| **Tier 2（进阶）** | 本地 GPU 实时驱动（Sidecar） | 通过 [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md) 协议模板挂载本机 LivePortrait / Ditto / MuseTalk 等实时口型模型 | 本机独立显卡 · 零按分钟计费 |

---

## 系统架构与目录结构

```mermaid
flowchart LR
  subgraph Local["本机回环 (127.0.0.1:8000)"]
    UI["React 19 书桌与课堂舞台\n(27/27 TutorVideoBox + PPT 课件/小游戏/参数化白板 + 问一题/伴读/笔记)"]
    API["FastAPI 单进程后端\n(树形检索 · 独立复核 · 实时课堂 WS · 三层记忆 · FSRS)"]
    DB[("SQLite v16 + storage/\n(space_id 强隔离 + 加密 vault.json)")]
    UI <-->|"REST + 单次票据 WS"| API
    API <--> DB
  end

  subgraph OptionalLocal["本机可选组件 (127.0.0.1)"]
    Sidecar["Tier 2 本地 GPU Sidecar\n(TSVA / TSVF 实时音画桥)"]
    VoiceLocal["Sherpa 离线 STT /\nGPT-SoVITS 本地音色"]
  end

  Providers["1 个 API Key 或本机订阅\n(Antigravity / Codex / Claude Code / Gemini CLI / Copilot CLI / Ollama / LM Studio / 智谱 / 硅基流动 / DeepSeek)"]

  API <-->|"可选回环桥接"| Sidecar
  API <-->|"可选离线语音"| VoiceLocal
  API -->|"仅按需发送当前请求"| Providers
```

```text
Companion-Space/
├── apps/web/                  # React 19 + TypeScript + Tailwind v4 前端（书桌/专注/舞台壳、问一题、伴读、笔记、七赛道专项、自习室、家长报告）
├── packages/
│   ├── avatar-engine/         # <TutorVideoBox> 27 槽编排器、实时人脸追踪口型合成器、分层木偶 / 2.5D 骨骼引擎
│   ├── board/                 # 同步教学白板（PPT 幻灯片卡片、5 类互动小游戏、KaTeX、逐行推导、参数化函数图、Mermaid、积木笔记复用）
│   └── api-client/            # 基于 OpenAPI 自动生成的类型安全接口客户端
├── services/
│   ├── api/                   # FastAPI 单进程后端（SQLite v16、本机 AI 扫描、PPT 解析生成、小游戏判分、在线/离线双档、实时课堂 WS、FSRS）
│   └── tts/                   # 本地 GPU 零样本神经语音侧车（Qwen3-TTS CUDA Graph + 24 MiB 缓存）
├── libs/
│   ├── prompts/v3/            # 教学、资料分析、解题复核、记忆提炼、伴读与笔记建议提示词模板
│   └── schemas/               # 单一数据源 tutor_media_catalog.json（27 槽短片 + HD 规格 + 7 表情图规范）
├── assets/avatars/
│   ├── portraits/             # 12 位原创 9:16 二次元导师锚点原画（1080×1920 WebP）
│   ├── packs/                 # 16 套完整角色包（4 套 720p Flow HD .mp4 + 8 套 576p VP9 .webm + 4 套 Apache-2.0 分层木偶）
│   └── voices/                # 12 条归一化 24 kHz 棚录声音克隆参考干声 WAV + 清单
├── content/
│   ├── characters/            # 16 位内置导师人设、主题色与互异声线配置
│   ├── courses/robotics-intro-40min/ # 《一年级机器人启蒙课》40 分钟完整讲义、16 题题库与提词卡
│   ├── sample-course/         # 免密钥示例课与七赛道原创代表课（小学/初中/高中/四级/六级/雅思/法硕）
│   └── tracks/                # 七赛道权重、评分细则与里程碑激励配置
├── docs/
│   ├── index.html & demo/     # GitHub Pages 零后端《一年级机器人启蒙课》40 分钟在线互动体验
│   └── ...                    # 隐私边界、安全模型、教学诚信红线与展示素材
├── tools/                     # .tutorpack 制作/口型提取/校验 CLI 与 puppet / 2.5D 骨骼构建工具
├── sidecars/local-gpu-avatar/ # 本地 GPU 实时驱动服务端（支持 Ditto-TalkingHead PyTorch CUDA）
├── start.ps1 / start.bat / start.sh # 一键启动（支持在线、--offline 离线、--mobile 局域网扫码）
├── START-LOCAL-TTS.ps1 / START-LOCAL-AVATAR.ps1 # 本地 CUDA 语音 / 实时驱动侧车启动器
└── COURSE-DATA.ps1 / 课程备份与恢复.bat          # 课程 ZIP 备份、恢复与离线直开工具
```

---

## 隐私安全与工程红线

- **默认仅绑定本机回环**：服务默认仅监听 `127.0.0.1:8000`，配套浏览器会话令牌、Origin/CSRF 校验与单次 WebSocket 票据；仅在显式传入 `-Mobile` / `--mobile`（`COMPANION_LAN_ACCESS=1`）时开放同 Wi-Fi 局域网访问，且强制 RFC1918 / `.local` 与一次性扫码/6 位 PIN 配对、管理接口仅限回环调用；切勿直接暴露在公网不受控网络中。详见 [安全模型](docs/security-model.md)。
- **数据完全可控**：课程 SQLite 库、上传讲义、学习记忆与加密凭据保存在 `storage/`（可通过 `COMPANION_DATA_DIR` 自定义），支持随时在「设置 → 隐私与数据」开启主密码锁定保险箱；原始语音与实时对话抽屉绝不落盘。详见 [隐私与数据处理](docs/privacy-and-data.md) 与 [教学与内容安全准则](docs/safety-policy.md)。

---

## 开源协议与致谢

- 本仓库全部源码以 **Apache-2.0** 协议开源；12 位二次元导师立绘、首批 6 位导师的 42 张表情图及 4 位原创分层木偶均按 **Apache-2.0** 提供（AI 生成原画注明来源）；4 位 720p Flow HD 导师的 108 段 H.264 `.mp4` 短片与 720p 口型图集由 **Google Flow Omni 1.2 Flash** AI 生成（Google AI 条款，`allow_redistribution: false`）；8 位 576p 导师的 VP9 `.webm` 短片、07–12 号导师衍生表情图与 12 条 24 kHz 干声参考由本机 **MiniMax H3-Base** AI 生成并受 **MiniMax H3 Community License Agreement**（含欧盟 / 英国 / 韩国 / 美国地域限制、禁止用于训练其他 AI 模型、`allow_redistribution: false`）约束，均不按 Apache-2.0 再分发。完整声明见 [LICENSE](LICENSE)、[NOTICE](NOTICE)、[`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md) 与 [`assets/THIRD_PARTY_NOTICES.md`](assets/THIRD_PARTY_NOTICES.md)。
- 进阶学习工坊（Phase 1–4）部分架构思路参考自开源项目 [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor)（Apache-2.0），特此致谢。
- 欢迎提交 [Issue](https://github.com/Johnson-Durui/Companion-Space/issues) 与 Pull Request（详见 [贡献指南](CONTRIBUTING.md)；反馈问题时请勿附带真实 API Key、`vault.json` 或受版权保护的私人教材）。

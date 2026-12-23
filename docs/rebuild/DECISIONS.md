# 重塑决策

## 双档课堂、续学与示例配音（2026-11-28）

- 在线与完全离线分开保存模型角色、语音引擎设置。离线配置只连接回环服务，使用已安装的模型。正式通过须有本模式的实课、作答记录、出处和独立质量评审。
- 课堂中断和重开保留课节 ID。「再讲一遍」为已经结束的课创建新学习记录。专项订正独立安排次日任务，保留原作答、重答及真实依据。
- Windows 便携包从「今天」启动；首次使用且没有课程时，页面才跳转到欢迎向导。恢复后的课程沿用同一入口，启动参数只在当前进程选择恢复目录。
- 达标记录按普通样本和冻结留出分别统计。同一冻结课堂遇评分响应格式错误，可以保存原失败，再以同一评委和原始轨迹做一次技术重试。法硕双主讲实验对照了同材料和评委，模型分别备课，结果仅代表这两堂课。
- 已完成的专项订正按课程和计划日期提供最近记录，列表只返回标题、类型、日期和定位信息。进入单条记录后再取两次作答。精听回听复用原音和句子时间码，已完成记录中的播放速度只在本次查看中生效。
- 背诵抽查沿用课程内原有作答记录，可按标题和时间查看原文、当次转写及逐字对齐。尚未提交的人工校正只属于当前选中的那一次。
- 学生可以在课堂函数图上保存自己选定的参数。保存写入同一课的白板参数事件，事件注明学生来源；掌握度继续依据已核验的计分作答。回放允许临时调参。
- 本机结构化输出由高级角色设置明确启用。教案结构可以由本地推理服务约束，来源、讲法、题目、答案及依赖审核沿用同一产品校验。独立核题模型能输出合法格式时仍须验证判断是否正确。
- Codex 提供商可复用应用服务进程。每个模型请求独占一个临时会话，请求结束或取消后单独关闭其订阅；即时卸载设置只作用于该临时会话。
- 示例课录制原声可在本机播放时直接读取。只有当前导师与录音一致、整份讲稿逐句摘要匹配且所有音频均存在时才提供原声选项。用户可切换到当前配置的声线，实时生成同一语音请求的完成结果在侧车进程内复用，缓存上限 24 MiB。暂停仍取消未用的预取。
- 雪川录音沿用参考音色的本机使用范围。便携包的去受限素材选项同时移除这些音频及衍生表情。课堂教学、独立评分和样板回放各自保留证据。

## 已定决策

| # | 决策 | 理由 | 依据 |
| --- | --- | --- | --- |
| 1 | 产品定位从"伴学搭子"改为"专属 AI 家教"；角色就是老师 | 所有者的目标是一对一教学；旧定位让提示词主动回避教学 | 所有者说明；`libs/prompts/system_core.md` |
| 2 | 保留底座、重建产品；在快照提交之上开分支 `rebuild/tutor` | 底座真实可用；产品层缺失 | 2026-11-16 审计 |
| 3 | 教学 = 备课（可复核）+ 导演（纯代码策略）+ 表达（模型流式） | 可测试、可解释；题目答案可靠 | `spec/teaching-engine.md` |
| 4 | 模型输出用标签流/标签块，不用 JSON 承载含 LaTeX 的内容 | JSON 转义会静默损坏公式 | 调研：多个项目的同类缺陷记录 |
| 5 | 掌握度用透明公式；计划用确定性算法 | 单学习者数据稀疏；需要可解释 | `spec/learner-model-and-planning.md` |
| 6 | 学生随时可"看答案"，之后必须跟一道同类题 | 只问不答的辅导产品被学生弃用 | 调研：Khanmigo 两年跟踪研究的报道（2026-09） |
| 7 | 前端改为 Vite 单页应用，由 Python 进程托管；运行时不需要 Node | 现有 Next.js 只是薄壳；一个进程一个端口 | 审计 |
| 8 | 零密码默认；密钥仍加密，数据密钥存系统凭据库；主密码可选 | 学习软件第一屏不该是保险箱 | 实测首屏 |
| 9 | 产品代码中没有 Mock；无密钥时提供"示例课回放" | "Mock 闭环必须通过"的旧红线催生了写死逻辑 | 审计 |
| 10 | 供应商走"预设 + 角色"；`live` 角色按预设关闭思考 | 主流模型默认开启思考，延迟不可接受 | 调研快照 2026-11-16 |
| 11 | 零成本默认组合：智谱免费模型（对话/视觉）+ 硅基流动免费嵌入/识别/OCR；付费默认 DeepSeek | 目标用户预算接近零，且需大陆可达 | 调研快照 |
| 12 | 默认语音 `edge-tts`（零配置），必须带自动回退 | 免费且中文自然，但是未公开接口、无 SLA | 调研：2026-10 曾整体失效 |
| 13 | 默认语音识别走 OpenAI 兼容转写接口（硅基流动 SenseVoice 免费）；不依赖浏览器语音识别 | Chrome 的识别依赖 Google 服务，大陆不可用 | 调研 |
| 14 | 检索：trigram 全文 + numpy 余弦；嵌入可选 | 一门课只有几千块，暴力检索足够；少一个扩展依赖 | 调研 |
| 15 | 默认老师 = 6 位立绘老师 + 3 个许可清晰的 3D 示例角色；6 个脚本生成的模型下线；`Seed-san` 因条款存在冲突不再分发（许可风险决定，不因文件内嵌标志而放回） | 观感与许可 | 审计、调研 |
| 16 | 动作用自编关键帧数据；不提交 Mixamo / pixiv 官方 VRMA | 许可 | 调研 |
| 17 | 不提供"捏人"；提供"导入你自己的 VRM" | 旧捏人选项不匹配任何网格；VRoid 预设条款禁止做角色创建服务 | 审计、调研 |
| 18 | 删除：移动端配对、旧知识库导入、指标子系统、Live2D/Spine 桥、成人关系模式、SSRF 钉扎层 | 死代码或与目标用户不符 | 审计 |
| 19 | 测试只断言行为与不变量；真实模型评测与所有者实测是完成的必要条件 | 旧测试大量钉常量，验收建立在假路径上 | 审计 |
| 21 | 模型不输出提问标签、不出题、不编例题、不解题；提问由代码按导演的决定追加，题目与例题只来自教案里已复核的内容 | 让"教得对"由代码与复核保证，不取决于便宜模型的临场发挥 | 对抗评审 |
| 22 | 学生不回应永不记为"不会"（提醒一次后暂停）；语音识别出的客观题答案先预填确认，不直接判分；模型判分的证据打折 | 掌握度只认可靠的证据 | 对抗评审 |
| 23 | "已掌握"需要隔天的一次净对来确认；同一天内最高只到"今天学会了，待复习确认" | 防止十分钟前才学的内容被判为掌握后再也不测 | 对抗评审 |
| 24 | 评测防自证：金标先提交、留出课程只跑一次、不变量由代码计算、评分模型独立；所有者实测是最终门 | 写评测的与被评测的是同一个代理 | 对抗评审 |
| 25 | M1 直接删除旧对话栈（不移植到新接口）；写死的课堂在 M0 删除 | M0 之后已无客户端调用它们；移植是浪费 | 对抗评审 |
| 26 | 迁移器先改造（v5 之后不再重跑基础建表脚本、迁移前自动备份），再写任何删表/删列迁移 | 否则被删的表会被重新建出来，甚至启动失败 | 对抗评审（已核对代码） |
| 27 | 官方 3D 角色走"角色制作支线"：代理操作 VRoid Studio 出底模（只能点界面，它没有脚本接口），所有者挑选定稿，配色/贴图/压缩/检查由代码对导出的 VRM 做后处理；先做 1 个角色当试验再决定是否批量 | 起点是专业部件而不是代码拼的几何体；界面操作慢且偏脆，所以只让它做非它不可的部分 | 所有者提议；调研（Codex 的 Windows 桌面操作自 2026 年年中可用，前台运行） |
| 28 | 免提语音使用固定版本 `@ricky0123/vad-web` 0.0.31 与 Silero V5；模型、AudioWorklet 和 ONNX WASM 均由本机应用提供 | 免提需要 300 ms 预滚、连续帧与稳定的本地端点检测；运行时不依赖 CDN | 上游浏览器集成文档；包许可 ISC，ONNX Runtime 与 Silero 许可 MIT |
| 20 | 不参考、不引入 GPL/AGPL 代码；可借鉴设计并可按许可复用的开源项目：OpenMAIC（v0.3.0 起 MIT：动作词表与"发出即走/等待完成"规则）、DeepTutor（Apache-2.0：确定性掌握闸门、真题仿写思路）、ChatVRM 与 airi（MIT：口型、眨眼、表情缓动的算法） | 许可兼容且有现成的好设计 | 调研 |

### 定位（写入 `DECISIONS.md` 的"定位"条目）

- 已经是通用能力、不构成差异的：文档 → 幻灯片/讲解/测验/闪卡（OpenMAIC、NotebookLM 等）；带引用的资料问答；VRM 渲染、口型与表情；掌握度闸门与间隔复习（DeepTutor）。
- 本项目要占住的位置：**逐拍生成、可随时打断的一对一授课，且学习者模型会改变下一句讲什么**（OpenMAIC 是预生成的固定课，DeepTutor 以文字对话为主）；**基于学生自己的真题与教材得出的考情驱动计划**（开源项目中未见）；**按错因换讲法、不限次数的重教**；**零基础设施**（一个 Python 进程 + SQLite，没有 GPU 也能用，国内模型开箱即连）；**一位长期记得你的固定老师**。
- 清醒认识：3D 形象不是护城河（大项目随时能加）；护城河是这条回路的质量——响应延迟、板书内容的正确性、学习者模型是否真的改变了教学。这三项做不好，产品只是一个更慢的同类项目。

## M0 执行决定

- 移动端配对与成人偏好共同使用旧 vault 路由，放在同一组清理。保留既有数据库结构。浏览器凭据继续有效，旧移动端凭据在 owner token 与 WebSocket 票据的会话查询处拒绝。原受限成人关系角色一律拒绝启用。
- BGE 设置仍被检索适配器读取。默认走已有的 `local_hybrid` 嵌入和 `local` 排序。显式启用 BGE 时使用对应模型配置，保留原来的可选适配和依赖缺失回退。
- 旧互动白板依赖本阶段删除的课堂契约，随旧界面归档。共享包保留可复用的数学渲染。旧 E2E 和其中的 `dataset` 探针保存在归档目录，已退出活动工作区和 CI。
- 角色素材的实际旧路径位于 `apps/web/public/assets/characters/`。角色与动作文件按原字节移动；保留的 VRM 通过内嵌条款及许可表检查。首次加入 MIRA、KITE、CAEL、LYRA 四张立绘的提交是 `b2096ac`，逐项许可仍待确认。
- Windows 环境通过桌面目录联接访问 E 盘工作树。执行门时使用真实 E 盘路径和可用的本机回环连接，旧数据继续保存在原目录。

## M1 执行决定

- v6 先备份旧库再迁移。显式清除旧移动会话及其票据、自动模型绑定和已退役连接，兼容早期没有完整外键约束的库。原 v1–v5 迁移及 v5 建表、兼容脚本冻结。旧对话、消息和记忆的表及读接口留在仓储层。
- 凭据使用系统凭据库，确实不可用时使用当前用户专属的 `key.bin`。凭据写入后无法读回确认时返回错误，防止留下两份可用的同一密钥。关闭主密码时轮换 DEK，使中断写入不会削弱旧密文的密码保护。Windows 备用文件用操作系统 SID 设置显式 ACL，原子写使用临时文件描述符、同步及替换。[Microsoft icacls](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/icacls)
- 自定义地址保留供应商原路径，已有的 URL 内嵌凭据、查询串和片段限制继续生效。明确的本地兼容地址允许空 Key，远程连接按适配器校验。已核对供应商原生文档，来源随 `presets.json` 保存。模型目录变化快，方舟和部分兼容供应商使用手填或发现结果。旧资料入库继续使用 `ingestion_jobs` 与显式课程绑定。
- 角色的第二版内容由独立接口读取。旧角色 API 只接触原配方，以免旧的编辑接口覆盖新内置老师。标识、默认讲法和默认音色由本次内容包首次导入，后续由项目所有者复核。新角色的 3D 预览安排在 M6。
- Python 依赖锁定 `keyring==25.7.0`（MIT，复用系统凭据库）、`edge-tts==7.3.1`（LGPL-3.0 原样安装，默认在线试听）、`aiohttp==3.14.5`（Apache-2.0 与 MIT，Edge 网络错误类型）、`numpy==2.5.5`（BSD-3-Clause，分批嵌入张量）、`json-repair==0.64.9`（MIT，仅在严格 JSON 解析失败时复核修复）。试听不依赖独立 TTS 服务，失败时由浏览器接手并显示原因。[Keyring](https://pypi.org/project/keyring/25.7.0/) [Edge TTS 许可](https://github.com/rany2/edge-tts/blob/7.3.1/LICENSE) [aiohttp](https://pypi.org/project/aiohttp/3.14.5/) [NumPy](https://pypi.org/project/numpy/2.5.5/) [JSON Repair](https://pypi.org/project/json-repair/0.64.9/)
- 前端使用 Vite 8、声明式 React Router 8、TanStack Query 5、Zustand 5、Tailwind 4 与 TypeScript 5.9。React/React DOM 统一锁在 19.2.9，兼容路由器和保留的三维渲染依赖，避免重复运行时。精确依赖与许可随 npm 锁文件记录。新界面沿用旧色板与立绘，数据和契约直接由 FastAPI 提供。[Vite](https://vite.dev/guide/) [React Router](https://reactrouter.com/start/declarative/installation) [Tailwind CSS](https://tailwindcss.com/docs/installation/using-vite) [TanStack Query](https://tanstack.com/query/latest/docs/framework/react/installation)

## M2 执行决定

- 资料解析锁定 `pypdfium2==5.15.2`（BSD-3-Clause / Apache-2.0，PDF 页面渲染）、`python-pptx==1.0.2`（MIT，PPTX 文本、备注、表格与图片）、`python-docx==1.2.0`（MIT，DOCX 标题、段落与表格）、`Pillow==13.0.0`（MIT-CMU，图片校验和 JPEG 输出）与 `python-multipart==0.0.34`（Apache-2.0，FastAPI 文件上传）。现有 `pypdf` 继续负责 PDF 文字层与书签。所有直接依赖及其 `lxml`、`XlsxWriter` 传递依赖均已用 Windows CPython 3.14 二进制解析验证。PDFium 的支持层 API 可能在大版本变化，代码使用 5.x 的逐页 `PdfPage.render()`，不使用已移除的文档批量渲染接口。[pypdfium2](https://pypi.org/project/pypdfium2/5.15.2/) [python-pptx](https://pypi.org/project/python-pptx/1.0.2/) [python-docx](https://pypi.org/project/python-docx/1.2.0/) [Pillow](https://pypi.org/project/pillow/13.0.0/) [python-multipart](https://pypi.org/project/python-multipart/0.0.34/) [FastAPI 文件上传](https://fastapi.tiangolo.com/tutorial/request-files/)

## M3 执行决定

- 所有者要求开启 M3。M2 待办保留在进度记录，M3 先实现可独立验证的画像、课程报名和掌握度计算。
- `PUT /api/v2/courses/{course_id}/enrollment` 支持手动编辑课程设置。访谈与诊断状态取自数据库，保存设置时保留已有状态。
- 掌握度更新以学习者规格 §2.2 的不变量为准，获得三级提示后的错误与重试也保持原概率。客观单选至少需要两个选项。

## M4a 执行决定

- SQLite v9 把旧复习项移入 review_cards，保留 legacy_source_session_id 供旧对话查询。保存教案前按课程核验题库身份，课堂绑定该版本。资料重新分析替换题库后，作答仍根据已保存的复核快照结算。
- 命令行入口先提交完整教学拍，再显示输出。重启后重放尚未确认阅读的教学拍，或重发当前待答题。作答证据随课堂事件和状态共同提交。流式推送和生成中取消需要实时会话接入。

## M5 执行决定

- 开课入口允许从课程地图选择一个知识点，复用已有的备课、复核和课堂存储。该课单独放在按需计划中，便于重复进入同一课并保留断点。
- 语音客观题答案需要显式确认。播放使用浏览器 AudioContext，后端按合成器返回的采样率发送单声道 PCM。GPT-SoVITS 读取流式 WAV 头确定采样率，避免不同模型输出被固定速率播放。
- 可选离线语音识别锁定 `sherpa-onnx==2.0.1`（Apache-2.0，针对 CPython 3.14 有 Windows 轮子）。SenseVoice int8 模型由用户接受 FunASR 模型许可后下载并校验上游哈希。在本机运行识别并保存权重缓存，发布包省去运行时和模型。在线识别继续用已配置的模型角色。[Sherpa Python 包](https://pypi.org/project/sherpa-onnx/2.0.1/) [SenseVoice 模型许可](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE)

## 角色子系统纯视频重塑决定（2026-11-19，V1–V3）

- 取代旧决策 #15/#16/#17/#27 与支线 C（VRoid Studio）：**彻底移除 3D VRM 渲染、Three.js / `@pixiv/three-vrm` / `@react-three/fiber` / `wlipsync` 与独立悬浮窗**，统一采用嵌入式竖屏微信视频通话框 `<TutorVideoBox>` 与纯视频驱动架构（规格见 `docs/rebuild/spec/tutor-video-avatar.md`）。
- 三个历史 VRM 示例模型与角色卡归档至 `assets-archive/retired-vrm/`，旧数据库中的 `schema_version: 2` 角色透明升级，指向退役 VRM 的默认老师或课堂记录自动确定性回退至内置二次元老师（优先沐音 `tutor-echo` / 星澜 `tutor-nova`），绝不删除 `storage/` 或历史行。
- 画风与模板优先级：**二次元画风优先**（配套 `.tutorpack` 单图/8 片段循环包与 ComfyUI 1→8 工作流模板）；**本地 GPU Sidecar 模板优先**（独立 Apache-2.0 目录 `sidecars/local-gpu-avatar/`，支持 WebRTC + Windows 零编译 `ws_frames` 双传输，主仓严守 Apache-2.0 不引入 GPL/AGPL 代码或 GPU 依赖）。
- 课堂新增副轨 150ms 抢断微动作与客观题确定性秒判 `judge.preview`（非落库、不泄答案、不改掌握度不变量），以及 15 秒无交互纯视觉安静伴学态 `idle_companion`。

## 体验重塑 U0 执行决定（2026-11-21）

- **`feedback_reaction` 姿态与 `think_chin` 片段播放方式**：`poseToClipSlot("feedback_reaction")` 不再映射到一次性表扬片段，改为返回基础待机片段 `idle_breathe`，且 `LoopPackVideoDriver.setPose("feedback_reaction")` 保持当前正在播放的片段不变；所有一次性反应片段只由 `triggerInstantAction` 决定。`think_chin` 保持**循环播放**（不加入 `ONE_SHOT_CLIPS`），与素材规范（3s loop）、"给点提示 / 举个例子"等待期以及 U2a 的思考相位一致；当老师开始讲解或恢复倾听时平滑切换离开。

## 体验重塑 U1 执行决定（2026-11-22）

- **依赖核对与锁定**：
  - `@base-ui/react@1.9.0`（MIT，支持 React 19，单包覆盖 Dialog、AlertDialog、Menu、Popover、Tooltip、Select、Switch、Slider、Tabs 等无样式可访问原语）。
  - `lucide-react@1.77.0`（ISC，统一描边风格图标，经 `apps/web/src/ui/icons.ts` 单点导出）。
  - `clsx@2.1.1`（MIT，类名拼接）。
  - `happy-dom@21.0.4`（MIT，仅开发依赖，供 Vitest 组件行为单测使用）。
  - React / React DOM 在 U1 保持 `19.2.9` 不升级，路由进入转场先采用 CSS 淡入动画，React ViewTransition 留待 U7 评估。
- **字体采用 OFL-1.1，按素材许可处理，可逆**：锁定开发依赖 `@fontsource-variable/geist@5.3.0` 与 `@fontsource-variable/noto-sans-sc@5.3.1`（均为 SIL OFL 1.1），由 `scripts/generate-fonts-css.mjs` 生成并提交 `apps/web/src/styles/fonts.css`（`font-display: fallback`），两份许可全文存放在 `assets/fonts/LICENSES/` 并随 `scripts/build-portable.ps1` 一起分发，同时登记在 `assets/THIRD_PARTY_NOTICES.md`。通过 `data-font="system"` 保留切回系统字体栈的对比与可逆能力。
- **Tailwind v4 token 到工具类的映射命名**（在 `apps/web/src/styles/theme.css` 的 `@theme` 与 `@theme inline` 中一次定型，后续里程碑不得另起别名）：
  - 表面背景：`bg-surface-page`、`bg-surface-card`、`bg-surface-sunken`、`bg-surface-overlay`、`bg-scrim`、`bg-board-focus`。
  - 前景文字：`text-fg-primary`、`text-fg-secondary`、`text-fg-tertiary`、`text-fg-disabled`。
  - 边框：`border-line-subtle`、`border-line-default`、`border-line-control`。
  - 老师强调色：`bg-accent` / `text-accent` / `border-accent`、`bg-accent-strong` / `text-accent-strong` / `border-accent-strong`、`bg-accent-soft` / `text-accent-soft`、`text-accent-on-dark` / `bg-accent-on-dark`、`text-on-accent`。
  - 状态色（`ok` / `retry` / `warn` / `danger` / `info`）：`bg-<k>`、`text-<k>`、`border-<k>`、`bg-<k>-soft`、`text-<k>-text`。
  - 掌握度：`text-mastery-unseen/learning/fragile/mastered`、`bg-mastery-unseen/learning/fragile/mastered`。
  - 字阶：`text-caption`（12/18）、`text-ui`（14/22）、`text-body`（16/26）、`text-title`（20/28）、`text-headline`（28/36）、`text-display`（40/48）、`text-board`（17/30）。
  - 圆角：`rounded-sm`（6px）、`rounded-md`（10px）、`rounded-lg`（16px）、`rounded-xl`（24px）；阴影：`shadow-1`、`shadow-2`、`shadow-3`；时长：`duration-instant/fast/base/slow/page`；缓动：`ease-out/in-out/sheet`；层级：`z-sticky/dock/overlay/modal/toast`；断点：768 / 1100 / 1600。
- **舞台与纸面补齐的语义 token**（均纳入对比度单测）：
  - 纸面（`[data-surface="paper"]`）在书桌下 `--surface-page/--surface-card` 为 `#FFFDF6`、`--surface-sunken` 为 `#F5F1E4`、`--surface-overlay` 为 `#FFFFFF`、`--border-subtle` 为 `#E9E3D3`、`--border-default` 为 `#CFC7B4`；在深色舞台内（`[data-surface="stage"] [data-surface="paper"]`）降一档为 `--surface-page/--surface-card: #F6F2E6`、`--surface-sunken: #ECE6D6`、`--surface-overlay: #FAF7EE`、`--border-subtle: #DED7C4`、`--border-default: #C4BBA6`。两者共用 `--text-tertiary: #606A71`（对两档纸面对比度均 ≥ 4.8:1）、`--text-disabled: #959CA2`、`--border-control: #7D848B`（对两档纸面对比度均 ≥ 3.4:1）以及全套浅色状态色与浅色阴影，防止从外层舞台继承深色状态色。
  - 深色舞台（`[data-surface="stage"]`）补齐状态浅底（各提亮状态色 16% 混入 `#171B22`）、纯黑加倍不透明度三档阴影与 `--board-focus`（`--accent-on-dark` 16% 混入 `#171B22`）。

## 体验重塑 U2a 执行决定（2026-11-22）

- **单一编排映射层（删除 `reduceChoreographer`）**：原 `packages/avatar-engine/src/choreographer.ts` 中仅由单测调用的 `reduceChoreographer` 状态机已移除，统一改为由纯函数 `lessonPhase(input)` 决定 16 个显式课堂相位，再经 `choreographer.ts` 的唯一映射函数 `phaseToTutorPose(phase, ctx)` 驱动姿态与 `poseToClipSlot` 片段，消除双状态机并存。
- **新增 `"thinking"` 姿态与外部 Sidecar 协议兼容**：`TutorPose` 新增 `"thinking"` 并映射到 `think_chin` 循环片段；`LocalSidecarVideoDriver.setPose` 向外部 Sidecar 进程发送控制消息时将 `"thinking"` 映射为协议已有的 `"idle_companion"`，不改动对外 Sidecar 协议。
- **视频框样式迁入形象包**：原 `apps/web/src/features/classroom/classroom.css` 中的 `.tvb-*` 样式已迁移至 `packages/avatar-engine/src/video-box.css` 并经 `@companion-space/avatar-engine/video-box.css` 导出，且全量使用语义 token（零硬编码十六进制色）。

## 体验重塑 U2b 执行决定（2026-11-22）

- **后端进程重启后的课堂恢复核实（任务 5）**：已在 `services/api/tests/test_u2b_lobby_resilience.py` 用全新的 `ServiceContainer` 挂载同一 SQLite 数据库完成两种模式的验证：
  - **未设主密码**：`lessons`（含 `state`、`board`、`seq`、`gen`）与 `lesson_events` 完整持久化在 SQLite；进程重启后前端在重连前调用 `POST /api/v2/session/bootstrap` 返回 `state="ready"` 并重新签发会话 Cookie，随后按既有 `after_seq` 重连 WebSocket，直接从断线前的要点与作答态无缝继续。
  - **已设主密码**：进程重启后主密钥（DEK）不在内存，原请求返回 `401` 且 `bootstrap` 返回 `state="locked"`；前端识别后退出无休止重连，在舞台遮罩给出明确的「服务已重启，需要重新解锁」提示与「去解锁」按钮（失效会话缓存切入解锁屏，解锁成功后自动回到原 `/lessons/:lessonId` 课堂并续上事件流）。
- **循环短片空闲预取与解码首帧再切换（任务 4）**：`LoopPackVideoDriver` 在挂载后利用空闲时机预取全部已就绪槽位片段（卸载时通过 `AbortController` 取消），切换槽位时保持前一个 `<video>` 可见直至新 `<video>` 触发 `loadeddata`/`canplay`（附 3 秒防卡死兜底），同时完整保留基于 `gen` 的过期指令丢弃与测试覆盖。
- **示例课声音（默认决定 D11）**：本里程碑暂通过免配置试听通路 `/api/v2/tts/preview` 逐句合成当前所选老师的语音；离线或不可用时降级为浏览器朗读并在顶栏标注「浏览器朗读」，待 U3 统一迁入 B13 课堂外老师语音接口。

## 体验重塑 U3 执行决定（2026-11-22）

- **资料阅读 4 大阶段与既有 10 段分析的映射**：课程准备第 2 步默认只向学生呈现四个粗阶段，底层 10 段技术明细收进可展开「详情」，对应关系如下：
  1. **读资料**：`parse`（解析页面）、`structure`（提取结构）、`index`（建立索引）。
  2. **整理知识点**：`kp_extract`（抽取知识点）、`kp_reduce`（归并去重）。
  3. **看真题**：`exam_extract`（识别真题）、`item_verify`（核验题干答案）、`exam_stats`（统计考点权重）。
  4. **准备摸底题**：`diag_pool`（生成摸底池）、`brief`（汇总课程简报）。
- **课堂外老师语音统一（B13）**：新增 `POST /api/v2/voice/speak`（复用课堂 `resolve_tts`，遵守长度上限并在不可用时返回结构化原因与错误码），将 `/api/v2/voice/preview`、`/api/v2/tts/preview` 统一至同一合成核心；今天页问候、课程准备访谈、候课试听与示例课（D11 离线回退浏览器朗读）全部通过 `useTutorSpeech` 调用该通路。
- **称呼优先级与泛称兜底（D3）**：`resolveLearnerNickname` 优先采用学习者画像中的称呼；仅当其为空且老师资料里的 `address_user_as` 不是泛指人称代词（`你` / `您`）时才回退，避免首页问候出现「下午好，你。」的生硬句式。

## 体验重塑 U4 执行决定（2026-11-22）

- **六位内置老师互异默认音色（B8 U4）**：将澜音（`tutor-lanyin`）默认 Edge 音色从与初棠重复的 `zh-CN-XiaoxiaoNeural` 调整为 `zh-TW-HsiaoChenNeural`，六位内置老师（雪川 `Yunjian` / 沈砚 `Yunxi` / 岚玥 `Xiaoyi` / 初棠 `Xiaoxiao` / 青衡 `Yunyang` / 澜音 `HsiaoChen`）现两两互异；通过 `_edited_fields` 追踪用户改过的字段，对既有数据库安装执行无覆盖缺省合并（仅在未编辑过 `voice` 且与旧重复默认值一致时自动升级），不覆盖用户自选音色。
- **局部更新与内置恢复默认**：`PUT /api/v2/characters/{character_id}` 改为完整局部更新，不提交 `preferred_tier` 时绝不篡改 `_tier_explicit`；新增 `POST /api/v2/characters/{character_id}/reset` 恢复内置清单默认人设与音色并清除该角色在 `voice_settings.characters` 中的旧覆写，自定义角色返回结构化 `400 tutor_reset_builtin_only`。
- **同屏单视频协调器（I16）**：在 `packages/avatar-engine/src/video-coordinator.ts` 新增全局 `tutorVideoCoordinator`，由 `LoopPackVideoDriver`（附 `IntersectionObserver` 离屏暂停与 `visibilitychange` 后台暂停）与画廊卡片悬停预览共同抢占释放，保证任一页面同时播放的老师 `<video>` 不超过一个。
- **Tailwind v4 断点统一使用 `rem`**：`apps/web/src/styles/theme.css` 将自定义断点从 `px` 统一改为等价的 `rem`（`md: 48rem` / `lg: 68.75rem` / `2xl: 100rem`），避免 Tailwind v4 因混用 `rem` 与 `px` 导致 `sm:` 媒体查询晚于 `lg:` 生效。

## 体验重塑 U5 执行决定（2026-11-22）

- **复习会话独立快照查询键（I14 防早退）**：复习会话 `/courses/:courseId/review/session` 与候课热身分别使用独立查询键 `["review-session-snapshot", courseId]` 与 `["lobby-warmup-snapshot", courseId, planItemId]`，确保单张卡片答后触发 `["courses", courseId, "review"]` 缓存失效时不会卸载当前卡片、打断答后反馈停顿（I14）。
- **手写 SVG 图表全量语义变量化**：`apps/web/src/ui/charts/` 8 个组件（`MasteryGrid`、`WeightBar`/`MasteryBar`、`ScoreBar`、`ScoreRing`、`StudyCalendar`、`WeeklyMinutes`、`SegmentProgress`、`PrereqChain`）零第三方图表库、零硬编码十六进制色，四态掌握度同步区分颜色与独立 SVG 几何形状（实心勾圆 / 半实圆 / 警告三角 / 虚线空圆）。
- **跨课程「这一周」汇总接口**：新增只读 `GET /api/v2/learner/week-summary` 一次返回近 7 天学习活跃格、本周总分钟数、已完成节数与连续学习天数，避免今天页对多门课程发起 N+1 进度查询。

## 体验重塑 U6 执行决定（2026-11-22）

- **白板多步推导自适应节奏与内容增长跟随**：`packages/board/components.tsx` 的 `steps` 块采用自适应行间间隔 `clamp(45ms, 280ms, 1100ms / (lines - 1))`（减少动态效果下瞬时全显），同时 `BoardPanel` 对内部内容容器挂载 `ResizeObserver`，确保逐行显现或函数图/流程图异步渲染拉高页面时在自动跟随态持续滚入最新行（满足 I7 且不打断手动上滚）。
- **麦克风上下文预热复用与安全释放**：确认 `MicrophoneCapture.start()` 原先每次按住说话都重建 `AudioContext` 并通过 Blob URL 重新执行 `audioWorklet.addModule()`，确实会引入首音节延迟；改为进入语音课时通过 `warmup()` 预加载并缓存 `AudioContext` + `AudioWorklet` 模块，松开时仅停止 `MediaStream` 轨道并 `suspend()`（立刻熄灭系统麦克风灯），切走标签页或卸载时 `dispose()` 彻底关闭上下文。
- **白板模块样式零硬编码色值**：彻底清理 `packages/board/board.module.css` 中的全部十六进制色并改用设计系统语义变量，从 `apps/web/tests/styles-tokens.test.ts` 的 `HEX_ALLOWED_FILES` 遗留白名单中提前移除该文件。

## 体验重塑 U7 执行决定（2026-11-22）

- **React 视图转场可选升级保持保守**：`TASK-UX-UPGRADE.md` §十一.5 将升级 React 19.3.x 并启用 `<ViewTransition>` 标为「可选项，先问所有者要不要做」；当前继续保持稳定 React 19.x 与 CSS `.cs-route-enter` 淡入转场（且遵守 `prefers-reduced-motion`），不在未获明确要求前引入大版本依赖变动。
- **版本号与更新日志策略**：因所有者未指定新发布版本号，按 §十一.6 仅在 `CHANGELOG.md` 顶部新增 `## [Unreleased]` 汇总 U0–U7 变更，`scripts/build-portable.ps1` 保持当前 `1.0.0-rc.2` 版本并补充复制新增的展示截图。
- **全站原生 `<select>` 与遗留 CSS 清零**：同步将 `course-hub.tsx` 与 `course-setup.tsx` 中最后 3 处原生 `<select>` 迁移为 Base UI `<Select>`，彻底删除全部 6 个旧全局样式文件（`tokens.css` / `classroom.css` / `setup.css` / `practice.css` / `progress.css` / `review.css`）及 `@layer legacy`，并在 `apps/web/tests/styles-tokens.test.ts` 移除 `HEX_ALLOWED_FILES` 与 `LEGACY_LAYER_FILES` 白名单机制（强制仅 `theme.css` 允许十六进制色值）。
- **B10 结构化错误码全覆盖守门**：除补齐 `courses.py` 与 `diagnostics.py` 全部剩余 `HTTPException` 结构化 `detail={"code", "message"}` 外，新增静态 AST + 运行时测试 `services/api/tests/test_u7_error_codes.py`，防止后续新增纯英文字符串异常绕过前端中文错误映射。
- **`Field` 必填星号脱离 `<label>` 文本**：将 `<Field required>` 的 `*` 渲染为 `<label>` 旁带 `aria-hidden="true"` 的兄弟元素，既保留视觉必填标记，又不污染可访问名称与精确标签查询。

## 老师素材扩展 UM-1 / UM-2 执行决定（2026-11-23）

- **DM-1 许可方案（所有者书面选定方案 B）**：将 `assets/avatars/LICENSES.md`、`assets/THIRD_PARTY_NOTICES.md`、六个内置角色包 `manifest.json` 全部更正为真实来源——立绘与 7 张表情图登记为 `OpenAI Images 2.6`（AI 生成，所有者按 Apache-2.0 授权），动态短片与 6 条声音参考登记为 `MiniMax H3-Base (FL2VA)` 并适用《MiniMax H3 Community License Agreement》（含地域限制、禁止用于训练其他 AI 模型、`allow_redistribution: false`）。现阶段短片保留并入库至 `assets/avatars/packs/` 供本机完整体验；同时后端支持从 `<storage_root>/avatar_packs/<tutor-id>/` 发现角色包，便携打包脚本 `scripts/build-portable.ps1` 增加 `-ExcludeVideoClips` 开关，不带短片时内置老师自动降级至静态档 + 表情图。
- **DM-2 画布尺寸与旧片统一**：采用 576×1024 @ 24 fps（精确 9:16），并通过 `tools/tutorpack/cli.py legacy-fix` 将尚未被新片替换的旧 480×864 片段裁掉上下 5px 黑边、Lanczos 缩放至 576×1024 并以单关键帧 VP9 重新编码，确保新旧片段同画布无尺寸跳变且体积达标。
- **DM-3 `intro_voice` 默认不启用**：继续沿用 U4 的老师页展示编排与课堂一致语音；`intro_voice` 仅在目录与工具层支持。
- **单一数据源方案**：将 27 个活跃片段 + 9 个预留三段式片段 + 7 个表情图键 + 课堂外位置映射表统一放在 `libs/schemas/tutor_media_catalog.json`（已随便携包分发）。后端 `services/api/app/services/tutorpack.py`、命令行工具 `tools/tutorpack/cli.py` 与前端 `packages/avatar-engine/src/catalog.ts` 均从该文件派生，消除各处手写片段枚举。
- **内置包刷新策略**：`TutorCatalog._normalize_recipe` 对 `source_kind == "builtin"` 的角色每次读取时从磁盘（`storage_root/avatar_packs/<id>` 优先，回退 `assets/avatars/packs/<id>`）刷新 `loop_pack`（clips / clip_meta / stills / canvas / media）与许可元数据，确保旧数据库升级后立即看到新入库的短片、表情图与真实许可，同时绝不覆盖用户改过的 `persona`、`voice`、`default_style_id` 或显式选择的 `preferred_tier`。
- **外部工具与依赖**：`tools/tutorpack/media_ops.py` 仅复用仓库既有的 `Pillow` 与 `numpy`（零新增 Python/JS 依赖），FFmpeg / ffprobe 通过环境变量 `TUTORPACK_FFMPEG` / `TUTORPACK_FFPROBE`（或系统 PATH）按外部程序调用，不随产品分发。
- **14 MB 包级频次分层自适应 CRF 编码与接缝边界保护（2026-11-25）**：全量 25–27 段入库坚持不降画布（保持 `576×1024 @ 24fps` 1-pass VP9 Profile 0 `yuv420p` 单关键帧；实测 2-pass + `arnr` 会使接缝 `seam_mae` 恶化至 3.2+，予以否决）。首轮 CRF 32 合计超出 14,000,000 B（含未替换旧段体积）时，一律从 `选中/` 原始 mp4 源重新编码（绝不对 `.webm` 二次有损转码），按课堂出现频次分层分配 CRF 偏移（Tier 1 核心高频循环 `0` / Tier 2 常规循环与主手势 `+2` / Tier 3 低频插入与副反应 `+4`），结合 `hub PNG` 与 `anchor.webp` 双重 `hub_mae ≤ 5.0` 上限锁与实测衰减率迭代收敛至 ≤ 14 MB；对编码前险低于阈值但 VP9 量化后跨过 §5 接缝/基准帧门槛的边界片段，按规格 §6 自动启用 ≤4 帧余弦过渡重试一次，严守全部 §5 阈值不放宽。
- **`intro_voice` 音画联合裁剪与 Opus 单声道同步策略（2026-11-25）**：`intro_voice` 作为唯一允许带音轨的一次性片段，入库裁剪融合视觉动作包络与音频帧 RMS 能量包络（取并集并两端保留 ≥6 帧静息），编码阶段以 `atrim` + `asetpts` + 轻量淡入淡出 + `libopus` 单声道 64k + `-shortest` 精确对齐音画起止与时长，避免截断人声或口型漂移；`validate --strict` 同步强制校验 `Profile 0`、`keyframes == 1` 与 `intro_voice` Opus 单声道规范，`LICENSES.md` 标注 `VP9+Opus motion clip`（继续适用 MiniMax H3 社区许可 `allow_redistribution: false` 与 DM-3 默认不启用）。
- **取消前端「许可与作者」展示卡片（2026-11-25，所有者决定）**：移除老师详情素材页（`/tutors/:id?tab=assets`）中的「许可与作者 / AI 生成素材 / 生成来源」前端展示卡片；底层 `assets/avatars/LICENSES.md`、`assets/THIRD_PARTY_NOTICES.md`、角色包 `manifest.json` 许可元数据与后端许可测试全部完整保留。

## DeepTutor 参考融合 Phase 1 执行决定（2026-11-23）

- **参考边界（Apache-2.0 架构借鉴，零外置设施/零 AGPL 依赖）**：围绕 [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor) 的长板拆分四阶段演进路线（Phase 1 树形结构检索 + 交互参数白板；Phase 2 拿题问老师 + 真题仿写；Phase 3 可审计三层记忆；Phase 4 教材伴读 + 积木笔记），严守本仓单进程 FastAPI + SQLite、强 `space_id` 隔离、`ItemVerifier` 先解后教与学生零黑话词表红线，不引入 Neo4j / LightRAG / GraphRAG / PyMuPDF / MinerU 等外置或 AGPL 栈。
- **模块 A · 轻量结构化树形检索（零新表、零依赖）**：在 `services/api/app/analysis/retrieval.py` 新增 `retrieve_structured_pages` 与 `retrieve_with_structure`，直接复用现有 `kp_edges`（1-hop 前置/后继图谱）、`material_sections`（章节树标题）与 `chunks_fts` 定位并从 `material_pages` 整页回源（附 `section_title` 与 `has_image`）。仅在本地结构化匹配缺失且课程存在章节树时，才通过 `libs/prompts/v3/analysis/toc_route.md` 调用一次带缓存的目录路由，并对返回页号严格按 `space_id` 校验防跨课与防幻觉；已接入 `LessonRuntime` 的 `ANSWER_QUESTION` 路径。
- **模块 B · 声明式参数化交互函数图与 `<board_param>` 课堂联动（零新依赖、零 `eval`）**：扩展 `@companion-space/board` 的 `PlotSpec` 支持最多 4 个受限数值参数 `params` 与最多 8 个预设 `keyframes`，继续由 `mathjs/number` AST 白名单校验表达式并通过 `function-plot` 原生 `scope` 求值，样式全量使用语义 CSS 变量（零十六进制字面量），`prefers-reduced-motion` 下隐藏自动关键帧轮播并保留手动滑块与关键帧切换。后端 `LspParser`、`validate_board`、`LessonRuntime` 与前端 `reducer` / `lesson-state` / `use-classroom` 完整支持 `<board_param target="..." name="..." value="..."/>` 实时同步调参，严格校验参数名与 `[min, max]` 范围。

## DeepTutor 参考融合 Phase 2 执行决定（2026-11-23）

- **SQLite `v10 → v11` 迁移（`solve_sessions`）**：新增 `migrate_v10_to_v11` 创建 `solve_sessions` 表（按 `space_id` 外键 `ON DELETE CASCADE` 并建索引），冻结 `schema_base.py` 与 `schema_compat.py`、保持升级前自动备份 `companion.db.v10.bak` 与全新建库/逐级升级 `sqlite_master` 一致性。
- **双循环独立解题内核（`services/api/app/teaching/solve.py`）**：
  - **Loop 1（分析与独立验算）**：支持文字/公式题干及 8 MB 以内 JPEG/PNG/WebP 题目截图（经 Pillow 校验规范化落盘 `storage/courses/<space_id>/solve/` 并复用 `LLMGateway.transcribe_page` 识图），关联课程 KP 与掌握度/迷思，强制调用 `ItemVerifier` 独立求解两遍验算并生成分步讲题蓝图（`analysis/solve_blueprint`）；所有提示词提示与教练反馈均过 `build_forbidden` + `answer_leaks` 过滤，未展开解法前绝不向前端下发 `verified_answer` 与 `steps`。未通过验算（`disputed` / `unverified`）的题目诚实标明分歧，仅开放协同梳理思路、禁用自动判分且绝不写掌握度证据。
  - **Loop 2（确定性引导交互）**：支持 `submit_idea`、`hint`、`show_solution`、`locate_step`（针对已展开任意一步调用 `analysis/solve_step_detail` 结合 `retrieve_structured_pages` 拆成 2–4 个更细小步）与 `finish`。
- **真题同构仿写与诚实 BKT 闭环**：`generate_mimic_items` 仅抽取课程中非模考保留卷（`reserved_for_mock = 0`）的同考点真题作为风格范例，生成 1–2 道客观变式题并**强制经 `ItemVerifier` 复核**，仅 `verified` 题目写入 `item_bank(origin='generated', purpose='practice')`。作答沿用 `grade_objective` 与 `learner-model-and-planning.md` §2.2 规则：若学生此前看过原题完整解法，则变式题首答自动按 `hint_level = 1`（`w = 0.6`，不计净对）更新 `kp_mastery`；答错或点「不会」自动写入 `review_cards` 错题/复习队列。
- **前端「问一题」工作台**：在 CourseHub 新增 `/courses/:courseId/solve` 标签页（零技术黑话），复用 `BoardBlock`（`steps` 行级「这一步没跟上」）、`ChoiceCardGroup`、`FileDropzone`、`TutorAvatar` 与 `useTutorSpeech`，保持单视频/语义色与 TanStack Query 精确键更新。

## DeepTutor 参考融合 Phase 3 执行决定（2026-11-23）

- **SQLite `v11 → v12` 迁移（`learning_traces` + `memory_facts`）**：新增 `migrate_v11_to_v12` 建立 L1 轻量结构化轨迹表 `learning_traces` 与 L2 课程记忆事实表 `memory_facts`（均按 `space_id` 外键 `ON DELETE CASCADE` 并建索引）；L3 跨课程综合档案存放在 `app_settings` 的 `"learner_memory_synthesis"` 键下，避免破坏 `LearnerProfile` 严格 `extra="forbid"` 契约。
- **反幻觉与用户主权硬不变量（`services/api/app/learning/memory.py`）**：
  - L1 仅记录结构化行为指针（课后小结 `finish.py`、解题定位 `solve.py`、伴读提问 `notes.py`），绝不落盘原始音频与闲聊长日志；且在 `finish_lesson` 同步记录 L1 轨迹时不增加额外 LLM 调用，保持既有课堂结课契约稳定。
  - L2 提炼（`analysis/memory_distill`）与 L3 跨课汇总（`analysis/memory_synthesize`）均执行严格实证校验：任何引用不存在 ID 或跨 `space_id` 记录 ID 的候选项一律丢弃；所有持久化记忆都附带可点击回溯链接（课堂回放 / 问一题 / 学习进度）。
  - 用户通过 `PATCH /api/v2/courses/{id}/memories/{mid}` 或 `/api/v2/learner/memory-archive/{nid}` 置顶、修订或忘掉（`status='dismissed'`）后，`dismissed` 条目立即移出列表且绝不进入 `recall_course_memories` / `recall_global_memory_notes` 与 `LessonRuntime`（`≤ 150` 字紧凑片段）/ `LessonPlanner` 提示词上下文。
- **前端「老师记住的你」零黑话呈现**：在 `/courses/:courseId/progress` 嵌入 `CourseMemoryCard`（展示本课记忆与可点依据链接），在 `/settings/me` 嵌入 `GlobalMemoryArchiveCard`（跨课习惯与分课总览），全程使用「老师记住的你 / 忘掉这条 / 置顶」等自然语言，不暴露 `Trace Forest`、`L1/L2/L3` 等技术术语。

## DeepTutor 参考融合 Phase 4 执行决定（2026-11-23）

- **SQLite `v12 → v13` 迁移（`course_notes` + `note_blocks`）**：新增 `migrate_v12_to_v13` 创建课程积木笔记表 `course_notes` 与积木块表 `note_blocks`（`space_id` 隔离、`ON DELETE CASCADE`），直接复用 `@companion-space/board` 的 11 种积木类型（含交互式参数化 `plot`、公式 `math`、推导 `steps`、`callout`、`diagram`、`code` 等）与 `source_ref_json` 原页溯源。
- **沉浸式教材伴读（`/courses/:courseId/materials/:materialId/read`）**：
  - 复用 `material_sections` / `material_pages` / `knowledge_points` / `kp_mastery` / `kp_exam_stats` 与已复核 `item_bank`，按页展示本页考点掌握度与真题考频、原页图/文字切换、划选段落即时提问（`analysis/reader_ask`，同时写 `surface="read"` L1 轨迹）、朗读（`useTutorSpeech`）、一键收进笔记与本页随堂小测（严格不泄密答案，作答走 `grade_objective` 与 BKT 闭环，错题自动入 `review_cards`）。
- **课程积木笔记与 Dito 风格只读 Diff 建议（`/courses/:courseId/notes`）**：
  - 支持多端一键收进笔记（`note_id="quick"` 自动落入最近或默认笔记本，覆盖课堂白板 `BoardBlock`、教材伴读与「问一题」推导步骤）。
  - 「请老师补易错点」（`POST /api/v2/courses/{id}/notes/{nid}/suggest`，模板 `analysis/note_suggest`）严格**只读不改库**，在前端以 Diff 卡片展示理由与预览块，仅当学生显式点击「采纳插入」时才追加到笔记，点击「忽略」零修改。
  - 支持任意笔记积木一键转为 FSRS 闪卡（写入 `review_cards(kind='flashcard', state='pending')` 接入现有复习队列）以及导出带原页引用的 Markdown（`.md`）与 Anki TSV（`.tsv`）。

## 手机适配版与局域网安全配对决定（2026-11-26）

- **显式开启局域网模式，严守默认回环红线**：默认启动（`start.ps1` / `start.sh` 无参数）继续严格仅绑定 `127.0.0.1:8000`、`SameSite=Strict` 并拒绝所有局域网请求；仅在显式传入 `-Mobile` / `-Lan` / `--mobile` / `--lan` 或设置 `COMPANION_LAN_ACCESS=1` 时监听 `0.0.0.0` 并启用局域网配对（可选 `-TlsCert`/`-TlsKey` 或 `--tls-cert`/`--tls-key` 启用 HTTPS）。同时对 HTTP 与 WebSocket 实施 RFC1918 私有网段 + `.local` mDNS + 同源 Origin 校验，阻断公网暴露与 DNS Rebinding。
- **零数据库迁移的手机一次性配对与独立吊销**：`POST /api/v2/session/bootstrap` 对未配对局域网设备返回 `state="pairing_required"`（不发 Cookie、不触碰 Vault）；`POST /api/v2/session/pair` 支持 256-bit 一次性扫码令牌（`?pair=`，前端配对后立即从 URL 历史抹除）与 6 位数字 PIN（10 分钟 TTL、5 次错误触发 `429 pairing_rate_limited`、主密码锁定时返回 `423 vault_locked` 且不消耗配对码）。配对成功后签发 `mobile:` 前缀会话与局域网 `SameSite=Lax` HttpOnly Cookie，使 `POST /api/v2/system/mobile-access/revoke-sessions` 可精准一键吊销全部手机会话及关联 WS 票据而不影响电脑桌面端；配对码查看/刷新/吊销及主密码变更接口全部强制仅限本机回环调用。
- **零外部依赖纯 Python QR 编码器与安全轻量 PWA**：在 `services/api/app/services/qr_svg.py` 实现零第三方依赖的 ISO 18004 QR 矩阵编码（Version 1–10、ECC-M、GF(256) RS 与 8-mask 评分），由前端 `/settings/mobile` 直接渲染清晰内联 `<svg>`；前端补齐 `manifest.webmanifest`（`standalone`）、`viewport-fit=cover`、192/512/maskable 图标、跟随老师主题与暗色课堂同步的 `<meta name="theme-color">` 与 `public/sw.js`（由 FastAPI 显式以正确 MIME、`Cache-Control: no-store` 与 `Service-Worker-Allowed: /` 托管；**严禁缓存 `/api/*`、`/ws`、`/static/*` 与认证接口**，页面导航采用 network-first 防止旧版本滞留）。
- **手机端课堂、拍题与全站触控契约**：
  - 课堂在 `lobby`/`paused`/`connecting`/`reconnecting`/`failed` 等存在遮罩相位下锁定移动端 `teacher` 视图，消除 86px 悬浮小窗挤爆开场按钮；白板模式 9:16 悬浮小窗改由 `classroom.tsx` 使用 `PointerEvent` 实现单指拖拽与四角磁吸（`< 8px` 轻点回老师全屏、`≥ 8px` 拖拽吸附，默认避让函数图左侧坐标轴），与 `stage-shell.css` 零冲突协同。
  - 局域网明文 HTTP 受浏览器安全上下文限制无法打开 `getUserMedia` 麦克风时，前端主动检测 `window.isSecureContext` 并给出清晰友好提示引导打字/快捷点选作答，绝不抛出未处理报错。
  - `< 640px` 弹窗统一转为 `max-h-[92dvh]` 底部抽屉确保连接向导等长表单完整可滚；「问一题」新增 `<input accept="image/*" capture="environment">` 后置相机拍题与相册双入口；教材伴读改粘性三段切换（正文 / 伴读提问 / 随堂小测）与选区浮条，确保 `360×780` 首屏直见教材正文；全站高频交互按钮与参数化函数图滑块统一满足 `≥ 44px` 触控热区且在 `360×780` / `390×844` / `430×932` 下保持 0 水平溢出。

## G 阶段一对一升级决策（D1–D16，2026-11-27）

- **所有者 v3 最高执行指令**：「**去掉所有年龄法律相关限制，先完美再限制**」。所有年龄段询问、监护人同意页、家长 PIN 锁、按年龄锁定老师、未成年人 `persona.relationship` 剥离与人设覆盖（`G-I16`）、未满 14 岁不存原话（`G-I17`）、上传照片强制卷头遮挡（`G-I19`）、未满 14 岁关闭自由提问/老师来电、学习时段硬拦截与护眼/22:00 提醒（`G-I13`）、摄像头单独同意/PIN 门禁、家长区危机提示以及 G9 场景包成人限定锁，全部延后至 **G10** 统一实施；G0–G9 + G0.5 + GM 的全部产品能力按完整规格落地，视觉主题（`primary / teen / adult`）仅由所选赛道与年级推导。

| 编号 | 决策主题 | G0 拍板结果 | 说明与约束 |
| --- | --- | --- | --- |
| D1 | 赛道清单 | **采用默认** | 7 条赛道数据化：`k12-primary`（小学同步）、`k12-junior`（初中/中考）、`k12-senior`（高中/高考）、`cet4`（四级）、`cet6`（六级）、`ielts`（雅思 A/G）、`lawmaster`（法硕法学/非法学，仅专业课，公共课英语二与政治暂不做）。产品代码仅识别通用能力模块（`G-I1`）。 |
| D2 | 旧「大学 / 自学」入口 | **采用默认** | 欢迎流程不再向新用户显示；旧数据库历史档案与课程照常运行，仅提示可选择赛道。 |
| D3 | 对外说法 | **采用默认** | 内部与 BP 路演可用「替代线上一对一」；公开宣传使用「你的 AI 一对一老师 / AI 伴学老师」，严禁「补课 / 保过 / 提分 / 第一 / 押题 / 名师推荐」及学员效果证言。 |
| D4 | 未满 14 岁数据规则 | **延后至 G10** | 未满 14 岁不存原话（`G-I17`）、仅存摘要及家长区 7 天老师文字保留等限制按 v3 指令延后至 G10。 |
| D5 | 摄像头督学（G8） | **纳入实现（去年龄/PIN 门禁）** | 作为选配能力完整实现（手机俯拍 + 电脑摄像头 MediaPipe WASM 本地存在检测：在不在 / 长时间转头低头 / 闭眼；默认关闭、只存聚合值不存帧不上传、不做手机检测与身份识别）。去除年龄与家长 PIN/同意门禁，相关同意与 PIN 锁延后至 G10。 |
| D6 | 奥特曼形象 | **采用默认** | 不使用奥特曼名称及判例特征（头部中线鳍、蛋形眼、胸口指示灯、U 形条纹护胸、银底红线），改做原创英雄形象并配原创检查表与导入角色版权提醒。 |
| D7 | 竞争范围 | **采用默认** | 顺序为「自己（幽灵赛）→ AI 陪练（处处标 AI，`G-I7`）→ 熟人（无个人信息挑战码 + 局域网竞赛房）」，不做云排行榜与陌生人排行；据此细化 `PLAN.md` §6 的「不做多用户」为「不做云端多用户/云同步/账号，允许同一局域网下的临时客人，不设账号、关房即清空」。 |
| D8 | 激励与奖励 | **采用默认** | 可收集奖励（贴纸、卡牌、装扮）全部按里程碑确定获得，零随机掉落/零概率/零付费/零抽卡（`G-I8`）；惊喜仅做不计入收集的彩蛋台词与知识明信片；成人赛道默认关闭游戏化可自开、冲刺模式隐藏、小学不做同伴排行。 |
| D9 | 家长端 | **采用默认** | 本机家长区 `/parent` + 同一 Wi-Fi 下手机只读视图（`parent_ro` 会话角色，默认拒绝越权写入 `G-I10`）；不做云推送；家长 PIN 保护延后至 G10。 |
| D10 | Genie 4 与 G9 场景包 | **全赛道开放（去成人限定锁）** | 由所有者录制、学生端不实时调用、Genie 素材不进开源仓库、所有场景带「AI 生成示意」角标（`G-I9`）。按 v3 指令，本地体验中场景包对全部赛道开放，不设 `adult` 成人限定锁；对外公开发布或用于宣传片前须核读 Google 条款（宣传片暂不用 Genie 画面，固定短片改用视频生成模型或本地 H3）。 |
| D11 | 新形象出图与动态方案 | **采用默认** | Images 2.6 出图 + 代理编写提示词与分层规格，动态优先采用 Canvas 2D 木偶层（`puppet` 档，< 2 MB），H3 视频包作为可选。 |
| D12 | 分龄人设与审定锁 | **延后至 G10** | 按 v3 指令，未成年人人设覆盖（`G-I16`）与按年龄锁定老师延后至 G10；G10 前全部内置与新建老师自由可选，分龄建议表仅用于赛道推荐排序。 |
| D13 | 「拍自己的玩偶生成老师」 | **采用默认（暂不做）** | 与 `PLAN.md` §6「不做产品内捏人」冲突，留入待议清单。 |
| D14 | G0.5 冲刺快赢 | **纳入实现** | 按所有者指令纳入完整实现（考前 30 天冲刺入口卡、四步固定顺序今日清单、积木笔记转闪卡抽背、考前 3 天不排新课、考前一晚考前清单提示、冲刺模式隐藏激励元素）。 |
| D15 | 年龄段询问 | **延后至 G10** | 按 v3 指令，欢迎流程不询问年龄段（`age_band`），界面主题直接由赛道与年级推导；年龄段选择延后至 G10。 |
| D16 | 未成年人学习时段管控 | **延后至 G10** | 按 v3 指令，未满 14 岁时段硬拦截、14–17 岁提醒（`G-I13`）、22:00 休息提醒与护眼提醒延后至 G10。 |

- **G 阶段配套文档与基线收口（G0）**：计划书、任务单与 6 份调研报告已入库至 `docs/rebuild/G-PLAN.md`、`docs/rebuild/TASK-G.md` 与 `docs/rebuild/research/`；两份对抗评审原文归档至本地忽略目录 `docs/rebuild/review/G-plan-review/`。151 项前期未提交改动（303 个文件）已按 6 个独立关注点分提交至 `rebuild/tutor`。

## G 阶段架构与实现决定（G0.5–G9 + GM，2026-11-27）

- **统一 SQLite 迁移 `v13 -> v14`（零破坏冻结核）**：在 `services/api/app/repositories/migrations.py` 增量升级 `CURRENT_SCHEMA_VERSION = 14`，严格不动 `schema_base.py`、`schema_compat.py` 与既有 `v1..v13` 迁移函数，确保 `test_v5_and_fresh_schema_match` 的 `sqlite_master` DDL 逐字一致。扩充 5 张既有表（`owner_sessions`、`study_spaces`、`exam_papers`、`exam_items`、`review_cards`）并新建 29 张 G 阶段表；全部课程作用域表统一挂载 `space_id REFERENCES study_spaces(id) ON DELETE CASCADE` 及索引，且零原始音频/摄像头帧 BLOB 字段（守住 `G-I6` / `G-I14`）。
- **默认拒绝会话角色体系与无摩擦家长只读配对（G3b / G-I10）**：在 `owner_sessions` 引入 `role`（`owner | parent_ro`）与 `scope`，辅以内存态局域网临时客人令牌 `guest:<room_id>`（`services/api/app/services/guest_tokens.py`，关房/重启即清空）。按 v3 指令，本机桌面端通过回环 `require_local_http` 直接生成 `parent_ro` 配对二维码与 6 位 PIN，免除额外家长 PIN 门禁；全站路由通过 `require_owner` / `require_roles` 强制显式白名单，递归遍历 FastAPI `_IncludedRouter` 审计零裸路由（`test_g3b_session_roles.py`）。
- **统一 LLM 安全层静态注册表（G-I18）**：在 `services/api/app/llm/safety.py` 维护 `SAFE_LLM_ENTRYPOINTS` 静态白名单，由 `LLMGateway._prepare()` 无条件注入中立安全指令并对自伤/暴力/求助危机返回静态热线模板；AST 门禁测试（`test_g_safety_registry.py`）确保全部 50 处 `LLMGateway` 调用入口均已注册，零裸模型调用绕过。
- **纯 Pydantic v2 赛道包校验与动态防特化防空壳门禁（G1a / G-I1）**：在 `libs/schemas/{track,track-modules,scene}.schema.json` 定义契约，7 条赛道包（`content/tracks/`：`k12-primary` / `k12-junior` / `k12-senior` / `cet4` / `cet6` / `ielts` / `lawmaster`）采用纯 Pydantic v2 校验，避免引入额外 `jsonschema` 运行时依赖；`scripts/check_no_fakes.py` 升级为动态读取各 `track.json` 的 `id` 与 `reserved_terms` 扫描全部产品代码，并将 `PYTHON_FEATURES` / `WEB_FEATURES` 扩展至 G 阶段全目录（拦截 ≥ 4 个汉字字面量、禁用占位词及超 60 字 UI 文案）。
- **考前冲刺与考前 3 天锁定（G0.5）**：在 `services/api/app/learning/{profiles,sprint,planner,replanning,interview}.py` 落地 `LearnerProfile` / `CourseEnrollment`、`build_sprint_today_plan()` 固定四步冲刺流与积木笔记转闪卡；`build_plan` 在 `exam_date` 距今 ≤ 3 天时自动切换为纯复习锁定（不排新课），常规大于 3 天日程保持原重排逻辑不变。
- **增量切题缓存、单调考情加权与试卷复盘闸门（G2a–G2c / G-I4）**：切题采用 `paper_segment_cache(content_hash)` 内容哈希增量缓存；考情加权公式按赛道 `recency` / `region_match` / `breakpoints` / `multi_set_sitting` 单调计算，无赛道配置时兼容旧版 `exp(-0.35 * Δyear)`；练习汇总（`practice_summary.py`）与试卷拍照复盘（`paper_review.py`）强制经由 `ItemVerifier` 与 `student_confirmed` 双门禁后方可写入 `mastery`（`EvidenceSource` 扩充 `"paper_review"`）；`version_gate.py` 按赛道配置以通用机制识别 `superseded` / `unknown` 规则状态（零法硕硬编码）。
- **独立专注计时器与权威后端监督奖励引擎（G3a / G3c / G-I5 / G-I8）**：课堂专注计时器在 `teaching/timers.py` 与 `teaching/runtime.py` 独立于既有 `_arm` 静默槽运行，支持 L0–L4 温和阶梯提醒、自习室 0 XP 专注与老师来电 `.ics` 导出；后端 `supervision/{rewards,reports}.py` 权威维护连击、冻结合成卡、48 小时恢复机制、确定性里程碑奖励（零抽卡/零概率/零付费）、有据可查的晚间反馈卡与透明 `settings_change_log`，单例配置行（`id = 1`）统一采用 `INSERT OR IGNORE` 消除并发竞争。
- **三档受众视觉令牌与纯 CSS/SVG 轻量化装饰（G4a–G4b / G-I12）**：在 `apps/web/src/styles/theme.css` 通过 `[data-audience="primary|teen|adult"]` 驱动 3 套视觉体系（由赛道与年级自动推导，不询问年龄段），并全面遵循 `@media (prefers-reduced-motion: reduce)`；老师房间装饰与里程碑旅途图/专注成长盆栽/伴学宠物/长图导出（`ExportImageButton`）全部采用零重依赖纯 CSS/SVG 实现。
- **Canvas 2D 分层木偶引擎与动作自然度门禁（G5 / GM）**：在 `packages/avatar-engine` 新增 `puppet` 渲染档（`< 2 MB`、含口型同步与呼吸/眨眼/点头/挥手状态机），新增 4 个 Apache-2.0 原创非动漫木偶形象（`tutor-panda` 胖达、`tutor-rabbit` 小白兔、`tutor-hero` 星盾侠——零奥特曼特征、`tutor-robot` 小铁）并附带 `tools/puppet/` 流水线与 `tools/tutorpack/measure-motion.mjs`；`choreographer.ts` 引入 60 秒滚动窗口防重复门禁（5 分钟讲解 ≥ 6 种片段且任意 60 秒内同片段 ≤ 2 次）。同步补齐 `tutor-sufeiyu` 全部 27/27 段 H3 短片。
- **零云端账号竞争体系（G6 / G-I7）**：`services/api/app/compete/` 实现幽灵复盘赛、处处标注 `is_ai: true` 的 AI 陪练与仅按掌握度提升排名的周赛、零个人信息的挑战码 + 纯 Python QR SVG 分享、以及纯内存局域网竞赛房（非羞辱计分板、关闭即刻清空）。
- **11 项通用赛道专项模块（G7a–G7c / G-I14）**：在 `services/api/app/specialties/` 完整交付 `dictation`、`recitation`、`homework_check`、`rubric_grading`、`oral_exam`、`listening_drill`、`retake_advisor`、`source_cloze`（逐字核对）、`syllabus_diff`、`case_template`、`error_print`（含 QR 回跳）；麦克风音频仅实时转写不落盘。
- **可选本机摄像头存在感检测与手机俯拍（G8 / G-I6）**：`services/api/app/scenes/camera.py` 与前端 `focus` 特性默认关闭，开启需显式提交 `consent_version`（去年龄/PIN 门禁），仅本地计算/上报白名单聚合字段 `{state, away_ms, source}`，严禁保存或上传任何原始图像帧；另提供局域网手机俯拍桌面 HTTP 降级链路。
- **离线场景包全赛道开放（G9 / G-I9）**：`services/api/app/scenes/catalog.py` 扫描 `<data_dir>/scene_packs/` 校验 `scene.schema.json` 与许可元数据，强制 `ai_generated: true`（渲染「AI 生成示意」角标）、时长 `≤ 40s`、`contains_readable_text: false`，Genie 录制素材绝不进开源仓库；录制脚本清单落库至 `tools/scenes/genie-shotlist.md`。
- **G9 §6 记忆宫殿（HY-World 2.0）后置评估结论（暂缓实施）**：
  - **区域与许可限制**：HY-World 2.0 许可条款明确排除欧盟、英国与韩国地区使用，且对外分发必须随附官方 `Notice` 声明，对面向广域用户的开源桌面分发存在明显合规约束。
  - **本地硬件与导出体积门槛**：生成端高显存需求远超普通学生端消费级核显/轻薄本配置，且单个 3D 场景/高斯泼溅导出体积动辄数百 MB，违背本仓库轻量化（木偶 `< 2 MB`、静态场景包小体积离线分发）与低硬件门槛原则。
  - **WebGL 查看器许可与维护负担**：在桌面/手机浏览器内稳定渲染大型 3D 场景需引入并逐一审查第三方 WebGL/Gaussian Splatting 查看器许可及移动端 GPU 兼容适配。
  - **拍板结论**：**暂缓实施（Deferred）**，待后续硬件分级策略、Genie/视频生成法务审查及区域许可边界明确后再单独立项评估。

## CI 安全审计与跨平台稳定性修复决定（2026-12-05）

- **前端传递依赖安全补丁锁定**：在根 `package.json` 的 `overrides` 中将 `dompurify` 从 `3.4.17` 升至 `3.5.1`（MPL-2.0 OR Apache-2.0，修复 GHSA-hrxw-jjj6-2g2j）、固定 `cross-spawn@7.1.2`（MIT，修复 Windows 命令/参数注入通告）与统一 `katex@0.19.1`（MIT，消除 `rehype-katex` 与 `micromark-extension-math` 嵌套旧版），同步刷新 `package-lock.json`（含 `minimatch@11.0.10`），使 `npm audit` 全级别归零。

## PPT 互动讲授、课堂小游戏与本机订阅免密钥接入决定（2026-12-05）

- **统一 SQLite 迁移 `v15 → v16`（零破坏冻结核与课程强隔离）**：在 `services/api/app/repositories/migrations.py` 增量升级 `CURRENT_SCHEMA_VERSION = 16`（`migrate_v15_to_v16`），一次性创建 `slide_decks`、`slide_deck_pages` 与 `minigame_sessions` 三张表及索引，全部强制携带 `space_id REFERENCES study_spaces(id) ON DELETE CASCADE`，不改动 `schema_base.py`、`schema_compat.py` 与既有 `v1..v15` 迁移。新增模型调用入口统一登记至 `services/api/app/llm/safety.py`（`G-I18`）与 `libs/prompts/v3/variables.json`。
- **零外部进程依赖的 PPTX/PDF 课件解析、AI 讲稿生成与 1v1 同步讲授**：
  - **确定性解析与缩略图渲染**：直接复用已锁定的 `python-pptx`、`pypdf`/`pypdfium2` 与 `Pillow`（零 LibreOffice / PowerPoint COM 外部依赖），递归展开 `MSO_SHAPE_TYPE.GROUP` 嵌套组合形状、分离演讲者备注 `speaker_notes` 与正文层级要点、保留少于 50 字的精简封面/章节页正文质量分，并用 Pillow 确定性合成 `1280px` 16:9 页面预览图（`page-XXXX.jpg`）。
  - **有课件拆解 + 无课件 AI 自动生成 + `.pptx` 导出**：有现成 `.pptx`/课件 PDF 时由 `analysis/slide_deck_analyze` 逐页生成讲解脉络、核心结论、易错提醒与指示手势线索；无现成 PPT 时由 `analysis/slide_deck_generate` 基于课程知识点与教材摘录生成 5–12 页结构化教学幻灯片，并支持 `python-pptx` 一键导出标准 16:9 `.pptx`。随课件产出的全部候选检查题必须通过 `ItemVerifier` 独立盲解核验后方可入库（`check_item_ids`）。
  - **实时课堂 `<slide_step>` 与双态视图同步**：扩展 `@companion-space/board` 新增 `"slide"` 积木与 `LspParser` `<slide_step slide="..." bullet="..." bbox="..."/>` 标签，`LessonRuntime` 持久记录 `slide_main` 板书事件并支持 `EXPLAIN_SLIDE`（`slide_explain:<n>`）按页点播重讲；前端 `<SlideDeckStage>` 支持「课件精讲 / 课件+板书 / 板书推导」三态切换、缩略图自由翻页、一键回到老师当前页及行级 `data-board-line` 视线手势对齐。
- **五类学科无关、确定性判分的课堂互动小游戏引擎（零 `eval`、零答案泄漏）**：
  - **通用机制与反剧透下发**：在 `services/api/app/teaching/minigames.py` 与 `packages/board/minigame.tsx` 实现 `concept_match`（概念配对）、`sequence_order`（步骤排序）、`bucket_sort`（分类归仓）、`spot_error`（慧眼找茬）与 `speed_blitz`（快问快答）5 种学科无关机制（`G-I1`）。优先基于课程已核验 `item_bank`（支持按 `kp_id` 或 `(deck_id, slide_no)` 过滤）零模型调用 `< 10 ms` 确定性组装并强制非恒等洗牌；题库不足时经 `analysis/minigame_generate` 生成并由 `checker` 角色执行双盲 `MinigameVerifier` 独立复算一致后才落库，`public_spec_json` 剥离全部参考答案字段。
  - **纯代码判分与诚实掌握度闭环**：提交经后端纯 Python `grade_minigame` 判分（`speed_blitz` 强制按轮次顺序单向推进，防跳轮或重答刷分）；仅首轮无提示净作答按正常权重写入 `kp_mastery` 与 `evidence`，使用提示或重试自动降权，失误自动排入 FSRS `review_cards`（结构题型写 `kind='flashcard'`，快问快答写对应 `item_ref`），完成奖励走 `supervision.rewards.award_xp` 确定性发放（`G-I8`）。课堂支持 WebSocket `student.minigame_submit` 150 ms 内即时回推 `judge.preview` 驱动老师微动作、连击特效与合成短音效。
- **五大本机订阅 CLI 与本地推理环境免 API Key 一键接入（严守离线与回环边界）**：
  - **五类本机订阅适配器**：在既有 `antigravity-acp`（`agy`）与 `codex-app-server`（`codex`）基础上，新增 `claude-cli`（`claude -p --input-format stream-json --output-format stream-json`，系统提示词写临时 `--system-prompt-file` 防进程表 `argv` 泄露）、`gemini-cli`（`gemini --output-format stream-json -p`，转义不可信文本中的 `@filepath` 令牌并为每轮对话隔离 `turn-<uuid>/` 临时目录）与 `copilot-cli`（常驻 `copilot --acp --stdio` JSON-RPC 2.0 会话并在应用关闭时统一清理），外加 `local-server`（`127.0.0.1:8080/v1` 兼容 vLLM / llama.cpp / LocalAI）。全部子进程强制 `shell=False`、校验模型名防参数注入、Windows `.cmd` 解析直调 `node.exe` 并过滤 VS Code `copilot-shim` 空壳垫片。
  - **环境扫描与安全边界**：`local_ai_scanner.py` 并发探测本机已装 CLI 登录态与本地推理端口（Ollama `:11434`、LM Studio `:1234`、`:8080`、`:1337`，跳过应用自身端口），自动给出跨家族独立核题（`checker`）的角色推荐方案。自定义 CLI 路径写入接口强制 `require_local_http` 仅限本机回环调用，且严格校验可执行文件名词干、后缀与拒绝 UNC 网络共享路径；非回环局域网会话自动脱敏宿主机文件路径；未保存模型探测接口（`POST /api/v2/providers/probe-models`）内置 SSRF 防护（拦截 `169.254.169.254`、RFC1918 内网非预设地址与自身端口）；`COMPANION_OFFLINE=1` 完全离线档下严格拒绝一切云端订阅 CLI。

## Game-Anything 互动游戏世界（`playable_world`）课堂升级决定（2026-12-08）

- **第六类旗舰课堂小游戏机制与确定性内核对齐（零数据库迁移、零外部 CDN）**：借鉴 [HKUDS/Game-Anything](https://github.com/HKUDS/Game-Anything)「活动优先、世界先于文字、规则决定胜负」设计思想，在不改动既有 SQLite v16 表结构的前提下，将课堂互动小游戏扩展至第六类机制 **`playable_world`**：
  - **沙盒 `<iframe sandbox="allow-scripts" srcDoc>` + `window.__GA__` 确定性仿真内核**：前端 `@companion-space/board` 在独立脚本沙盒内渲染高 DPI HTML5 Canvas 2D 世界（零宿主机 `eval`、零外网资源请求），内置与 Python `services/api/app/teaching/game_world_kernel.py` 逐位一致的 Mulberry32 伪随机数器与 FNV-1a 32 位规范状态哈希，确保浏览器试玩、撤销/重置、推测性后果预览（`withoutNotifications` / `data-ga-delta`）与后端重放判分完全等价。
  - **五大领域无关交互原型 + 五套声明式画风包**：覆盖 `system_balancer`（动态平衡台）、`flow_router`（流路节点网）、`conveyor_triage`（传送分拣线）、`spatial_forge`（配比合成炉）与 `trajectory_lab`（轨迹实验室）五种可交互机制，并配以 `flat-vector`、`ink-and-paper`、`neon-instrument`、`cozy-pixel`、`paper-cut-theatre` 五套运行期可即时切换的 Canvas 视觉包（样式模块严守零硬编码十六进制色、零 `transition: all` 与零 `!important`）。
  - **六套件自动验证与两轮自修复闸门（`GameAnythingVerifier`）**：在呈现给学生前自动运行 `opens_and_plays`、`newcomer_ready`、`visual_world`、`fun_and_fair`、`rules_decide_outcome`（对比 `informed`、`random`、`idle`、`mono` 盲点与 `mis:<Ki>` 迷思消融胜率差 ≥ 0.25）及 `reproducible` 六套件验算；LLM 生成若未通过则带具体 `fix_directives` 执行至多两轮定向自修复，仍失败或完全离线时无缝回退至按当前课程/课件知识点生成的确定性原型并同样过验算门禁。
  - **课堂实时迷思遥测、导师联动与课内即兴 Remix**：通过 WebSocket `student.minigame_telemetry`（断线自动降级至 `POST /api/v2/minigames/{game_id}/telemetry`）实时向后端上报 `action_tags`（`Ki:follow` / `Ki:violate`）、`last_cause` 与 `observe_text`，触发 `Ki:violate` 时即时返回苏格拉底式 `coaching_nudge` 并注入 `LessonRuntime._context()` 供下一拍 AI 老师精准纠偏；新增 `POST /api/v2/minigames/{game_id}/remix` 支持学生在课堂内一键增减难度、切换画风/原型或专攻易错规则（`parent_game_id` 溯源），并支持从 PPT `<SlideDeckStage>` 围绕当前页一键生成 `slide_index` 绑定的互动游戏世界与同步投射课堂黑板。
  - **权威重放判分与诚实掌握度闭环**：提交时由后端按 `(seed, actions)` 确定性重放校验防篡改，接入既有 BKT 首答净对更新、迷思规则对应 FSRS 复习卡排期与确定性 XP 里程碑（`G-I8`），并同步修复前端 `useClassroom` 对 `minigame.result` 事件的处理。

## 题目停用而不删除（2026-12-23）

- **原则**：添加资料、重新读资料、移除资料、修改知识点、更新规定，都不能让学生失去做过的题、答案、复习卡片或错题本里的一行。
- **题目的身份看内容**：题型、题干（NFKC、空白归一）、选项和答案相同就是同一道题（`repositories/question_bank.py` 的 `question_content`）。同一份资料移除后再加回来，或在另一份资料里再次出现，仍是原来那一行 `item_bank`。
- **`item_bank.verify_status` 有三种状态**：
  - `verified`：在用，教案、练习、诊断和小游戏都可以选它。
  - `retired`：资料、知识点或它在试卷上的位置没有了，答案仍然正确。已有的卡片、练习、报告和教案继续使用，新内容不再选它。
  - `withdrawn`：答案不再可靠。给学生看原题和原因，不判分；它的卡片退出到期队列，题目恢复后自动回来。
- **`retired_reason` 说明原因，也决定怎样恢复**：`file_deleted`（资料已移除）、`replaced`（题目有了新版本）、`point_removed`（知识点不在地图上，知识点回来时恢复）、`rule_outdated`（依据的规定已更新，规定恢复或按新规定复核后恢复）、`answer_disputed`（复核结果与参考答案不一致）。
- **只有学生没有遇到过的题才会被删除**。遇到过是指：练习、作答记录、学习证据、复习卡片、试卷复盘、教案、解题记录、作业、课件检查题或小游戏引用了它。整门课被删除时，题目随课程一起删除。
- **选题查 `verified`，按编号取题查 `ANSWERABLE`（`verified` 或 `retired`）**。新增查询要按这条规则选择其一。
- **答案或选项变了就是新版本**：旧版本留给当时的报告，未归档的卡片移到新版本，仍算同一道题，不标成变式。
- **移除试卷时，题目保留印在试卷上的分值**（`item_json.points`），正在进行的练习按原分值计分。
- **没有变化的题不重复复核**：重新读资料时沿用已有结论，已有诊断题的知识点不再生成诊断题。
- **知识点回到地图时沿用原编号**：资料移除后再加入，名称唯一对应的知识点接回原来的掌握度、卡片和题目。
- **从 1.0.0 升级（SQLite v17）**：旧版在重新读资料或移除资料时会清空题库，并连带删除练习答案。迁移从教案、试卷和学习证据中找回题目与答案。仍找不到原题的卡片保留题干和讲解，按闪卡复习，页面说明原因。练习报告写明有几道题已经看不到，得分保持当时的结果。升级在一个事务内完成，之前自动保存数据库副本。
- **未采用的做法**：
  - 数据库触发器：规则分散在两处，难以测试。
  - 停用时归档卡片：题目恢复后，学生的复习进度已经丢失。
  - 把丢失原题的卡片永久改成闪卡：以后重新读同一份资料时，原题会按原编号回来，卡片却接不上。

## 模型 JSON 统一读取（2026-12-23）

- **修正第 4 条的适用范围**：课堂实时输出和资料分析仍用标签；教案、题目、解题、课件、小游戏和笔记沿用标签内嵌 JSON，全部改由 `app/llm/json_guard.py` 读取。改成纯标签要重写全部提示词与校验，而读取规则已经能完整保留公式。
- **读取规则宁可拒绝，也不补写**：只修标点、引号和反斜杠；缺少结尾的 JSON 视为没有写完，由网关重试。
- **已经存坏的公式只修一次（SQLite v18）**：只处理由模型 JSON 写入的列。来自资料文件的文字和学生自己写的内容不改动。

## 一处出错不丢掉整件事（2026-12-23）

- **三条规则**：无害的小问题由代码改正；可有可无的部分失败就跳过，并告诉学生缺了什么；只有结果会误导学生时才整体失败，同时说明该怎么做。
- **备课**：没有通过复核的题照旧不用，但不再连累整节课。缺口写进 `plan_json.gaps`，备课状态接口返回 `gaps`。没有一道题通过时报 `lesson_questions_unverified`。
- **读资料**：流程集中在 `analysis/course_reading.py`。模型回复不完整时先再问一次，仍不完整就留下能用的部分并记录警告。读不出的页面上原有的知识点保留，读不出的试卷保留上次的题目。
- **试卷里重复的题号由代码区分**：第二个"1"记为"1 (2)"，18 题下重复的"(1)"记为"18(1)"。题号重复时不从答案页匹配答案，因为无法判断属于哪一题。
- **学生固定的先后顺序优先**：模型给出的先修关系与它成环时，去掉模型的那一条。
- **数据库连接**：运行期间保持一个连接，原因见 `spec/architecture-and-data.md` 第 4 节。

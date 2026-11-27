# C · Genie 4 与世界模型调研（2026-11-27）

> 调研范围：Genie 4 事实核查、替代世界模型、教育依据、接入点子、奥特曼 IP 与 2D 动画运行时。
> 标注：【未核实】= 未能找到可靠来源确认。

## 1. Genie 4 事实核查

结论先行：**Genie 4 真实存在**，不是 Genie 3 的误称。2026-10-27 DeepMind 公布（研究预览），2026-11-18 在 Project Genie 向 Ultra 订阅者开放并发布模型卡，2026-11-19 上线 Gemini API（模型名 `genie-4`）。Genie 3 仍保留在 Project Genie 的模型选择器里。

**时间线**
- 2024-12-04 Genie 2；2025-08-05 Genie 3 公布；2026-01-29 Project Genie 在美国面向 Ultra（18+）上线，单次生成 60 秒；2026-05-19 扩展到全球 Ultra 订阅者并加入街景（Street View）能力；2026-10-27 Genie 4 研究预览；11-18 Project Genie 开放 Genie 4；11-19 Gemini API 开放。来源：https://blog.google/innovation-and-ai/models-and-research/google-deepmind/project-genie/ 、https://blog.google/innovation-and-ai/models-and-research/google-deepmind/project-genie-expands/ 、https://deepmind.google/blog/genie-4-a-new-generation-of-world-simulation/
  - 对本项目的含义：上线仅一周多，接口和条款都可能变动；任何接入都要做成可开关的可选模块（must-have 原则）。

**能力**
- 输入：文本、图片（API 要求 16:9 参考图）、实时键盘/鼠标动作；输出：720p、最高 24fps 实时视频 + 同步音频（48kHz 立体声）。来源：模型卡 https://deepmind.google/models/model-cards/genie-4/ ；API 文档 https://aistudio.google.com/docs/models/genie-4
  - 含义：画质够做"情境片段"背景，但 720p 不适合承载文字类教学内容。
- 原生音频：环境音、音乐、角色对白与画面同时生成（Genie 3 无此能力）。来源：https://deepmind.google/blog/genie-4-a-new-generation-of-world-simulation/
  - 含义：delighter——可用于英语情境听力（但对白准确性官方承认未解决，见下）。
- 会话中可随时输入文字"事件"改变世界（天气、光照、加入物体或角色、改变剧情）；控制为 WASD + 方向键。来源：https://blog.google/innovation-and-ai/models-and-research/google-deepmind/genie-4-now-available-project-genie/ ；https://support.google.com/labs/answer/16875695?hl=en
  - 含义：适合"老师说一句、场景随之变化"的演示，但要靠我们在后台发送事件。
- Gemini 参与：Genie 4 构建于 Gemini Omni Flash 之上，由 Gemini 做推理与实时纠偏以保持连贯。来源：模型卡 https://deepmind.google/models/model-cards/genie-4/
- API 会话上限 120 秒，前 45–90 秒连贯性与物体恒存最好；Project Genie 中 Genie 4 无公开时长（第三方转述 DeepMind 说法"约一分钟"）；Genie 3 在 Project Genie 中单次可达 3 分钟并可串联多个世界、可用 360° 全景图做种子。来源：https://aistudio.google.com/docs/models/genie-4 ；https://www.toolbit.ai/blog/how-to-access-project-genie （第三方，"约一分钟"一说【未核实原文】）
  - 含义：一次只能做 1–2 分钟的"短场景"，不能当长课背景。

**获取途径与价格**
- Project Genie（labs.google/fx/projectgenie）：仅 Google AI Ultra 订阅者可创作，Pro 可排队；需 18 岁以上、个人 Google 账号；有每日用量上限（不公开具体数）；生成世界不消耗 AI 积分。来源：https://support.google.com/labs/answer/16875695?hl=en
  - 含义：**学生（尤其未成年人）不能自己用**；只能由"成年的你"在后台制作素材。
- Ultra 档位：第三方称有 5x/20x 两档，Google 页面对哪档包含 Project Genie 说法不一；起价约 $99.99/月（第三方数字）。来源：https://www.toolbit.ai/blog/how-to-access-project-genie 【未核实于 Google 官方定价页】
- Gemini API：`genie-4` 走 Interactions API（WebRTC/WebSocket，短期会话令牌），无免费档；输入 $1.50/百万 token，视频输出 $17.50/百万 token，折合约 **$0.10/秒、约 $6/分钟**；付费档数据"不用于改进产品"。来源：https://aistudio.google.com/docs/models/genie-4 、https://blog.google/innovation-and-ai/technology/developers-tools/genie-4-in-gemini-api/
  - 含义：若做"学生实时进入世界"，一节课 10 分钟场景≈$60，单用户本地应用无法承受；**只适合你离线预制片段**。
- API 服务区：美国、西欧、日本；东亚 RTT <150ms 时可用，区外延迟更高、可能掉帧。来源：同上 API 文档
- 地区：Project Genie 覆盖 140+ 国家；Google One 的 Ultra 售卖国家列表不含中国大陆；另有报道称预览初期欧盟不可用。来源：https://www.toolbit.ai/blog/how-to-access-project-genie ；https://techcrunch.com/2026/10/27/googles-genie-4-world-model-adds-audio-more-realistic-worlds-and-real-time-steering/
  - 含义：大陆学生端无法直连；**产品不能依赖学生在线调用 Genie**，只能把你导出的视频作为本地资产打包分发。

**导出、水印与条款**
- Project Genie 会话结束后可回看、**下载游玩视频**、分享链接、发布到社区画廊供他人重混。来源：https://support.google.com/labs/answer/16875695?hl=en
  - 含义：must-have 路径——你录制→下载 MP4→作为素材导入本应用。
- 所有视频与音频都嵌入 SynthID 隐形水印；输入输出经过安全过滤，违规时会话可能提前终止。来源：https://blog.google/innovation-and-ai/models-and-research/google-deepmind/genie-4-now-available-project-genie/
  - 含义：应在应用内标注"AI 生成场景"，与水印一致，不必担心水印影响画面。
- 输出所有权、商用/教育再分发许可、对未成年人展示的具体条款：Project Genie 引用 Google 生成式 AI 禁用政策与 Labs 条款，本次未逐条核读。【未核实】——建议你在下载用于开源发行前，阅读 Google Labs 条款与 Gemini API 附加条款中关于"生成内容"的段落。
  - 含义：开源仓库**不要直接收录 Genie 视频**，改为"素材包单独下载/用户自行导入"，降低许可风险。

**已知局限（官方承认）**
- 时间越长、提示编辑越多、移动越多，细节与物体恒存会漂移；复杂物理交互、实时音频准确性、**可读文字渲染**、空间精度、长期一致性仍未解决；还有相机延迟问题。来源：https://deepmind.google/blog/genie-4-a-new-generation-of-world-simulation/ ；模型卡
  - 含义：**不能用来教物理定律、地理事实或历史细节**，也不能让场景里出现需要阅读的文字（单词卡、法条）；只用作氛围与情境。
- 尚无技术论文与公开基准。来源：https://techcrunch.com/2026/10/27/googles-genie-4-world-model-adds-audio-more-realistic-worlds-and-real-time-steering/
- 替代：离线、定长片段生成与 4K 放大，官方建议用 Gemini Omni 1.2 Flash 而非 Genie 4。来源：https://aistudio.google.com/docs/models/genie-4
  - 含义：如果你要的只是"固定一段 8–20 秒情境视频"，Omni/Veo 类视频模型比 Genie 更便宜更可控；Genie 的价值在"可走动、可即时改"的录制。

## 2. 其他世界模型/3D 场景生成（替代或补充）

两条路线要分清：**A. 实时视频流**（Genie、Odyssey、Decart、Runway、Matrix-Game、HY-World 1.5）——输出只是视频，本地应用只能嵌入录好的 MP4；**B. 3D 资产**（Marble/Atlas、HY-World 2.0/1.0）——导出高斯泼溅（3DGS）或网格（GLB），可在本地 WebGL 查看器里离线自由漫游，长期稳定、无需联网。对本项目，B 路线更契合"本地优先 + 大陆可用"。

- **World Labs Marble**：付费 Standard 档可导出 SPZ/PLY 高斯泼溅、360 全景、碰撞网格；Pro 档才有高质量 GLB 网格与**商用权**；免费档只能生成不能导出。来源：https://docs.worldlabs.ai/marble/export/gaussian-splat ；https://docs.worldlabs.ai/marble/support/account-billing
  - **重大变化：Marble 与其 API 将于 2027-01-08 停服，已不再开放新账号注册，2026-12-08 起停止购买；文件 CDN 保留到 2027-02-28。** 来源：https://docs.worldlabs.ai/discontinuation
  - 对本项目的含义：skip——除非你已有账号且在 12 月前导出；不要把它写进 Gemini 的长期计划。
- **World Labs Atlas**（2026-09 发布）：多模态"全能"世界模型，可生成最长约 1 分钟、最高 1440p 的相机可控视频，并重建点云/高斯泼溅；目前仅限合作伙伴早期访问，官方称将驱动后续 Marble。来源：https://quantworlds.io/models/interactive ；https://www.waitwhichmodel.fyi/world-models （聚合站，【未核实于 World Labs 官方页】）
  - 含义：观望。
- **腾讯 HunyuanWorld 1.0**（2025-07 开源）：文本/图片→360° 全景"世界代理"→分层 3D 网格，可导出网格（日媒称支持 GLB/USDZ）。来源：https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0 ；https://cgworld.jp/flashnews/01-202508-HunyuanWorld.html
- **腾讯 HY-World 2.0**（2026-04-16 开源）：从文本、图片或视频生成/重建可编辑 3D 世界，输出网格、3DGS、点云，可导入 Blender/Unity/UE。来源：https://www.waitwhichmodel.fyi/world-models ；https://apidog.com/blog/project-genie-alternatives/
  - 许可（1.0 与 2.0 相同模式）：腾讯社区许可，**排除欧盟、英国、韩国**；中国大陆在许可地域内；月活超 100 万需另行申请；禁止用输出训练其他模型；分发时须附许可副本与 Notice 文件，并声明腾讯不背书。来源：https://github.com/Tencent-Hunyuan/HY-World-2.0/blob/main/License.txt
  - 含义：**delighter，首选的 3D 场景来源**——你在有 GPU 的机器上离线生成"古罗马广场/法庭/伦敦街头"等场景，导出 3DGS/GLB 作为可选素材包；需要在素材包里附腾讯许可文本。GPU 显存需求本次未核实【未核实】。
- **HY-World 1.5（WorldPlay）**（2025-12-17）：开源的实时流式世界模型，键鼠操控，24fps，发布的检查点为 480p。来源：https://worldmodelindex.org/ ；https://apidog.com/blog/project-genie-alternatives/
  - 含义：skip（视频流、本地需高端 GPU，学生 PC 跑不动）。
- **Skywork Matrix-Game**：1.0（2025-05）、2.0（2025-08，25fps 分钟级实时、基于 Wan、MIT）、3.0（长时记忆）、**4.0（2026-10-15，Apache-2.0，结合游戏引擎与因果视频模型；厂商称 RTX 5080 上 864×480 可达 67fps）**。来源：https://github.com/SkyworkAI/Matrix-Game/ ；https://matrix-game-v2.github.io/ ；https://apidog.com/blog/project-genie-alternatives/
  - 含义：许可最宽松，但输出是低分辨率视频流且偏游戏风格；skip（作为远期研究备选）。
- **Odyssey**：Odyssey-3 于 2026-09/10 发布；开发者 API 目前提供 Odyssey-2 Pro，每 50ms 出一帧，单连接上限 60 分钟，价格未公开。来源：https://apidog.com/blog/project-genie-alternatives/
- **Decart Oasis 3**（2026-06-10）：API 计价 $0.02/秒（60 秒 $1.2），新账号有免费额度；定位自动驾驶等物理 AI。来源：同上
  - 含义：比 Genie 便宜 5 倍，但同样是云端视频流、大陆可达性不明；skip。
- **Runway GWM Worlds 2**（2026-09-03，研究预览）：720p/24fps + 48kHz 音频，无预设时长；"WorldPrompt"=持久世界设定（场景、角色、规则）+ 带时间戳的文字事件流，角色可对话且口型匹配。来源：https://runway.com/research/introducing-gwm-worlds-2
  - 含义：其"设定 + 事件流"格式值得借鉴为我们自己的"情境剧本"数据结构（即便不用 Runway）。
- **Dynamics Lab Mirage**：2025 年热门，现官网跳转停放页，疑似停止运营。来源：https://apidog.com/blog/project-genie-alternatives/ ；https://worldsimulator.ai/world-models/
  - 含义：skip。
- 本地展示技术：3DGS 可在浏览器内用 WebGL 查看器渲染（如 World Labs 的 Spark、开源 gsplat 类库）。具体库与许可本次未核实【未核实】，建议 Gemini 选型时确认（MIT/Apache 优先）。
  - 含义：B 路线的落地关键，工作量中等（一个只读查看器组件 + 预设相机路径）。

## 3. 教育用途依据

总体判断：**沉浸场景主要提升兴趣、愉悦与"临场感"，对知识掌握的增益是小到中等，而且大多数证据来自 VR 头显而非桌面屏幕**；我们的应用是电脑窗口里的视频框，效果应按"偏小"预估。场景要服务于一个明确的学习动作（记、听、判、说），否则会变成"诱惑性细节"拖累学习。

**官方声称的教育用途**
- DeepMind 称 Genie 4 的可信测试者包括教育领域，但公开的案例集中在创意预演、游戏原型、新闻、仿真；没有公布具体教学案例或效果数据。来源：https://deepmind.google/blog/genie-4-a-new-generation-of-world-simulation/
  - 含义：我们没有现成的教学范式可抄，需要自己设计、小范围试。

**虚拟实地考察（virtual field trip）**
- 102 名初中生，用 VR 头显"考察格陵兰"对比看 2D 视频：临场感 d=1.43、愉悦 d=1.10、兴趣 d=0.57，即时测验 d=0.61、延迟测验 d=0.70；愉悦与兴趣是中介变量。来源：https://link.springer.com/article/10.1007/s10648-022-09675-4
  - 含义：delighter——"情境导入"放在一个单元的**开头**激发兴趣是有依据的；但对照组是 2D 视频，而我们本身就是 2D 视频，提升幅度不能照搬。
- 48 名七年级学生的社会科 VR 实地考察准实验：实验组成绩更高、认知负荷更低（小样本、短期）。来源：https://link.springer.com/article/10.1007/s10639-024-12682-3
- 元分析（35 项研究，2013–2019）：头显 VR 相对非沉浸方式整体效应很小（ES=0.24），对 K-12、科学类、仿真/虚拟世界类应用效果更大。来源：https://bera-journals.onlinelibrary.wiley.com/doi/10.1111/bjet.13023
  - 含义：别把世界模型当提分主力，定位为"动机与记忆钩子"。

**风险：临场感 ≠ 学习**
- CAMIL 模型：更高的视觉保真度与自主操控会提高临场感，但也会增加外在认知负荷；有研究发现看"最优路径的视频"比自己在 VR 里操作学到的事实性知识更多。来源：https://link.springer.com/article/10.1007/s10648-020-09586-2
  - 含义：must-have 设计原则——**场景片段由老师引导、预设镜头路线，不让学生自由乱逛**；一个场景只承载 1 个学习点。
- Mayer 综述：沉浸式学习的陷阱是让学习者分心于与目标无关的加工。来源：https://www.tandfonline.com/doi/abs/10.1080/10447318.2022.2108563
  - 含义：与"防走神"目标冲突的风险要正面处理：场景时长 ≤30–60 秒，结束立即接检查题。
- 2026 系统综述：130 项教育 VR 比较研究中，"媒体对比"设计仍常见，结论可迁移性有限。来源：https://www.tandfonline.com/doi/full/10.1080/10494820.2026.2617986
- 物理/史实错误：Genie 4 官方承认复杂物理、空间精度、文字渲染不可靠（见第 1 节）。生成视频对学生造成错误概念的实证研究，本次未找到【未核实】。
  - 含义：must-have——场景只用于"氛围/情境"，**不作为事实证据**；页面固定角标"AI 生成示意，非真实影像"；涉及物理/地理/历史的结论一律由老师口述 + 白板给出。
- 晕动症：本次未检索具体发生率【未核实】；桌面观看、预设平稳镜头可大幅降低风险（常识推断，未核实）。

**记忆宫殿（method of loci）**
- 元分析（13 项随机对照试验，以大学生为主）：位置记忆法本身有中等效应 g=0.65，但多数研究偏倚风险高。来源：https://www.connectedpapers.com/main/d14fc342e2d70a7ef7aa304444dcdac749ae279b （Twomey & Kroneisen）
  - 含义：**最值得做的结合点**——记忆法本身有效，虚拟场景只是降低"想象一座宫殿"的门槛；适合 CET/雅思词汇、法硕法条要件、历史时间线。
- VR 记忆宫殿：头显条件比桌面鼠标条件回忆准确率高 8.8%（84% vs 75%）。来源：https://link.springer.com/article/10.1007/s10055-018-0346-3
  - 含义：桌面版效果比头显弱，但桌面版仍有 75% 的回忆率，说明桌面记忆宫殿可用。
- VR 中让被试"点击把物体固定在位置上"（显式绑定）的组比对照组多记住 28% 的物品（d≈0.64）。来源：https://doi.org/10.1007/s41465-019-00141-8
  - 含义：must-have 交互细节——学生要**亲手把词条"放"到场景中的某个点位**，而不是被动看场景。这要求场景是可点选的 3D/全景（HY-World 导出或全景图），不是 Genie 视频。
- 2025 系统综述（35 项研究元分析）：VR 与记忆增强的总体效应 d=0.54，但存在显著发表偏倚。来源：https://www.tandfonline.com/doi/full/10.1080/10447318.2025.2530080
- 2026 新研究：用 AI 辅助为位置记忆法挑选合适物体/路线（CHI 2026 相关）。来源：https://doi.org/10.1145/3772363.3798815 （仅见摘要，结果【未核实】）
  - 含义：我们的老师（LLM）可以自动为每个词/法条生成"放在哪儿、什么夸张形象"的联想，是很自然的小巧思。

## 4. 给本项目的 8–12 个接入点子

**总原则（由第 1–3 节推出）**
1. 学生端**不实时调用 Genie**：大陆不在 Ultra 售卖区、API 服务区不含中国、Project Genie 要求 18+、API 约 $6/分钟。所有 Genie 内容都由你（成年人、有账号）**在 Project Genie 里录制→下载 MP4→作为素材导入**。
2. 素材与代码分离：开源仓库只放"素材清单 + 导入器"，视频放在单独的可选素材包（避免 Google 条款与再分发不确定性）。
3. 每个场景 = 1 个学习点 + 1 道紧随的检查题，时长 ≤40 秒，角标"AI 生成示意"。
4. 需要"可点、可放东西"的场景（记忆宫殿）用 **HY-World 2.0 导出的 3DGS/GLB 或 360 全景**，不用 Genie 视频。

| # | 点子 | 学生看到什么 | 内容怎么来 | 工作量 | 风险 | 优先级 |
|---|---|---|---|---|---|---|
| 1 | **场景素材库与"情境剧本"格式**（地基） | 无直接界面；老师在需要时自动调出合适片段 | 定义素材元数据：学科/单元/知识点/年龄段/时长/"AI 示意"标记/配套检查题；借鉴 Runway WorldPrompt 的"持久设定 + 时间戳事件"结构 | 低（后端 + 导入器） | 无 | **P0** |
| 2 | **单元开场"情境钩子"** | 新单元第一课，老师视频框切成 20–40 秒场景（如"走进江南水乡"导入《背影》前的时代氛围、"喀斯特溶洞"导入地理单元），结束老师提问"你注意到了什么？" | 你在 Project Genie 录制并下载；导入为素材 | 低 | 史实/地貌细节不准→只作氛围，事实由白板给出 | **P1**（有兴趣/保持率证据，见第 3 节 Makransky 2022） |
| 3 | **看图写话 / 情境写作**（小学看图写话、中考英语书面表达、CET/雅思写作 Task 引入） | 一段无声情境片 + 老师提示"用 5 句话描述发生了什么"；AI 批改 | 预录片段；可用 Genie 的"世界事件"录制前后对比（天晴→暴雨） | 低 | 画面中文字不可读（官方局限）→不放需要读的文字 | **P1**（直接对应考试题型） |
| 4 | **英语情境听说**（雅思口语 Part 2/3、CET 听力场景：机场、图书馆、租房） | 场景视频静音循环作背景，叠加我们自己的 TTS 对话与字幕；学生开口回答，老师追问 | 预录 Genie 片段**替换音轨**（Genie 原生对白准确性官方未解决） | 中 | 口型不对→用远景/第一人称镜头，不出现说话人特写 | **P1** |
| 5 | **记忆宫殿**（CET/雅思词汇、法硕法条构成要件、历史年代、化学元素） | 在一个 3D 房间/街道里按固定路线走，**亲手把词卡拖到点位**；LLM 为每个点位生成夸张联想；复习时 FSRS 提示"回到宫殿第 3 站" | HY-World 2.0 离线生成 → 导出 3DGS/GLB/全景 → 本地 WebGL 查看器 + 预设点位；或用 Genie 3 的 360 全景种子做全景版 | 中高 | 桌面效果弱于头显；腾讯许可地域限制（大陆可用）须附许可文本 | **P1**（证据最强：位置法 g=0.65；显式放置 +28%） |
| 6 | **法硕案情现场** | 刑法/民法案例题前，播放一段 30 秒"情景重现"（如便利店争执、借车未还），老师随后给出文字案情并问"有哪些法律关系/罪名争点" | 预录片段；人物必须是虚构、无可识别真人与品牌 | 低 | 不能让视频承担事实认定（细节会漂移）；暴力内容会被 Genie 安全过滤 | P2 |
| 7 | **"找茬：AI 哪里画错了"** | 播放一段含物理/常识错误的生成片段（物体穿模、影子方向不对），学生找错并用学过的原理解释 | 录制时刻意保留 Genie 的物理错误，并人工标注正确答案 | 低 | 若无讲解会强化错误概念→必须配标准答案与白板讲解 | P2（delighter：把模型缺陷变成批判性思维练习） |
| 8 | **专注后的"探索奖励"** | 完成一个 25 分钟专注块并答对检查题，解锁一段 30 秒"世界漫游"卡片（收集册：已解锁 12/40 个世界） | 预录片段库，随机掉落（可变奖励） | 低 | 奖励本身变成分心源→严格限时、只在休息时段出现、可在设置中关闭 | P2（与"防走神/动机"目标挂钩） |
| 9 | **导师角色的主题背景** | 毛绒玩偶老师在"玩具房"、原创超级英雄老师在"基地"、法硕老师在"模拟法庭"；背景缓慢视差/循环 | 你用 Genie 录制慢速环绕镜头做循环背景，或 HY-World 全景 | 低 | 背景过于花哨会抢注意力→降低饱和度、虚化 | P2（呼应"UI 太素"） |
| 10 | **"前后对比"概念演示**（地理气候、生物生态、化学反应宏观现象的示意） | 同一场景的两段：事件前/事件后（如"森林砍伐后下暴雨"），老师在白板上画因果链 | 在 Project Genie 用会话中提示事件录制 | 低 | 科学细节可能错→只演示"现象方向"，结论由老师给出 | P2 |
| 11 | **学生实时进入 Genie 世界**（直接接 Gemini API Interactions） | 学生用 WASD 实时走、说话改变世界 | 需要 Gemini API `genie-4`（**公开 API 已存在**，但：无免费档、约 $0.10/秒、服务区为美/西欧/日、中国大陆不可达、未成年人适用条款未核实） | 高 | 成本、合规、网络、分心 | **P3 / 暂不做**（仅保留为你个人演示的实验开关） |
| 12 | **Gemini API 自动批量生成场景** | 无（后台） | 理论上可用 API 脚本批量录制 120 秒会话导出视频；需你自己的付费 API 账号；是否允许保存并再分发输出需看 Gemini API 附加条款【未核实】 | 中 | 条款、成本 | P3 |

**给 Gemini 的落地顺序建议**：#1 素材元数据与导入器 → #2/#3（纯播放，最快见效）→ #5 记忆宫殿（单独一个 WebGL 组件）→ #4 → 其余作为可选彩蛋。

## 5. 两个小问题

### 5a 奥特曼 IP

**结论：不能用奥特曼形象或名称，哪怕是"像"；可以做"原创的变身英雄型老师"，但要主动避开法院列出的关键特征。**

- 权利人：上海新创华文化发展有限公司（SCLA）是奥特曼在中国大陆的独占被许可人，多起 AI 侵权案均由其起诉；原权利方为日本圆谷制作（Tsuburaya）。来源：广州互联网法院判决（中英对照）https://ia800409.us.archive.org/3/items/scla-v-ai-company-guangzhou-internet-court-02082024-with-english-translation/SCLA%20v%20AI%20Company%20Guangzhou%20Internet%20Court%2002082024%20with%20English%20Translation.pdf
  - 含义：任何商用或公开分发都需新创华授权，个人开源项目基本拿不到 → skip 真奥特曼。
- 新创华与奇奥天尊（UM 公司在国内的代理）之间长期存在权属纠纷；奥特曼汉堡商标案：2024-03 徐汇法院一审认定侵权，2025-09 上海知产法院二审维持，2026-06 上海高院驳回再审申请、确认新创华在境内商标独占权。来源：https://news.qq.com/rain/a/20260603A08MCF00 ；https://www.yicai.com/news/102848657.html （搜索摘要，逐条对应关系【未逐一核读】）
- **广州互联网法院 2024 年"奥特曼案"**（(2024)粤0192民初113号）：AI 绘画网站输入"生成一张戴拿奥特曼"即出图，法院认定侵犯复制权与改编权，判赔 1 万元，并要求关键词过滤达到"用户正常使用奥特曼相关提示词也生成不出实质性相似图片"的程度；还指出平台未设投诉机制、未提示风险、未显著标识。来源：同上判决 PDF；https://www.isc.org.cn/article/27946731365068800.html
  - 含义：must-have——我们的老师形象生成（Images 2.6 提示包）与用户自定义形象功能，**要内置 IP 关键词黑名单**（奥特曼/ultraman/迪迦/赛罗等）、风险提示与"AI 生成"标识。
- 法院列出的奥特曼美术形象关键特征：头部水晶向下延伸到嘴部的中线；对称横卧的椭圆蛋形眼；胸前凸起底座与指示灯（彩色计时器）；从双肩搭向胸前的 U 形条纹护胸甲；全身银底 + 红色线条。来源：同上判决 PDF
  - 含义：**原创超级英雄老师的避坑清单**——不用银红配色、不用蛋形发光眼、不用胸口计时灯、不用头顶中脊线、不用"光之巨人/M78/奥特"字样与变身姿势；"会变身的巨人英雄"这一题材属思想不受保护，具体视觉表达才受保护。
- **杭州互联网法院 LoRA 案**（(2024)浙0192民初1587号，二审杭州中院(2024)浙01民终10332号）：平台允许用户训练和发布奥特曼 LoRA 模型，构成帮助侵权，赔 3 万元；须删除奥特曼 LoRA 并停止相关发布服务；法院同时表示训练阶段在一定条件下可认定合理使用。来源：https://www.ciplawyer.cn/articles/155988.html ；http://www.bjwrlaw.com/c/292.html
  - 含义：若未来做"用户上传图片自定义老师"，要有投诉/删除通道与 IP 过滤，不要做公开分享形象的社区。
- 2026 年新创华起诉 3D 打印模型平台（含拓竹相关公司）的著作权案，7 月开庭，结果未知。来源：https://finance.eastmoney.com/a/202606153771559372.html 【结果未核实】
- 原创英雄型老师"安全"的操作建议（综合上述判例的推断，非法律意见）：① 先写设定（名字、来历、能力与学科绑定，如"公式骑士"），再画图；② 生成时负面提示词排除上述 5 个特征；③ 存档设计稿与提示词证明独立创作；④ 上线前用以图搜图自查相似度。【属推断，建议咨询律师】

### 5b 宽松许可的 2D 角色动画运行时

（Live2D 按仓库规则禁用，不讨论）

- **Rive**：运行时 MIT 许可，无版税、无运行时费用；支持位图与矢量同一骨骼绑定、网格变形、IK；内置"状态机"，动画与交互逻辑写在 .riv 文件里，Web/React 运行时现成。编辑器为付费 SaaS（价格本次未核实【未核实】）。来源：https://rive.app/rive-vs-spine ；https://rive.app/use-cases
  - 含义：**首选**。毛绒玩偶/吉祥物老师可拆成头、身、手、耳等图层做骨骼绑定，状态机里定义 待机/说话/思考/开心/鼓励/提醒走神 等状态，由前端按教学事件和 TTS 音量切换；比 9:16 视频循环更省体积、可实时响应。
- **Inochi2D**：BSD-2-Clause，用分层原画 + 参数驱动网格变形做"伪 3D"转头等效果（与 Live2D 同类思路）；可编译为 WebAssembly，0.9 起主发布含 wasm 与 JS 包装；用其工具做出的模型版权归作者，项目不主张所有权。来源：https://github.com/Inochi2D/inochi2d/ ；https://github.com/Inochi2D/inochi2d/wiki/Legal-Info
  - 含义：delighter/备选——适合"像 VTuber 一样的半身老师"，但 Web 端成熟度低于 Rive、需 D 语言工具链，制作工具 Inochi Creator 仍在开发；分发时须附 LICENSE。
- **Spine**：运行时许可（2026-11-14 更新）要求**每个使用产品的用户各自拥有 Spine 编辑器许可**，除非集成者本人持有编辑器许可并遵守编辑器许可第 2 节；且产品不得替代 Spine 编辑器；Essential/Professional 版适用于近 12 个月收入与融资低于 50 万美元的情况。来源：https://esotericsoftware.com/spine-runtimes-license ；https://rive.app/rive-vs-spine
  - 含义：skip——对开源、任何人可下载的项目，许可链条复杂，与开源理念冲突。
- **Lottie**（lottie-web）：MIT 许可，播放 After Effects 导出的 JSON 矢量动画。来源：https://github.com/airbnb/lottie-web 【许可依常识与仓库页，本次未单独检索】
  - 含义：适合 UI 微动效（打卡烟花、徽章、进度庆祝）丰富界面；不擅长分层位图的网格变形，不适合作为主老师形象。
- 组合建议：老师主体用 Rive（或保留现有视频方案作高质量形象），界面动效用 Lottie，Inochi2D 作为"半身拟真"备选。

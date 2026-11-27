# B 调研：海外产品机制、心理学、防走神监督、竞争设计与合规

> 调研日期 2026-11-27。非法律意见。标【未核实】者未能找到可靠出处或仅凭既有知识。
> 每条后附“对本项目的含义”：must-have / delighter / skip。

## 1. 海外产品机制

### Duolingo
1. **好友连胜（Friend Streak）**：可与最多 5 位好友共享连胜；官方博客称拥有至少 1 个共享连胜的学习者完成当日课程的概率高 22%（自报数据，未披露方法）。来源：https://blog.duolingo.com/friend-streak/ ；https://blog.duolingo.com/product-lessons-friend-streak/
   - 对本项目的含义：delighter。本项目单机无账号，可做“与家人/同学的口令连胜”（手机配对或导出码），或把“老师角色”当作共享连胜的另一方（“我和小熊老师连续 12 天”）。
2. **连胜冻结（Streak Freeze）**：漏一天时自动保住连胜，近期允许同时装备 2 个冻结；某作品集案例称其降低高风险用户流失 21%（来源可靠性低，【未核实】）。来源：https://blog.duolingo.com/how-duolingo-streak-builds-habit ；https://jiwonvyoo.github.io/portfolio/case/duolingo/duo.html
   - 对本项目的含义：must-have。现有连胜计数器应立刻加“请假卡/冻结卡”，降低连胜焦虑，且对未成年人更友好。
3. **节奏比冲刺更重要**：Duolingo 工程博客称一次性“刷”大量课程的用户比合理分配节奏的用户更容易流失；连胜机制被设计为鼓励每天少量。来源：https://making.duolingo.com/how-streaks-keep-duolingo-learners-committed-to-their-language-goals
   - 对本项目的含义：must-have。每日目标设“最低有效剂量”（如 10–15 分钟完成即算），超量不额外奖励连胜，防止考前通宵式刷题。
4. **连胜研究与里程碑动画**：Duolingo 公开过连胜研究与里程碑庆祝动画设计。来源：https://blog.duolingo.com/duolingo-streak-research/ ；https://blog.duolingo.com/streak-milestone-design-animation/
   - 对本项目的含义：delighter。7/30/100 天里程碑由老师角色专属动画庆祝（峰终效应）。
5. **联赛（Leagues）**：按周 XP 排名，前列晋级、末尾降级，共 10 个段位（学术附录描述）；“每组约 30 人”在本次检索中未找到官方原文【未核实】。批评：连胜越高越像在“打联赛保数字”而非学语言；联赛对休闲用户有压力。来源：https://arxiv.org/pdf/2203.16175 ；https://uxdesign.cc/3-reframing-streaks-on-duolingo-5-ideas-for-a-more-healthy-and-flexible-approach-to-language-8fd89545771e
   - 对本项目的含义：谨慎。XP 应主要奖励“有效学习”（答对检索题、复习到期卡），不奖励时长或刷简单题，避免 gamification misuse（该 arXiv 论文即研究用户为刷 XP 选最简单课的现象）。
6. **角色动画（Rive + 口型）**：Duolingo 课内角色由名为 Maker 的动画系统驱动，身体姿态与嘴型分为独立状态机；Video Call 中 Lily 接通时会拿起手机、歪头打招呼，2025-01 扩展到安卓并预告“表情化动画”。来源：https://blog.duolingo.com/world-character-visemes ；https://rive.app/blog/duolingo-s-ai-powered-video-call-brings-lily-to-life ；https://investors.duolingo.com/news-releases/news-release-details/duolingo-launches-ai-powered-video-call-android
   - 对本项目的含义：must-have（针对“动作刻板”）。思路是“身体循环 + 独立嘴型层 + 事件触发小动作（点头/歪头/思考）”分层叠加，而不是整段 9:16 视频切换；玩偶、超级英雄类形象用 Rive/Live2D 式 2D 骨骼更易做且口型可由 TTS 音素驱动。第三方教程称每角色 20+ 嘴型【未核实】（https://dev.to/uianimation/how-duolingo-uses-rive-for-their-character-animation-and-how-you-can-build-a-similar-rive-mascot-5d19）。

### AI 家教
7. **Khanmigo 苏格拉底式教学的“参与度”陷阱**：报道称当 Khanmigo 拒绝直接给答案、改为反问或给提示时，许多学生干脆不用了；2026 年 NBER 两年学校实验工作论文认为瓶颈在“学生是否真正使用”，而非能否接触到。来源：https://www.kqed.org/mindshift/66662/students-didnt-get-answers-from-khanmigo-they-didnt-want-its-questions-either ；https://www.nber.org/papers/w35620 ；https://www.future-ed.org/students-tried-khanmigos-ai-tutor-most-didnt-want-its-help/
   - 对本项目的含义：must-have。苏格拉底追问要“有梯度地放手”：2 次提示后给出完整示范再出同类变式题；提问要短、可点选（选择/填空），不要大段反问。动机设计（第 2 节）比教学法本身更决定成败。
8. **Khan Academy 2025-10 至 2026-04 产品测试**：把学生学习历史喂给 Khanmigo 带来收益；更快的模型在保持数学准确率的同时提升体验（公司自报）。来源：https://blog.khanacademy.org/?p=21314
   - 对本项目的含义：must-have。本项目已有“可审计学习者记忆”，应在每节课开头显式使用（“上次你在二次函数顶点式卡住了”），且注重首字延迟。
9. **Synthesis Tutor**：二手页面称其 2025 年收入过 1000 万美元、同比 4.5 倍，主打游戏化而非纯对话；无独立效果评估【未核实】。来源：https://v0-thevault.vercel.app/tools/khanmigo
   - 对本项目的含义：delighter。借鉴“可操作的交互小部件”（拖拽数轴、拼图式配平），而非纯聊天。
10. **Common Sense Media 风险评估**：认为 Khanmigo 为教育负责任地设计，但仍有风险。来源：https://institute.commonsensemedia.org/risk-assessments/khanmigo
   - 对本项目的含义：参考其评估维度做自查清单（未成年人内容安全、过度依赖）。

### 专注/陪伴类
11. **Focusmate（body doubling）**：随机匹配一位真人搭档，视频同步开工，时段 25/50/75 分钟（博客所述，请以官网为准）；公司自报 842 名会员平均“生产力提升 143%”，ADHD 用户调查 152%，均未经同行评审；维基称独立研究匮乏，2025 年 arXiv VR 研究（12 名 ADHD 被试）称效果“有人觉得有用、有人觉得分心”。来源：https://www.focusmate.com/?p=3865 ；https://en.wikipedia.org/wiki/Body_doubling ；https://arxiv.org/html/2509.12153v1
   - 对本项目的含义：must-have（低成本）。AI 老师在自习时“陪坐”：角色在画面里也在做自己的事（看书/写字），开头说出目标、结尾汇报，即可复刻 body doubling 的“开工声明 + 结束问责”结构，无需真人。
12. **YPT/열품타**：按科目计时、每日计划、学习小组可看到好友实时状态、同类别实时排名，并有“允许的应用”专注模式；排名算法未公开。来源：https://apps.apple.com/us/app/yeolpumta/id1441909643
   - 对本项目的含义：delighter。“自习室”模式：同类考生（如考研法硕）匿名在线状态需服务器，本项目可做“局域网/家庭自习室”或与“幽灵自己”比（第 4 节）。
13. **Finch**：养一只虚拟小鸟，完成小的自我照顾任务让它成长、出门冒险并带回故事；早晨情绪打卡驱动宠物探索；核心免费。来源：https://apps.apple.com/app/1528595748
   - 对本项目的含义：delighter，且与“玩偶形象”高度契合：老师角色（玩偶）会因为学生学习而“成长/解锁装扮/外出带回知识明信片”，奖励是关系与叙事而非抽卡。
14. **Forest**：专注期间种树、切出应用树会枯死（广为人知的机制，本次未单独检索来源【未核实】）。
   - 对本项目的含义：delighter，但对小学生要避免“惩罚性死亡”，改为“树暂停生长”。

### 竞争式学习
15. **Prodigy 的反面教材**：Common Sense Media 儿童评论、Trustpilot 与论坛普遍批评其从教育游戏变成“付费变强”，宠物进化与内容被会员墙挡住；维基称其因过量会员广告与免费增值设计受批评。来源：https://www.commonsensemedia.org/app-reviews/prodigy-kids-math-game/user-reviews/child ；https://en.wikipedia.org/wiki/Prodigy_Education
   - 对本项目的含义：must-have 原则。开源免费产品的天然优势：明确承诺“无内购、无会员墙、奖励只能靠学习获得”，可作为对家长的卖点。
16. Kahoot 幽灵模式已在第 4 节第 42 条核实；Blooket/Gimkit/Quizizz 的具体模式本次未检索，依既有知识【未核实】。
   - 对本项目的含义：delighter。“幽灵赛跑”最适合单机本地产品：与 7 天前的自己同一题组比速度和正确率。

## 2. 心理学依据 -> 设计含义

> 说明：标“经典结论”的条目是心理学教科书级共识，本次因调用预算未逐一检索原文，URL 为常见出处【URL 未在本次核实】；标有检索来源的条目已在本次核对摘要。

17. **课中插入小测减少走神（interpolated testing）**：Szpunar、Khan、Schacter 2013（PNAS）发现，在网课视频中插入记忆小测，可减少与任务无关的走神、促进记笔记、提升学习；作者综述还称能改善“预估成绩与实际成绩”的校准。但后续研究不一致：Jing 等 2016 年走神率无组间差异；Welhaf 等 2022 认为对注意力的帮助可能有限；2024 年 AUT 研究称文献结论“混合”。来源：https://psychology.fas.harvard.edu/publications/interpolated-memory-tests-reduce-mind-wandering-and-improve-learning-online ；https://sites.harvard.edu/schacter-memory/files/2022/08/jing2016-1-1.pdf ；https://cognitiveresearchjournal.springeropen.com/articles/10.1186/s41235-022-00372-y ；https://ojs.aut.ac.nz/pjtel/article/download/178/126
   - 对本项目的含义：must-have。每 3–5 分钟讲解后插入 1 道检索题（本项目已有“检查问题”，应改为固定节拍 + 不可跳过），即使对走神的效果有争议，对学习与自我校准的收益较稳定；这是“软监督”的首选，比摄像头更可靠、更无隐私成本。
18. **检索练习、间隔、交错（经典结论）**：Dunlosky 等 2013 年综述把“练习测试”和“分布式练习”评为高效用，“交错练习”中等效用。来源【URL 未在本次核实】：https://journals.sagepub.com/doi/10.1177/1529100612453266
   - 对本项目的含义：must-have（已部分具备 FSRS）。练习与模考默认交错不同题型（尤其数学、法硕主观题），并向学生解释“感觉更难=学得更牢”（desirable difficulties），防止学生因“交错时正确率下降”而沮丧。
19. **反馈时机（经典结论，结论有争议）**：一般认为对初学者、程序性技能宜即时反馈；对已有基础的记忆型内容稍延迟反馈不劣甚至更好【未核实】。
   - 对本项目的含义：must-have 简化版。课中检查题即时反馈；模考结束后集中反馈并附“错因分类”。
20. **成长型思维干预效果很小且有争议**：Macnamara & Burgoyne（Psychol Bull 2023）认为积极结果罕见且可能虚假，在确认确实改变了心态的 13 项研究（N=18,355）中平均效应 d=0.04 且不显著；Burnette 等的元分析认为对高风险/目标群体在高保真实施下约 d=0.14。来源：https://pubmed.ncbi.nlm.nih.gov/36326645/ ；https://pmc.ncbi.nlm.nih.gov/articles/PMC10495100/
   - 对本项目的含义：delighter 而非核心。老师角色用“过程表扬”（具体到策略：“你这次先画了受力图，所以做对了”）是零成本好习惯，但不要把“思维模式课程”当卖点；对学困生可能略有帮助。
21. **过程表扬 vs 人格表扬**：Mueller & Dweck 1998 发现夸“聪明”的孩子失败后更易放弃；本次未检索到复现情况【未核实】。
   - 对本项目的含义：must-have 文案规范：禁止“你真聪明”，改为表扬努力、策略、进步幅度。
22. **自我决定理论（经典结论）**：自主、胜任、关联三种需要被满足时内在动机更强。来源【URL 未在本次核实】：https://selfdeterminationtheory.org/
   - 对本项目的含义：must-have 设计框架。自主=让学生选“今天先学哪个/选老师形象/选讲解风格”；胜任=难度自适应、展示掌握度上升曲线；关联=老师角色记得学生、有人格和关系进展（Finch 式）。
23. **目标梯度与“赠送进度”（经典结论）**：越接近目标越努力（Kivetz 等 2006）；集点卡预先赠送 2 格比从 0 开始完成率更高（Nunes & Drèze 2006）【URL 未在本次核实】。
   - 对本项目的含义：delighter。每日任务条入课即送一小段进度（“已完成预习 1/5”），章节进度显示“距离掌握还差 3 个知识点”而不是百分比。
24. **损失厌恶与连胜焦虑**：连胜利用“怕失去”，但长连胜会把目标异化为保数字（见第 1 节第 5 条）。Mobbin 对 859 个连胜设计的调研标题即“连胜关乎失去”。来源：https://mobbin.com/blog/streaks-are-about-losing-a-study-of-859-streak-designs
   - 对本项目的含义：must-have 缓解措施：冻结卡、周连胜（每周达标 5 天即可）、断签后“修复任务”（补做一次复习即可恢复），对小学生默认不显示断签红色警告。
25. **可变奖励的伦理边界**：随机奖励（类似抽卡/开箱）对行为驱动强，但对未成年人存在成瘾风险；Prodigy 的付费随机/会员机制受广泛批评（见第 15 条）。
   - 对本项目的含义：只允许“惊喜但非赌博”：老师偶尔随机出现的彩蛋台词、知识明信片；严禁可重复抽取、概率展示、与付费或时长挂钩的随机奖励。
26. **执行意图（if-then 计划，经典结论）**：Gollwitzer & Sheeran 2006 元分析报告中到大效应（常引 d≈0.65），本次未检索核实。来源【URL 未在本次核实】
   - 对本项目的含义：must-have 且极便宜。每晚/每周计划时让学生填“当___（时间/场景）我就打开伴学空间学___”，并在该时间点手机推送。
27. **承诺装置**：学生事先自愿给自己设限（如“锁定本周 5 次复习，不完成则老师形象换成‘失望’皮肤一天”）。经典概念来自行为经济学（stickK 等）【未核实具体效果】。
   - 对本项目的含义：delighter，仅对高中/大学生（四六级/雅思/法硕）开放，小学生不使用负向承诺。
28. **诱惑捆绑**：Milkman 等 2014 实验中只在健身房能听的有声书使到馆次数提高 51%，但随时间衰减；后续 N=6,792 的大型研究效果约 10–14%，可持续到 17 周。来源：https://pubmed.ncbi.nlm.nih.gov/25843979/ ；https://faculty.wharton.upenn.edu/wp-content/uploads/2017/07/TemptationBundling.pdf
   - 对本项目的含义：delighter。“只有学习时才能听到”的老师专属故事连载/角色剧情章节，学完一节解锁下一段剧情。
29. **新起点效应（经典结论）**：Dai、Milkman、Riis 2014 发现新周、新月、生日、节假日后人们更倾向开始追求目标【URL 未在本次核实】。
   - 对本项目的含义：delighter。开学、周一、月初、生日、考后第一天由老师发起“重新开始”仪式，并重置周连胜而不惩罚过去。
30. **社会促进与 body doubling**：他人在场能提高简单/熟练任务表现（Zajonc 经典结论），body doubling 证据主要是自报与小样本（见第 11 条）。
   - 对本项目的含义：must-have 轻量版：“陪学模式”老师在旁边安静做自己的事，偶尔抬头点头。
31. **峰终定律（经典结论）**：人们对体验的记忆主要取决于最强烈时刻与结尾。
   - 对本项目的含义：must-have。每节课以一道“稳拿的成功题”+ 老师具体表扬 + 一句明天预告结束，不以错题结束。
32. **蔡格尼克效应（经典结论，复现证据较弱）**：未完成任务更易被记住/牵挂；2025 年前已有元分析认为“记忆优势”不稳定，但“想要回去完成”的倾向较稳定【未核实】。
   - 对本项目的含义：delighter。下课时故意留一个悬念问题“明天揭晓”，并在次日开场兑现。
33. **游戏化总体效果为正但小，排行榜需谨慎**：一项涵盖 35 项干预约 2,500 人的元分析发现游戏化对学习有显著但小的正效应；2026 年数学领域系统综述（Educational Psychology Review 38:16）认为游戏化促进动机与投入，仅 4 项研究报告负效应，并把强调持续同伴比较的排行榜单独讨论。关于“低分者是否受伤”“组规模”本次未检索到直接证据【未核实】。来源：https://link.springer.com/article/10.1007/S10648-019-09498-W ；https://pmc.ncbi.nlm.nih.gov/articles/PMC8037535
   - 对本项目的含义：竞争默认“与自己比”，同伴排行榜仅作为可选项，且只显示附近名次（见第 4 节）。

## 3. 防走神/监督技术

34. **MediaPipe Face Landmarker 能给什么信号**：官方指南称可输出人脸关键点、可选的 52 个表情 blendshape 分数（默认关闭）以及“面部变换矩阵”；没有直接给出 yaw/pitch/roll 标签，需要从矩阵自行换算头部姿态。blendshape 中含 eyeBlink 类（ARKit 风格）系第三方包描述。来源：https://ai.google.dev/mediapipe/solutions/vision/face_landmarker ；https://pub.dev/documentation/mediapipe_face_mesh/2.9.0/
   - 对本项目的含义：delighter（可选、默认关闭）。可在本地浏览器（WebAssembly/JS 版）计算三个粗信号：有无人脸（离开座位）、头部长时间大幅偏转/低头（可能看手机）、闭眼时长（犯困）。只输出“状态”，不存帧。
35. **许可证**：MediaPipe 框架本身为 Apache-2.0（既有知识）；本次检索未在官方页面直接看到 Face Landmarker 模型的许可证文字，需打开指南中的 Model Card 核实【未核实】。来源：https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker
   - 对本项目的含义：在集成前由执行方核对模型卡许可条款，并在仓库 THIRD_PARTY 声明中记录。
36. **“手机在手”检测的许可证陷阱**：Ultralytics YOLO（含自训练模型）默认 AGPL-3.0，除非购买企业授权；宽松替代：RF-DETR（多数尺寸 Apache-2.0，Roboflow 自述）、YOLOX（Apache-2.0，第三方对比文章所述）；RT-DETR 许可证未确认。COCO 数据集确有 “cell phone” 类（既有知识）。来源：https://www.ultralytics.com/license ；https://roboflow.com/model-licenses/yolo26 ；https://lightly.ai/blog/best-ultralytics-alternatives-in-2026
   - 对本项目的含义：skip 或后置。本项目若为非 AGPL 的开源许可，引入 Ultralytics 会传染；且手机检测误报高、算力消耗大。优先用“头部低垂 + 页面失焦 + 答题延迟”组合推断，不做物体检测。
37. **浏览器信号**：Idle Detection API 仅 Chromium 系支持（Chrome 94、Edge 114 起），Firefox 与 Safari 不支持，需要专门权限且须在安全上下文（HTTPS 或 localhost）；Page Visibility API（visibilitychange）与 window blur 为各浏览器通用（既有知识）。来源：https://developer.mozilla.org/docs/Web/API/Idle_Detection_API ；https://developer.chrome.com/articles/idle-detection ；https://caniuse.com/mdn-api_idledetector
   - 对本项目的含义：must-have（零隐私成本）。本项目在 Windows 本机用 Edge/Chrome 打开 localhost，三者都可用：切出标签页、窗口失焦、系统空闲（锁屏/离开）即可构成基础“在不在”信号。
38. **答题延迟信号**：检查题的作答时长异常长（如超过本人历史中位数 3 倍）且期间无键鼠活动，是走神的廉价代理指标（设计推断，非文献结论【未核实】）。
   - 对本项目的含义：must-have。与第 17 条插入式小测配合：走神时老师先“轻唤”（叫名字 + 简短提问），而不是警告。
39. **国内学习机的做法**：2025 年 Q1 学习平板销量 126.5 万台、同比增 29.4%（洛图科技，经澎湃/虎嗅报道）；2025-07 报道称各家功能高度同质（AI 批改、学情诊断、情绪识别、情感陪伴）；学而思 2026-07 的 T6 系列以“AI 双师课堂”提升专注，而非靠摄像头监测；本次未检索到讯飞/作业帮/学而思摄像头坐姿/专注检测的官方说明【未核实】。另有 GB/T 46348-2025《信息技术 学习、教育和培训 移动学习终端功能要求》将于 2026-05-01 实施（条款未检索到）。来源：https://www.huxiu.com/article/4527197.html ；https://www.ithome.com/0/983/289.htm ；https://news.sina.cn/sx/2026-03-14/detail-inhqxmst3504780.d.html
   - 对本项目的含义：情绪识别/情感陪伴已是学习机“标配卖点”，本项目的差异化在“老师角色人格 + 本地隐私”；坐姿/用眼提醒可作为 delighter（基于人脸框大小估算离屏距离），但需在执行前查阅 GB/T 46348-2025 原文看是否有相关功能要求。
40. **隐私优先设计原则（综合建议）**：默认关闭；开启需学生本人（14 岁以下需监护人）在设置里勾选；只在本地内存处理，不保存图像/视频、不上传；画面角落常驻“摄像头开启中”指示与一键关闭；只记录聚合统计（如“本节课离开 2 次”）并可一键清除；不对家长展示截图。依据：PIPL 对人脸等生物识别和未满 14 岁个人信息的敏感信息规定（见第 5 节）。
   - 对本项目的含义：must-have（若做摄像头功能）。
41. **准确度与误报**：头部姿态与闭眼判断在侧光、戴眼镜、低头写字（正常学习动作）时容易误报，“低头”既可能是看手机也可能是做草稿（设计推断【未核实】）。
   - 对本项目的含义：must-have 规则：任何摄像头信号只触发温和询问（“刚才在算草稿吗？”），绝不扣分、不进排行榜、不作为惩罚依据。

## 4. 竞争机制设计

42. **Kahoot 幽灵模式（现名 Play again）**：2015 年推出；同一测验重玩时把上次玩家作为“幽灵”加入，幽灵的答案与作答用时与上次完全一致，因此可异步进行；官方认证教程称玩家会专注于“和自己比”；可把幽灵链接分享给其他班级挑战；建议沿用同一昵称便于对比。来源：https://kahoot.com/blog/2015/03/20/introducing-ghost-mode-repetition-self-motivation/ ；https://support.kahoot.com/hc/en-us/articles/115000510968 ；https://kahoot.com/files/2020/09/Kahoot-Advanced-Certification-Master-Kahoots-with-Play-Again-Guide_0820.pdf
   - 对本项目的含义：must-have（最适合无服务器）。“和上周的自己赛跑”：同一知识点题组重做时，屏幕上显示过去自己的进度条/小人；还可导出“挑战码”（题组 + 自己的作答时间序列，JSON 或二维码），同学导入后与你的幽灵比赛——完全不需要服务器、不传个人信息。
43. **AI 对手（设计建议，非文献结论）**：由老师角色扮演“陪练对手”，其正确率被设定为略高于学生当前掌握度（如 +5–10%），并允许学生选择对手性格（稳健型/冒失型）。
   - 对本项目的含义：delighter。与“新形象”（如超级英雄、玩偶）结合：英雄形象当对手、玩偶形象当队友。
44. **团队/合作优于纯排名（综合第 33 条与既有研究印象【未核实】）**：游戏化总效应小；强调持续同伴比较的排行榜在综述中被单独讨论；合作目标（全班/全家共同完成 1000 题点亮地图）对低分学生伤害更小。
   - 对本项目的含义：must-have 方向：优先“家庭/小组共同目标”与“打败过去的自己”，同伴排名只做可选。
45. **排行榜的安全默认（设计建议）**：若做同伴榜，按“相近水平”分组，只显示前后各 2–3 名；按“掌握进步量”而非原始分或时长排名；每周重置；小学默认关闭。Duolingo 每组约 30 人的说法未核实【未核实】。
   - 对本项目的含义：delighter（中学以上、考证人群）。法硕/雅思等成年备考人群可开放更直接的排名。
46. **反模式**：按学习时长排名（鼓励挂机，YPT 类常见）、付费加速（Prodigy）、公开最后一名、连胜被打断时的羞辱性文案、刷简单题攒 XP（第 5 条）。
   - 对本项目的含义：must-have 禁止清单，写入设计规范。
47. **无中心服务器的竞争实现（设计建议）**：①本地幽灵；②挑战码/二维码交换（离线）；③同一 Wi‑Fi 下的局域网“自习室”（本项目已有手机局域网配对能力，可扩展为同网段多台电脑互相发现）；④可选的“周赛题包”由维护者在 GitHub 发布，学生本地作答后只生成一个可自愿分享的成绩卡图片。全部不需要账号、不采集个人信息。
   - 对本项目的含义：must-have 架构原则：竞争数据最小化，昵称可随机生成，14 岁以下不展示真实姓名与头像。

## 5. 合规要点（中国，非法律意见）

48. **不满 14 周岁个人信息 = 敏感个人信息**：国家网信办 2026-01 问答将其与生物识别、医疗、金融、行踪等并列；处理须取得监护人同意并制定专门处理规则，且须具备特定目的和充分必要性。来源：https://www.news.cn/politics/20260110/f08e925cb322436ca77d39962bd704aa/c.html ；https://www.allbrightlaw.com/CN/10475/C30A9F86B1EB8D8D.aspx
   - 对本项目的含义：must-have。尽管本项目完全本地、开发者不接触数据（是否构成“个人信息处理者”存在疑问【未核实】），仍建议首次启动时选择学段，小学/初中模式弹出“监护人知情同意”页，并提供“一键清除全部学习者记忆”。
49. **人脸信息**：报道引用的（征求意见稿阶段的）人脸识别管理规定要求处理不满 14 周岁未成年人人脸信息须取得父母或其他监护人的单独同意或书面同意；终稿条文需核实【未核实】。来源：https://news.ifeng.com/c/8S5WpeOzA0g
   - 对本项目的含义：摄像头监督若上线，对 14 岁以下必须有单独的监护人同意步骤；且本项目只做“人脸检测/姿态”不做“识别身份”，应在说明中写清。
50. **《未成年人网络保护条例》（2024-01-01 施行）**：第四十三条要求网络游戏、直播、音视频、社交等服务设置未成年人模式；处理者不得强制要求同意非必要的个人信息处理。网信办 2024-11-15《移动互联网未成年人模式建设指南》提出终端、应用、分发平台三方联动，提供分年龄段默认时长/时段/内容设置，退出需家长验证。来源：https://www.gov.cn/gongbao/2023/issue_10806/202311/content_6913813.html ；https://www.cac.gov.cn/2024-11/15/c_1733364304749288.htm ；https://www.chinalawtranslate.com/minors-modes/
   - 对本项目的含义：学习类本地应用不在第四十三条列举类别内（字面），但“内置可选的时长管理”成本低且是家长卖点：每日学习上限、22:00 后提醒休息、每 40 分钟强制护眼休息。delighter→建议做。
51. **《生成式人工智能服务管理暂行办法》（2023-08-15 施行）**：适用于“向境内公众提供”生成内容的服务；企业、教育科研机构等研发、应用但未向境内公众提供服务的，不适用。开源发布或用户本地自部署是否算“提供服务”，条文未明确【未核实】。来源：https://www.cac.gov.cn/2023-07/13/c_1690898327029107.htm ；https://www.chinalawtranslate.com/generative-ai-interim/
   - 对本项目的含义：只要项目方不运营在线模型服务（用户自带 API Key 或本地模型），通常风险较低；但一旦提供托管服务器/公共 API 中转，即可能落入备案与安全评估范围。建议保留“用户自配模型”架构，并在 README 声明。
52. **教育部《中小学生成式人工智能使用指南（2025 年版）》（2025-05）**：小学阶段禁止学生独自使用开放式内容生成功能（教师可在课内辅助使用）；初中可适度分析生成内容逻辑；高中可结合原理探究；禁止学生把 AI 生成内容直接作为作业或考试答案；教师不得把生成式 AI 作为“替代性教学主体”；严禁把个人信息、考试试题等敏感数据输入 AI 工具。来源：https://www.chinanews.com.cn/cj/2025/05-12/10414191.shtml ；https://www.eol.cn/zhengce/wenjian/202505/t20250512_2667831.shtml ；https://www.news.cn/talking/20250522/d6bed8f9186c4442b64c2b7861aafff5/c.html
   - 对本项目的含义：must-have（关键冲突点）。该指南面向学校场景，不直接约束家庭自用软件，但与“替代一对一老师”的定位存在张力：①小学模式应限制开放式自由对话，改为结构化课程、选择题式互动与家长可见的对话记录；②“拍题求解”对中小学默认改为“提示—引导”而非直接给完整答案；③提醒用户：若使用云端大模型，导入的试卷/个人信息会发给模型服务商，应提供本地模型选项与脱敏开关。
53. **双减与线上学科类培训**：线上学科类培训由备案改为审批，各地不再审批面向义务教育阶段的新学科类培训机构；教育 App 另有“教APP备”备案体系。AI 学习软件是否构成“学科类校外培训”取决于是否以培训机构身份面向义务教育学生提供学科辅导、是否收费，检索未找到明确口径【未核实】。来源：https://jw.beijing.gov.cn/xxgk/zfxxgkml/zfgkzcwj/202301/P020230119387886405672.doc ；https://jw.beijing.gov.cn/xxgk/jyappxxgs/202408/P020260529450225356831.pdf
   - 对本项目的含义：开源、免费、本地运行、无机构运营、无真人教师授课，与“校外培训机构”形态差异大，风险较低；但对外宣传应避免“替代课外辅导班/一对一补课”等字眼，改称“个人自学工具/AI 学伴”；若未来上架应用商店或收费，需重新评估教育 App 备案。
54. **摄像头与未成年人（综合）**：生物识别信息属敏感信息（第 48 条），14 岁以下人脸需监护人单独同意（第 49 条）；结合“必要性”原则，摄像头不能成为使用核心功能的前提。
   - 对本项目的含义：must-have：摄像头功能必须可选、可完全不用，且不用时不影响任何功能或奖励。
